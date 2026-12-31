import { readdir, readFile, writeFile } from "node:fs/promises";
import type { Server } from "node:http";
import path from "node:path";
import { afterEach, describe, expect, it } from "vitest";
import type { HumanizeRequest, HumanizeResult } from "../../src/engine/humanize-engine.js";
import { loadConfig } from "../../src/config.js";
import { createApp, type AppDependencies, type AppLogger } from "../../src/app.js";
import { TransformQueue } from "../../src/queue/transform-queue.js";
import { EngineError } from "../../src/engine/errors.js";
import { close, listen } from "../helpers/http-app.js";
import { deferred } from "../helpers/deferred.js";
import { makeTestRoot, removeTestRoot } from "../helpers/test-root.js";

const servers: Server[] = [];
afterEach(async () => {
  await Promise.all(servers.splice(0).map(close));
});

function ready() {
  return {
    ready: true as const,
    nodeVersion: "24.19.0",
    pythonVersion: "3.14.7",
    codexVersion: "0.149.0",
    humanizeVersion: "2.5.4"
  };
}

async function createTestApp(
  engine: { transform(request: HumanizeRequest): Promise<HumanizeResult> },
  logger?: AppLogger,
  claudeEngine?: { transform(request: HumanizeRequest): Promise<HumanizeResult> },
  env: NodeJS.ProcessEnv = {},
  rulesEngines?: AppDependencies["rulesEngines"]
) {
  const outer = await makeTestRoot();
  const config = {
    ...loadConfig(env, process.cwd()),
    runtimeRoot: path.join(outer, "jobs")
  };
  const queue = new TransformQueue({ maxActive: 1, maxAccepted: 3 });
  const app = createApp({
    config,
    queue,
    engine,
    claudeEngine,
    rulesEngines,
    preflight: ready(),
    logger
  });
  const running = await listen(app);
  servers.push(running.server);
  return { ...running, outer, config, queue };
}

function parseNdjson(text: string): Array<Record<string, unknown>> {
  return text.trim().split("\n").filter(Boolean).map(line => JSON.parse(line));
}

