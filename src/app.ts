import { REWRITE_OPTIONS, parseRewriteOptions, type RewriteOptions } from './engine/rewrite-policy.js';
import { randomUUID } from "node:crypto";
import { createReadStream } from "node:fs";
import { readFile } from "node:fs/promises";
import path from "node:path";
import { Readable } from "node:stream";
import express, { type ErrorRequestHandler, type Express } from "express";
import type { AppConfig } from "./config.js";
import { EngineError } from "./engine/errors.js";
import {
  parseEngineChoice,
  type EngineChoice
} from "./engine/model-policy.js";
import {
  type HumanizeRequest,
  type HumanizeResult
} from "./engine/humanize-engine.js";
import { JobWorkspace } from "./engine/workspace.js";
import { cameThroughTunnel, isLocalHostHeader, isLoopbackAddress } from "./network/local-access.js";
import { publicHostOf } from "./network/public-hosts.js";
import { PublicAuth, publicAuthPath } from "./network/public-auth.js";
import { loginPage } from "./network/login-page.js";
export { createProductionRuntime, type ProductionRuntime } from "./runtime/create-runtime.js";
import { type PreflightReport } from "./process/preflight.js";
import { TransformQueue } from "./queue/transform-queue.js";
import { HEARTBEAT_MS, NdjsonWriter } from "./transport/ndjson.js";
import { PUBLIC_MESSAGES, publicEvent, shutdownAware } from "./transport/public-error.js";
import { streamRequestBody } from "./transport/request-body.js";
import { INPUT_LIMITS, MAX_INPUT_BYTES, MAX_INPUT_CHARS } from "./engine/input-limits.js";
import { mountDocumentRoutes } from './documents/routes.js';
import type { DocumentEngine } from './documents/document-engine.js';
import { getModelDefaults, getModelOptions, type ModelSettings } from './engine/model-policy.js';
import { parseRequestModelSettings, type ModelCatalogService } from './runtime/model-catalog.js';
import { MAX_RULES_BYTES, parseRules, rulesProblem, type RewriteRules } from './engine/rules.js';

export interface AppLogger {
  info(value: Record<string, unknown>): void;
  error(value: Record<string, unknown>): void;
}

export interface HumanizeService {
  transform(request: HumanizeRequest): Promise<HumanizeResult>;
}

export interface AppDependencies {
  refreshHealth?: () => Promise<PreflightReport>;
  documentEngine?: DocumentEngine;
  config: AppConfig;
  queue: TransformQueue;
  engine: HumanizeService;
  claudeEngine?: HumanizeService;
  /** Engines for jobs with the owner's terms when the portal's own engine cannot apply them (create-runtime.ts). */
  rulesEngines?: Record<EngineChoice, HumanizeService>;
  preflight: PreflightReport;
  logger?: AppLogger;
  modelCatalog?: ModelCatalogService;
  /** Milliseconds of stream silence before a heartbeat event (tests shorten it). */
  heartbeatMs?: number;
  /** Password gate for public names; defaults to public-auth.json beside the jobs directory. */
  publicAuth?: PublicAuth;
}


const defaultLogger: AppLogger = {
  info: value => console.log(JSON.stringify(value)),
  error: value => console.error(JSON.stringify(value))
};

async function streamResult(
  writer: NdjsonWriter,
  finalPath: string
): Promise<void> {
  const stream = createReadStream(finalPath, {
    encoding: "utf8",
    highWaterMark: 32 * 1024
  });
  for await (const chunk of stream) {
    if (writer.isClosed) {
      stream.destroy();
      break;
    }
    await writer.writeAsync({ type: "result-delta", text: String(chunk) });
  }
}

/** A transform body that carries the owner's terms: {"text": "...", "rules": {...}}. JSON may escape a character, so
 * twice the text limit plus the rules is the most a valid body takes. */
