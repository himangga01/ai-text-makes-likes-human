import { mkdir, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { resolveCli } from '../../src/runtime/cli-path.js';
import { makeTestRoot, removeTestRoot } from '../helpers/test-root.js';

let root = '';
beforeEach(async () => { root = await makeTestRoot('cli-path-'); });
afterEach(async () => { await removeTestRoot(root); });

const put = async (...parts: string[]): Promise<string> => {
  const file = path.join(root, ...parts);
  await mkdir(path.dirname(file), { recursive: true });
  await writeFile(file, '');
  return file;
};
const NATIVE = ['codex-win32-x64', 'vendor', 'x86_64-pc-windows-msvc', 'bin', 'codex.exe'];
const host = (...directories: string[]) => ({ platform: 'win32' as const, arch: 'x64', home: path.join(root, 'home'),
  env: { PATH: directories.map(directory => path.join(root, directory)).join(path.delimiter), LOCALAPPDATA: path.join(root, 'local') } });

describe('finding the native CLI on Windows', () => {
  // `npm install -g @openai/codex` puts only codex.cmd on PATH. A .cmd cannot be spawned without a shell, so the portal
  // used to report a logged-in Codex as missing.
  it('finds the program behind an npm launcher', async () => {
    await put('npm', 'codex.cmd');
    const native = await put('npm', 'node_modules', '@openai', 'codex', 'node_modules', '@openai', ...NATIVE);
    expect(resolveCli('codex', 'codex', host('other', 'npm'))).toBe(native);
  });

  it('finds it when npm placed the platform package beside the main one', async () => {
    await put('npm', 'codex.cmd');
    const native = await put('npm', 'node_modules', '@openai', ...NATIVE);
    expect(resolveCli('codex', 'codex', host('npm'))).toBe(native);
  });

  it('prefers a codex.exe on PATH, and an npm launcher to a program outside PATH', async () => {
    await put('npm', 'codex.cmd');
    const native = await put('npm', 'node_modules', '@openai', 'codex', 'node_modules', '@openai', ...NATIVE);
    await put('local', 'Programs', 'OpenAI', 'Codex', 'bin', 'codex.exe');
    expect(resolveCli('codex', 'codex', host('npm'))).toBe(native);
    const direct = await put('tools', 'codex.exe');
    expect(resolveCli('codex', 'codex', host('npm', 'tools'))).toBe(direct);
  });

  it('ignores leftovers of a package whose launcher is gone, and keeps a configured path as it is', async () => {
    await put('npm', 'node_modules', '@openai', 'codex', 'node_modules', '@openai', ...NATIVE);
    expect(resolveCli('codex', 'codex', host('npm'))).toBe('codex');
    expect(resolveCli('codex', 'D:/tools/codex.exe', host('npm'))).toBe('D:/tools/codex.exe');
  });

  it('does not look for npm launchers of another CLI or on another system', async () => {
    await put('npm', 'claude.cmd');
    await put('npm', 'codex.cmd');
    await put('npm', 'node_modules', '@openai', 'codex', 'node_modules', '@openai', ...NATIVE);
    expect(resolveCli('claude', 'claude', host('npm'))).toBe('claude');
    expect(resolveCli('codex', 'codex', { ...host('npm'), platform: 'darwin' })).toBe('codex');
  });
});