describe("POST /api/transform with the owner terms", () => {
  async function send(env: NodeJS.ProcessEnv, body: unknown, query = "?inputKind=text-file&strength=strong") {
    const requests: HumanizeRequest[] = [];
    const sources: string[] = [];
    const test = await createTestApp({ async transform(request) {
      requests.push(request);
      sources.push(await readFile(request.workspace.path("01_input.txt"), "utf8"));
      return { finalPath: request.workspace.path("01_input.txt"), sourceChars: 1, outputChars: 1, chunks: 1, warnings: [], diagnostics: {} as never };
    } }, { info() {}, error() {} }, undefined, env);
    try {
      const response = await fetch(`${test.baseUrl}/api/transform${query}`, { method: "POST",
        headers: { "content-type": "application/json" }, body: typeof body === "string" ? body : JSON.stringify(body) });
      return { status: response.status, text: await response.text(), requests, sources };
    } finally { await removeTestRoot(test.outer); }
  }
  const v2 = { SUPER_SEJONG_ENGINE: "v2" };

  it("passes the text and the parsed rules to the engine", async () => {
    const sent = await send(v2, { text: "본사는 결과를 적습니다.\r\n끝.", rules: { keep: ["본사"], ban: ["적습니다"] } });
    expect(sent.status).toBe(200);
    expect(sent.sources).toEqual(["본사는 결과를 적습니다.\n끝."]);
    expect(sent.requests[0]!.rules).toEqual({ version: 1, keep: ["본사"], ban: [{ term: "적습니다" }], strict: true });
    expect(sent.requests[0]!.rewriteOptions).toEqual({ inputKind: "text-file", strength: "strong" });
  });

  it("refuses rules a portal on the default engine cannot apply, instead of dropping them", async () => {
    const sent = await send({}, { text: "글입니다.", rules: { keep: ["본사"] } });
    expect([sent.status, JSON.parse(sent.text).code, sent.requests.length]).toEqual([400, "RULES_UNAVAILABLE", 0]);
  });

  it("runs a job with rules on Super Sejong and every other job on the default engine", async () => {
    const used: string[] = [];
    const named = (name: string) => ({ async transform(request: HumanizeRequest): Promise<HumanizeResult> {
      used.push(`${name}${request.rules ? " with rules" : ""}`);
      return { finalPath: request.workspace.path("01_input.txt"), sourceChars: 1, outputChars: 1, chunks: 1, warnings: [], diagnostics: {} as never };
    } });
    const test = await createTestApp(named("default codex"), { info() {}, error() {} }, named("default claude"), {},
      { codex: named("sejong codex"), claude: named("sejong claude") });
    try {
      for (const engine of ["codex", "claude"]) for (const rules of [undefined, { keep: ["본사"] }]) {
        const response = await fetch(`${test.baseUrl}/api/transform?engine=${engine}`, { method: "POST",
          headers: { "content-type": "application/json" }, body: JSON.stringify({ text: "본사 글입니다.", ...(rules ? { rules } : {}) }) });
        expect(response.status).toBe(200);
        await response.text();
      }
      const refused = await fetch(`${test.baseUrl}/api/transform?inputKind=direct-text&strength=rewrite`, { method: "POST",
        headers: { "content-type": "application/json" }, body: JSON.stringify({ text: "본사 글입니다.", rules: { keep: ["본사"] } }) });
      expect([refused.status, (await refused.json()).code]).toEqual([400, "INVALID_RULES"]);
      const health = await (await fetch(`${test.baseUrl}/api/health`)).json();
      expect(health.rulesAvailable).toBe(true);
    } finally { await removeTestRoot(test.outer); }
    expect(used).toEqual(["default codex", "sejong codex with rules", "default claude", "sejong claude with rules"]);
  });

  it("refuses unusable rules, a missing text, a broken body and the paragraph rewrite strength", async () => {
    for (const [body, query] of [[{ text: "글입니다.", rules: { keep: "본사" } }], [{ rules: { keep: ["본사"] } }], ["{"], [[1]],
      [{ text: "글입니다.", rules: { keep: ["본사"] }, more: 1 }],
      [{ text: "글입니다.", rules: { keep: ["본사"] } }, "?inputKind=text-file&strength=rewrite"]] as Array<[unknown, string?]>) {
      const sent = await send(v2, body, query);
      expect([sent.status, JSON.parse(sent.text).code, sent.requests.length]).toEqual([400, "INVALID_RULES", 0]);
      expect(sent.text).not.toContain("본사");
    }
  });
});