const MAX_JSON_BYTES = MAX_INPUT_BYTES * 2 + MAX_RULES_BYTES;
const readJson = express.json({ limit: MAX_JSON_BYTES });
async function jsonBody(request: express.Request, response: express.Response): Promise<{ text: string; rules?: RewriteRules }> {
  await new Promise<void>((resolve, reject) => readJson(request, response, error => error ? reject(error) : resolve()))
    .catch((error: { type?: string }) => {
      throw Object.assign(new Error(error.type === "entity.too.large" ? PUBLIC_MESSAGES.INPUT_TOO_LARGE : "요청 형식을 확인해 주세요."),
        { tooLarge: error.type === "entity.too.large" });
    });
  const body = request.body as Record<string, unknown> | undefined;
  if (!body || Array.isArray(body) || typeof body.text !== "string" || Object.keys(body).some(key => key !== "text" && key !== "rules")) {
    throw new Error("다듬을 글은 text에, 규칙은 rules에 넣어 주세요.");
  }
  const rules = parseRules(body.rules);
  return { text: body.text, ...(rules ? { rules } : {}) };
}

export function createApp(dependencies: AppDependencies): Express {
  const { config, queue, engine, claudeEngine, rulesEngines, preflight, modelCatalog } = dependencies;
  const rulesAvailable = config.engine === "v2" || rulesEngines !== undefined;
  const logger = dependencies.logger ?? defaultLogger;
  const publicAuth = dependencies.publicAuth ?? new PublicAuth(publicAuthPath(config.runtimeRoot));
  const app = express();
  app.disable("x-powered-by");

  app.use((request, response, next) => {
    response.setHeader("X-Content-Type-Options", "nosniff");
    response.setHeader("Referrer-Policy", "no-referrer");
    response.setHeader(
      "Content-Security-Policy",
      "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'"
    );
    // Only this PC: other devices reach the portal through the public address, never the listener directly.
    if (!isLoopbackAddress(request.socket.remoteAddress)) {
      response.status(403).json({
        code: "LOCAL_ONLY",
        message: "이 PC에서만 접속할 수 있습니다. 다른 기기에서는 외부 주소로 접속해 주세요."
      });
      return;
    }
    const publicHost = publicHostOf(request.headers.host, request.socket.remoteAddress, config.publicHosts ?? []);
    response.locals.publicHost = publicHost;
    // A request the Cloudflare edge forwarded is a visitor from outside whatever its Host says, so only a listed
    // public name (and its password) may serve it.
    const tunneled = cameThroughTunnel(request.headers);
    if (!publicHost && (tunneled || !isLocalHostHeader(request.headers.host))) {
      const message = tunneled
        ? "허용되지 않은 접속 주소입니다. 외부 주소로 접속해 주세요."
        : `허용되지 않은 접속 주소입니다. 이 PC에서는 http://localhost:${config.port} 로, 다른 기기에서는 외부 주소로 접속해 주세요.`;
      if (request.path.startsWith("/api")) {
        response.status(403).json({ code: "HOST_NOT_ALLOWED", message });
        return;
      }
      // A bookmarked host name (mac.local, a PC name) reaches the page itself: explain instead of raw JSON.
      response.status(403).type("html").send(`<!doctype html><html lang="ko"><meta charset="utf-8"><title>접속 주소 확인</title><p>${message}</p></html>`);
      return;
    }
    next();
  });

  // A public name needs the password; this PC's own localhost needs none.
  app.use((request, response, next) => {
    if (!response.locals.publicHost || request.path === "/login.css" || request.path === "/api/public-login") { next(); return; }
    const signedIn = publicAuth.verify(request.headers.cookie);
    if (request.path === "/login" && request.method === "GET") {
      if (signedIn) { response.redirect(303, "/"); return; }
      // The form's POST must carry its real Origin; under no-referrer a navigation POST sends "null".
      response.setHeader("Referrer-Policy", "same-origin");
      response.setHeader("Cache-Control", "no-store");
      response.status(publicAuth.configured ? 200 : 503).type("html").send(loginPage(publicAuth.configured, request.query.e));
      return;
    }
    if (signedIn) { next(); return; }
    if (request.path.startsWith("/api")) {
      response.status(401).json({ code: "LOGIN_REQUIRED", message: "로그인이 필요합니다. 페이지를 새로 고쳐 주세요." });
      return;
    }
    response.redirect(303, "/login");
  });

  // Browser-origin policy is shared by text and Office entry points. Native
  // local clients that do not send Origin (the MCP server, scripts) remain supported. A public name is served over
  // HTTPS by the tunnel while the connector speaks plain HTTP to this listener.
  app.use('/api', (request, response, next) => {
    const origin=request.headers.origin;const publicHost=response.locals.publicHost as string|undefined;
    if (origin && origin!==`${request.protocol}://${request.headers.host}` && !(publicHost && origin===`https://${publicHost}`)) {
      response.status(403).json({code:'ORIGIN_NOT_ALLOWED',message:'허용되지 않은 Origin입니다.'});return;
    }
    next();
  });

  app.post("/api/public-login", express.urlencoded({ extended: false, limit: "2kb" }), async (request, response) => {
    if (!response.locals.publicHost) { response.status(404).end(); return; }
    const body = request.body as Record<string, unknown> | undefined;
    // cloudflared passes the visitor's address; the limiter only needs to tell visitors apart.
    const client = String(request.headers["cf-connecting-ip"] ?? "tunnel").slice(0, 64);
    const result = await publicAuth.login(typeof body?.password === "string" ? body.password : "", client);
    logger.info({ event: "public_login", result: result.ok ? "ok" : result.reason });
    if (result.ok) response.setHeader("Set-Cookie", publicAuth.sessionCookie(result.token));
    response.redirect(303, result.ok ? "/" : `/login?e=${result.reason}`);
  });

  app.post("/api/public-logout", async (request, response) => {
    if (!response.locals.publicHost) { response.status(404).end(); return; }
    // The session leaves the server's list too, so a copy of the cookie stops working as well.
    try { await publicAuth.logout(request.headers.cookie); }
    catch (error) { logger.error({ event: "public_logout_save_failed", code: (error as NodeJS.ErrnoException).code ?? "UNKNOWN" }); }
    response.setHeader("Set-Cookie", publicAuth.clearedCookie());
    response.redirect(303, "/login");
  });

  // Process supervision must not depend on external CLI/authentication latency.
  // The UI's health endpoint below still performs an explicit readiness refresh.
  app.get('/api/status', (_request, response) => {
    const stats = queue.stats();
    response.setHeader('Cache-Control', 'no-store');
    response.json({ status: preflight.ready ? 'ready' : 'degraded', pid: process.pid,
      activeJobs: stats.active, queuedJobs: stats.queued });
  });

  app.get("/api/health", async (_request, response) => {
    if (dependencies.refreshHealth) await dependencies.refreshHealth();
    await modelCatalog?.whenInitialized();
    const stats = queue.stats();
    const models = { modelOptions: getModelOptions(), modelDefaults: getModelDefaults(),
      ...(modelCatalog ? { modelCatalog: modelCatalog.status() } : {}) };
    response.setHeader("Cache-Control", "no-store");
    if (!preflight.ready) {
      response.status(503).json({
        status: "degraded",
        providers: preflight.providers,
        rewriteOptions: REWRITE_OPTIONS,
        rulesAvailable,
        ...models,
        inputLimits: INPUT_LIMITS,
        checkedAt: new Date().toISOString(),
        pid: process.pid,
        errorCode: preflight.errorCode ?? "ENGINE_UNAVAILABLE",
        message:
          preflight.message ?? "서버의 변환 엔진을 사용할 수 없습니다.",
        activeJobs: stats.active,
        queuedJobs: stats.queued
      });
      return;
    }
    response.json({
      documentsAvailable: dependencies.documentEngine ? await dependencies.documentEngine.health() : false,
      rewriteOptions: REWRITE_OPTIONS,
      rulesAvailable,
      ...models,
      inputLimits: INPUT_LIMITS,
      checkedAt: new Date().toISOString(),
      status: "ready",
      pid: process.pid,
      engine: "codex-cli",
      engineVersion: preflight.codexVersion,
      humanizeVersion: preflight.humanizeVersion,
      claudeAvailable: preflight.providers?.claude.ready ?? Boolean(claudeEngine),
      ...(preflight.providers ? { providers: preflight.providers } : {}),
      activeJobs: stats.active,
      queuedJobs: stats.queued
    });
  });

  app.post("/api/transform", async (request, response) => {
    if (!preflight.ready) {
      response.status(503).json({
        code: "ENGINE_UNAVAILABLE",
        message: PUBLIC_MESSAGES.ENGINE_UNAVAILABLE
      });
      return;
    }
    // Plain text is the text itself; JSON carries the owner's terms beside it.
    const json = Boolean(request.is("application/json"));
    if (!json && !request.is("text/plain")) {
      response.status(415).json({
        code: "INVALID_CONTENT_TYPE",
        message: "텍스트 형식만 처리할 수 있습니다."
      });
      return;
    }
    // A body too large to fit the character limit is refused before it is read.
    if (Number(request.headers["content-length"]) > (json ? MAX_JSON_BYTES : MAX_INPUT_BYTES)) {
      response.status(413).json({ code: "INPUT_TOO_LARGE", message: PUBLIC_MESSAGES.INPUT_TOO_LARGE });
      return;
    }

    const engineChoice = parseEngineChoice(request.query.engine);
    if (!engineChoice) {
      response.status(400).json({
        code: "INVALID_ENGINE",
        message: "지원하지 않는 변환 엔진입니다."
      });
      return;
    }
    if (preflight.providers && !preflight.providers[engineChoice].ready) {
      response.status(503).json({ code: "ENGINE_UNAVAILABLE", message: preflight.providers[engineChoice].message });
      return;
    }
    if (engineChoice === "claude" && !claudeEngine) {
      response.status(503).json({
        code: "ENGINE_UNAVAILABLE",
        message: "Claude 엔진을 사용할 수 없습니다. 서버에 Claude CLI 설치와 로그인이 필요합니다."
      });
      return;
    }
    const selectedEngine = engineChoice === "claude" ? claudeEngine! : engine;
    let settings: ModelSettings;
    try { settings = await parseRequestModelSettings(modelCatalog, engineChoice, request.query.model, request.query.effort); }
    catch (error) { response.status(400).json({code:'INVALID_MODEL_SETTINGS',message:(error as Error).message}); return; }
    // A new model id waits for one discovery; a client that left meanwhile gets no queue slot.
    if (request.socket.destroyed) return;

    let rewriteOptions: RewriteOptions | undefined;
    try { rewriteOptions = parseRewriteOptions(request.query.inputKind, request.query.strength); }
    catch (error) { response.status(400).json({code:'INVALID_REWRITE_OPTIONS',message:(error as Error).message}); return; }

    let body: { text: string; rules?: RewriteRules } | undefined;
    if (json) {
      try { body = await jsonBody(request, response); }
      catch (error) {
        const tooLarge = (error as { tooLarge?: boolean }).tooLarge;
        response.status(tooLarge ? 413 : 400).json({ code: tooLarge ? "INPUT_TOO_LARGE" : "INVALID_RULES", message: (error as Error).message });
        return;
      }
      // A portal that cannot apply the rules refuses the job: dropping them would return text the owner believes checked.
      const problem = rulesProblem(body.rules, rulesAvailable ? "v2" : config.engine, rewriteOptions?.strength);
      if (problem) {
        response.status(400).json({ code: rulesAvailable ? "INVALID_RULES" : "RULES_UNAVAILABLE", message: problem });
        return;
      }
      if (request.socket.destroyed) return;
    }

    // A keep-alive client can still reach a closing server; it must not read QUEUE_FULL.
    if (queue.isShuttingDown) {
      response.status(503).json({ code: "SERVER_SHUTDOWN", message: PUBLIC_MESSAGES.SERVER_SHUTDOWN });
      return;
    }
    const jobId = randomUUID();
    const reservation = queue.reserve(jobId);
    if (!reservation) {
      response.status(429).json({
        code: "QUEUE_FULL",
        message: PUBLIC_MESSAGES.QUEUE_FULL
      });
      return;
    }

    response.status(200);
    response.setHeader("Content-Type", "application/x-ndjson; charset=utf-8");
    response.setHeader("Cache-Control", "no-store");
    response.setHeader("X-Accel-Buffering", "no");
    response.flushHeaders();
    const writer = new NdjsonWriter(response);
    writer.write({ type: "accepted", jobId, position: 0 });
    writer.keepAlive(dependencies.heartbeatMs ?? HEARTBEAT_MS);

    const clientController = new AbortController();
    let completed = false;
    let workspace: JobWorkspace | undefined;
    const startedAt = Date.now();
    const onDisconnect = (): void => {
      if (!completed) {
        clientController.abort();
        reservation.release();
      }
    };
    request.once("aborted", onDisconnect);
    response.once("close", onDisconnect);

    try {
      workspace = await JobWorkspace.create(config.runtimeRoot, jobId);
      await streamRequestBody(
        body ? Readable.from([Buffer.from(body.text, "utf8")]) : request,
        workspace.path("01_input.txt"),
        {
          minFreeBytes: config.minFreeBytes,
          maxChars: MAX_INPUT_CHARS,
          signal: AbortSignal.any([clientController.signal, reservation.signal])
        }
      );

      await reservation.submit(
        async queueSignal => {
          const signal = AbortSignal.any([
            clientController.signal,
            queueSignal
          ]);
          const result = await (body?.rules && rulesEngines ? rulesEngines[engineChoice] : selectedEngine).transform({
            settings,
            rewriteOptions,
            ...(body?.rules ? { rules: body.rules } : {}),
            jobId,
            workspace: workspace!,
            signal,
            onEvent: event => writer.write(event)
          });
          writer.write({ type: "result-start" });
          await streamResult(writer, result.finalPath);
          writer.write({
            type: "done",
            sourceChars: result.sourceChars,
            outputChars: result.outputChars,
            chunks: result.chunks,
            elapsedMs: Date.now() - startedAt
          });
          logger.info({
            event: "transform_complete",
            jobId,
            engine: engineChoice,
            sourceChars: result.sourceChars,
            outputChars: result.outputChars,
            chunks: result.chunks,
            elapsedMs: Date.now() - startedAt,
            diagnostics: result.diagnostics
          });
        },
        position => writer.write({ type: "queued", position })
      );
    } catch (caught) {
      const error = shutdownAware(caught, queue.isShuttingDown, clientController.signal.aborted);
      const event = publicEvent(error);
      writer.write(event);
      logger.error({
        event: "transform_failed",
        jobId,
        engine: engineChoice,
        code: event.type === "error" ? event.code : "INTERNAL_ERROR",
        // Engine messages are fixed diagnostics without user text; they separate CLI failures from invalid edits.
        ...(error instanceof EngineError ? { reason: error.message } : {}),
        elapsedMs: Date.now() - startedAt
      });
    } finally {
      completed = true;
      request.off("aborted", onDisconnect);
      response.off("close", onDisconnect);
      reservation.release();
      await workspace?.cleanup();
      writer.end();
    }
  });

  mountDocumentRoutes(app, dependencies);
  app.use(express.static(path.join(config.projectRoot, "public"), {
    etag: true,
    maxAge: 0,
    setHeaders: response => response.setHeader("Cache-Control", "no-store")
  }));

  const publicErrorHandler: ErrorRequestHandler = (_error, _request, response, _next) => {
    if (response.headersSent) { response.end(); return; }
    response.status(500).json({ code: "INTERNAL_ERROR", message: PUBLIC_MESSAGES.INTERNAL_ERROR });
  };
  app.use(publicErrorHandler);

  return app;
}
