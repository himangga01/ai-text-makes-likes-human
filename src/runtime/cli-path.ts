import { existsSync } from "node:fs";
import path from "node:path";
import os from "node:os";
import type { EngineChoice } from "../engine/model-policy.js";

/** What the lookup reads from the machine; tests pass their own. */
export interface CliHost {
  platform: NodeJS.Platform;
  arch: string;
  env: NodeJS.ProcessEnv;
  home: string;
}

/** Where npm keeps the native Codex behind the `codex.cmd` it puts on PATH (@openai/codex, bin/codex.js). npm nests the
 * platform package or places it beside the main one. The launcher itself cannot be spawned without a shell. */
function npmCodex(directory: string, arch: string): string[] {
  if (!existsSync(path.join(directory, "codex.cmd"))) return [];
  const [name, target] = arch === "arm64" ? ["codex-win32-arm64", "aarch64-pc-windows-msvc"] : ["codex-win32-x64", "x86_64-pc-windows-msvc"];
  const scope = path.join(directory, "node_modules", "@openai");
  return [path.join(scope, "codex", "node_modules", "@openai"), scope]
    .map(parent => path.join(parent, name, "vendor", target, "bin", "codex.exe"));
}

/** Resolve native CLIs without invoking a shell or changing the user's login. */
export function resolveCli(kind: EngineChoice, configured = kind as string,
  host: CliHost = { platform: process.platform, arch: process.arch, env: process.env, home: os.homedir() }): string {
  if (configured !== kind) return configured;
  const windows = host.platform === "win32";
  const directories = (host.env.PATH ?? "").split(path.delimiter).filter(Boolean).map(directory => directory.replace(/^"|"$/g, ""));
  const candidates = directories.map(directory => path.join(directory, windows ? `${kind}.exe` : kind));
  if (windows) {
    if (kind === "codex") candidates.push(...directories.flatMap(directory => npmCodex(directory, host.arch)));
    const local = host.env.LOCALAPPDATA ?? path.join(host.home, "AppData", "Local");
    candidates.push(path.join(host.home, ".local", "bin", `${kind}.exe`));
    if (kind === "codex") candidates.push(path.join(local, "Programs", "OpenAI", "Codex", "bin", "codex.exe"));
  }
  return candidates.find(candidate => existsSync(candidate)) ?? configured;
}