describe("POST /api/transform", () => {
  it("logs the internal engine failure reason without exposing it to the client", async () => {
    const logs: unknown[] = [];
    const test = await createTestApp(
      { async transform() { throw new EngineError("ENGINE_OUTPUT_INVALID", false, "Claude text edits are invalid or ambiguous"); } },
      { info: value => logs.push(value), error: value => logs.push(value) }
    );
    try {
      const response = await fetch(`${test.baseUrl}/api/transform`, {
        method: "POST",
        headers: { "content-type": "text/plain; charset=utf-8" },
        body: "원문입니다."
      });
      const body = await response.text();
      expect(body).toContain("ENGINE_OUTPUT_INVALID");
      expect(body).not.toContain("ambiguous");
      expect(logs).toEqual([expect.objectContaining({
        event: "transform_failed",
        code: "ENGINE_OUTPUT_INVALID",
        reason: "Claude text edits are invalid or ambiguous"
      })]);
    } finally {
      await removeTestRoot(test.outer);
    }
  });

  it("reports a job cut off by server shutdown as SERVER_SHUTDOWN, not as the user's cancel", async () => {
    const started = deferred<void>();
    const test = await createTestApp({
      transform: request => new Promise((_resolve, reject) => {
        started.resolve();
        request.signal.addEventListener("abort", () => reject(new EngineError("CLIENT_ABORTED", true, "Codex was cancelled")), { once: true });
      })
    });
    try {
      const response = fetch(`${test.baseUrl}/api/transform`, { method: "POST", headers: { "content-type": "text/plain" }, body: "원문입니다." });
      await started.promise;
      await test.queue.shutdown();
      const events = parseNdjson(await (await response).text());
      expect(events.at(-1)).toMatchObject({ type: "error", code: "SERVER_SHUTDOWN", retryable: true,
        message: "서버가 재시작되어 변환이 중단되었습니다. 잠시 후 다시 시도해 주세요." });
    } finally {
      await removeTestRoot(test.outer);
    }
  });

  it("answers a request that arrives during shutdown with SERVER_SHUTDOWN, not QUEUE_FULL", async () => {
    const test = await createTestApp({ async transform() { throw new Error("must not run"); } });
    try {
      await test.queue.shutdown();
      const response = await fetch(`${test.baseUrl}/api/transform`, { method: "POST", headers: { "content-type": "text/plain" }, body: "원문입니다." });
      expect(response.status).toBe(503);
      expect(await response.json()).toEqual({ code: "SERVER_SHUTDOWN", message: "서버가 재시작되어 변환이 중단되었습니다. 잠시 후 다시 시도해 주세요." });
    } finally {
      await removeTestRoot(test.outer);
    }
  });

  it("refuses input above 100,000 characters without running the engine", async () => {
    let ran = false;
    const test = await createTestApp({ async transform() { ran = true; throw new Error("must not run"); } });
    try {
      const message = "원문은 100,000자 이하만 변환할 수 있습니다. 나눠서 변환해 주세요.";
      // A body that cannot fit (over 4 bytes per character) is refused before it is read.
      const tooBig = await fetch(`${test.baseUrl}/api/transform`, { method: "POST", headers: { "content-type": "text/plain" }, body: "a".repeat(400_001) });
      expect(tooBig.status).toBe(413);
      expect(await tooBig.json()).toEqual({ code: "INPUT_TOO_LARGE", message });
      // 100,001 Hangul syllables are 300,003 bytes, so the character count decides while streaming.
      const tooLong = await fetch(`${test.baseUrl}/api/transform`, { method: "POST", headers: { "content-type": "text/plain" }, body: "가".repeat(100_001) });
      expect(parseNdjson(await tooLong.text()).at(-1)).toMatchObject({ type: "error", code: "INPUT_TOO_LARGE", retryable: false, message });
      expect(ran).toBe(false);
    } finally {
      await removeTestRoot(test.outer);
    }
  });

  it("explains a CLI process failure with ENGINE_FAILED", async () => {
    const test = await createTestApp({ async transform() { throw new EngineError("ENGINE_FAILED", true, "Codex CLI failed (exit 1, status 429)"); } });
    try {
      const response = await fetch(`${test.baseUrl}/api/transform`, { method: "POST", headers: { "content-type": "text/plain" }, body: "원문입니다." });
      expect(parseNdjson(await response.text()).at(-1)).toMatchObject({ type: "error", code: "ENGINE_FAILED", retryable: true,
        message: "CLI 실행에 실패했습니다. 로그인 상태와 사용 한도를 확인한 뒤 다시 시도해 주세요." });
    } finally {
      await removeTestRoot(test.outer);
    }
  });

  it("explains a rejected model with MODEL_UNAVAILABLE", async () => {
    const test = await createTestApp({ async transform() { throw new EngineError("MODEL_UNAVAILABLE", false, "Claude rejected the selected model (api_error_status 404)"); } });
    try {
      const response = await fetch(`${test.baseUrl}/api/transform`, { method: "POST", headers: { "content-type": "text/plain" }, body: "원문입니다." });
      expect(parseNdjson(await response.text()).at(-1)).toMatchObject({ type: "error", code: "MODEL_UNAVAILABLE", retryable: false,
        message: expect.stringContaining("선택한 모델을 사용할 수 없습니다") });
    } finally {
      await removeTestRoot(test.outer);
    }
  });

  it.each(['strength=strong','inputKind=text-file&strength=maximum','inputKind=direct-text&strength=maximum','inputKind=direct-text&strength=normal&strength=strong'])('rejects invalid rewrite options before queue reservation: %s',async query=>{
    const test=await createTestApp({transform:async()=>{throw new Error('must not run');}});
    try {
      test.queue.reserve('one');test.queue.reserve('two');test.queue.reserve('three');
      const response=await fetch(`${test.baseUrl}/api/transform?${query}`,{method:'POST',headers:{'content-type':'text/plain'},body:'원문'});
      expect(response.status).toBe(400);expect((await response.json()).code).toBe('INVALID_REWRITE_OPTIONS');
      expect(test.queue.stats()).toMatchObject({reserved:3});
    } finally {await removeTestRoot(test.outer);}
  });
  it('rejects unsupported model settings before allocating a job or invoking the engine',async()=>{
    let calls=0;
    const test=await createTestApp({transform:async()=>{calls++;throw new Error('must not run');}});
    try {
      const response=await fetch(`${test.baseUrl}/api/transform?model=gpt-5.6-luna&effort=ultra`,{method:'POST',headers:{'content-type':'text/plain'},body:'원문'});
      expect(response.status).toBe(400);expect((await response.json() as any).code).toBe('INVALID_MODEL_SETTINGS');expect(calls).toBe(0);
      expect(test.queue.stats()).toMatchObject({active:0,queued:0});
    } finally {await removeTestRoot(test.outer);}
  });
  it("streams a verified result and removes its workspace without logging content", async () => {
    const logs: unknown[] = [];
    const source = "비밀 원문은 1,200명을 언급한다.";
    const test = await createTestApp(
      {
        async transform(request) {
          expect(request.settings).toEqual({model:'gpt-6-astra',effort:'low'});
          request.onEvent({
            type: "progress",
            phase: "transform",
            current: 1,
            total: 1,
            message: "1/1 구간을 다듬는 중입니다."
          });
          const finalPath = request.workspace.path("03_reassembled.md");
          await writeFile(finalPath, "자연스러운 결과는 1,200명을 언급한다.", "utf8");
          return {
            finalPath,
            sourceChars: Array.from(source).length,
            outputChars: 25,
            chunks: 1,
            warnings: [],
            diagnostics: {
              model: "gpt-5.6-sol",
              reasoningEffort: "medium",
              processingMode: "single",
              routeHint: "standard",
              sourceChars: 20,
              bodyChunks: 1,
              codexCalls: 1,
              retries: 0,
              restoredSentences: 0,
              removedCommas: 0,
              gateCodes: ["GATE_OK", "GATE_OK"],
              maxObservedCodexConcurrency: 1,
              prepareMs: 5,
              codexMs: 10,
              restoreMs: 1,
              gateMs: 4,
              assembleMs: 2,
              totalMs: 25
            }
          };
        }
      },
      { info: value => logs.push(value), error: value => logs.push(value) }
    );
    try {
      const response = await fetch(`${test.baseUrl}/api/transform?model=gpt-6-astra&effort=low`, {
        method: "POST",
        headers: { "content-type": "text/plain; charset=utf-8" },
        body: source
      });
      expect(response.status).toBe(200);
      expect(response.headers.get("content-type")).toContain("application/x-ndjson");
      expect(response.headers.get("cache-control")).toBe("no-store");
      expect(response.headers.get("x-content-type-options")).toBe("nosniff");
      const events = parseNdjson(await response.text());

      expect(events.map(event => event.type)).toEqual([
        "accepted",
        "progress",
        "result-start",
        "result-delta",
        "done"
      ]);
      expect(events.find(event => event.type === "result-delta")?.text).toBe(
        "자연스러운 결과는 1,200명을 언급한다."
      );
      for (const event of events) {
        expect(event).not.toHaveProperty("diagnostics");
        expect(event).not.toHaveProperty("model");
        expect(event).not.toHaveProperty("reasoningEffort");
        expect(event).not.toHaveProperty("processingMode");
        expect(event).not.toHaveProperty("routeHint");
        expect(event).not.toHaveProperty("routeReason");
        expect(event).not.toHaveProperty("source");
        expect(event).not.toHaveProperty("prompt");
      }
      expect(JSON.stringify(events)).not.toContain("gpt-5.6-sol");
      expect(JSON.stringify(events)).not.toContain("test route");
      expect(await readdir(test.config.runtimeRoot)).toEqual([]);
      expect(logs).toHaveLength(1);
      expect(logs[0]).toMatchObject({
        event: "transform_complete",
        sourceChars: Array.from(source).length,
        outputChars: 25,
        chunks: 1,
        diagnostics: {
          model: "gpt-5.6-sol",
          reasoningEffort: "medium",
          processingMode: "single",
          routeHint: "standard",
          sourceChars: 20,
          bodyChunks: 1,
          codexCalls: 1,
          retries: 0,
          restoredSentences: 0,
          removedCommas: 0,
          gateCodes: ["GATE_OK", "GATE_OK"],
          maxObservedCodexConcurrency: 1,
          prepareMs: 5,
          codexMs: 10,
          restoreMs: 1,
          gateMs: 4,
          assembleMs: 2,
          totalMs: 25
        }
      });
      expect(Object.keys(logs[0] as Record<string, unknown>).sort()).toEqual([
        "chunks",
        "diagnostics",
        "elapsedMs",
        "engine",
        "event",
        "jobId",
        "outputChars",
        "sourceChars"
      ]);
      expect(JSON.stringify(logs)).not.toContain(source);
      expect(JSON.stringify(logs)).not.toContain("자연스러운 결과");
    } finally {
      await removeTestRoot(test.outer);
    }
  });

  it("returns an NDJSON EMPTY_INPUT error and releases capacity", async () => {
    const test = await createTestApp({
      transform: async () => {
        throw new Error("engine must not run");
      }
    });
    try {
      const response = await fetch(`${test.baseUrl}/api/transform`, {
        method: "POST",
        headers: { "content-type": "text/plain" },
        body: " \n\t"
      });
      const events = parseNdjson(await response.text());
      expect(events.at(-1)).toMatchObject({
        type: "error",
        code: "EMPTY_INPUT"
      });
      expect(test.queue.stats()).toEqual({ active: 0, queued: 0, reserved: 0 });
    } finally {
      await removeTestRoot(test.outer);
    }
  });

  it("rejects a fourth request before reading its body", async () => {
    const test = await createTestApp({
      transform: async () => {
        throw new Error("not used");
      }
    });
    try {
      test.queue.reserve("one");
      test.queue.reserve("two");
      test.queue.reserve("three");
      const response = await fetch(`${test.baseUrl}/api/transform`, {
        method: "POST",
        headers: { "content-type": "text/plain" },
        body: "이 본문은 읽히면 안 된다."
      });
      expect(response.status).toBe(429);
      expect(await response.json()).toEqual({
        code: "QUEUE_FULL",
        message: "현재 3건이 처리 중입니다. 잠시 후 다시 시도해 주세요."
      });
    } finally {
      await removeTestRoot(test.outer);
    }
  });

  it("aborts active work and deletes its workspace when the browser disconnects", async () => {
    const started = deferred<void>();
    const cancelled = deferred<void>();
    const test = await createTestApp({
      transform: async request => {
        started.resolve();
        return new Promise((_resolve, reject) => {
          const stop = () => {
            cancelled.resolve();
            reject(new EngineError("CLIENT_ABORTED", true, "client left"));
          };
          if (request.signal.aborted) stop();
          else request.signal.addEventListener("abort", stop, { once: true });
        });
      }
    });
    const controller = new AbortController();
    try {
      const response = await fetch(`${test.baseUrl}/api/transform`, {
        method: "POST",
        headers: { "content-type": "text/plain" },
        body: "연결 종료 테스트 원문",
        signal: controller.signal
      });
      await started.promise;
      controller.abort();
      await response.text().catch(() => undefined);

      await Promise.race([
        cancelled.promise,
        new Promise((_, reject) =>
          setTimeout(() => reject(new Error("engine was not cancelled")), 1_000)
        )
      ]);
      for (let attempt = 0; attempt < 20; attempt += 1) {
        if ((await readdir(test.config.runtimeRoot)).length === 0) break;
        await new Promise(resolve => setTimeout(resolve, 25));
      }
      expect(await readdir(test.config.runtimeRoot)).toEqual([]);
      expect(test.queue.stats()).toEqual({ active: 0, queued: 0, reserved: 0 });
    } finally {
      controller.abort();
      await removeTestRoot(test.outer);
    }
  });

  it("routes engine=claude to the Claude engine", async () => {
    let codexCalls = 0;
    let claudeCalls = 0;
    const makeEngine = (
      counter: () => void
    ): { transform(request: HumanizeRequest): Promise<HumanizeResult> } => ({
      async transform(request) {
        counter();
        const finalPath = request.workspace.path("03_reassembled.md");
        await writeFile(finalPath, "결과", "utf8");
        return {
          finalPath,
          sourceChars: 2,
          outputChars: 2,
          chunks: 1,
          warnings: [],
          diagnostics: {
            model: "claude-opus-5",
            reasoningEffort: "medium",
            processingMode: "single",
            routeHint: "standard",
            sourceChars: 2,
            bodyChunks: 1,
            codexCalls: 1,
            retries: 0,
            restoredSentences: 0,
            removedCommas: 0,
            gateCodes: ["GATE_OK"],
            maxObservedCodexConcurrency: 1,
            prepareMs: 1,
            codexMs: 1,
            restoreMs: 0,
            gateMs: 1,
            assembleMs: 1,
            totalMs: 4
          }
        };
      }
    });
    const test = await createTestApp(
      makeEngine(() => { codexCalls += 1; }),
      undefined,
      makeEngine(() => { claudeCalls += 1; })
    );
    try {
      const response = await fetch(
        `${test.baseUrl}/api/transform?engine=claude`,
        {
          method: "POST",
          headers: { "content-type": "text/plain; charset=utf-8" },
          body: "원문"
        }
      );
      expect(response.status).toBe(200);
      const events = parseNdjson(await response.text());
      expect(events.at(-1)?.type).toBe("done");
      expect(claudeCalls).toBe(1);
      expect(codexCalls).toBe(0);
    } finally {
      await removeTestRoot(test.outer);
    }
  });

  it("returns 503 when engine=claude is requested but not configured", async () => {
    const test = await createTestApp({
      transform: async () => {
        throw new Error("must not run");
      }
    });
    try {
      const response = await fetch(
        `${test.baseUrl}/api/transform?engine=claude`,
        {
          method: "POST",
          headers: { "content-type": "text/plain; charset=utf-8" },
          body: "원문"
        }
      );
      expect(response.status).toBe(503);
      expect(await response.json()).toEqual({
        code: "ENGINE_UNAVAILABLE",
        message: "Claude 엔진을 사용할 수 없습니다. 서버에 Claude CLI 설치와 로그인이 필요합니다."
      });
      expect(test.queue.stats()).toEqual({ active: 0, queued: 0, reserved: 0 });
    } finally {
      await removeTestRoot(test.outer);
    }
  });

  it("rejects an unknown engine value", async () => {
    const test = await createTestApp({
      transform: async () => {
        throw new Error("must not run");
      }
    });
    try {
      const response = await fetch(
        `${test.baseUrl}/api/transform?engine=gemini`,
        {
          method: "POST",
          headers: { "content-type": "text/plain; charset=utf-8" },
          body: "원문"
        }
      );
      expect(response.status).toBe(400);
      expect(await response.json()).toEqual({
        code: "INVALID_ENGINE",
        message: "지원하지 않는 변환 엔진입니다."
      });
    } finally {
      await removeTestRoot(test.outer);
    }
  });
});
