// One humanize_text call over MCP. Usage: node convert.mjs <folder> <text> <arm> <port> '<tool arguments as JSON>' [source arm]
// Reads <folder>/<text>.txt (or the result of the source arm) and writes <folder>/<text>.<arm>.out.json. Prints no text.
import { spawn } from 'node:child_process';
import { readFileSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import { createInterface } from 'node:readline';
import { fileURLToPath } from 'node:url';

const [folder, name, arm, port, args = '{}', sourceArm] = process.argv.slice(2);
if (!port) { console.error('Usage: node convert.mjs <folder> <text> <arm> <port> \'<json>\' [source arm]'); process.exit(2); }
const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../../..');
const child = spawn(process.execPath, [path.join(root, 'dist/mcp/server.js')], {
  env: { ...process.env, HUMANIZE_PORTAL_URL: `http://127.0.0.1:${port}` }, stdio: ['pipe', 'pipe', 'ignore'], windowsHide: true
});
const waiting = new Map();
createInterface({ input: child.stdout }).on('line', line => { const message = JSON.parse(line); waiting.get(message.id)?.(message); });
let last = 0;
const send = (method, params) => new Promise(resolve => {
  const id = ++last;
  waiting.set(id, resolve);
  child.stdin.write(`${JSON.stringify({ jsonrpc: '2.0', id, method, params })}\n`);
});

const file = label => path.join(folder, `${name}.${label}.out.json`);
const text = sourceArm ? JSON.parse(readFileSync(file(sourceArm), 'utf8')).parts[0] : readFileSync(path.join(folder, `${name}.txt`), 'utf8');
await send('initialize', { protocolVersion: '2025-11-25', capabilities: {}, clientInfo: { name: 'engine-trial', version: '1' } });
for (let attempt = 1; ; attempt++) {
  const started = Date.now();
  const reply = await send('tools/call', { name: 'humanize_text', arguments: { text, ...JSON.parse(args) } });
  const parts = (reply.result?.content ?? [{ text: JSON.stringify(reply.error) }]).map(part => part.text);
  const error = Boolean(reply.error || reply.result?.isError);
  if (error && parts.join(' ').includes('QUEUE_FULL') && attempt < 60) { await new Promise(resolve => setTimeout(resolve, 10_000)); continue; }
  const seconds = (Date.now() - started) / 1000;
  writeFileSync(file(arm), JSON.stringify({ seconds, error, parts }));
  console.log(`${name}.${arm} ${seconds.toFixed(1)}s ${error ? `ERROR ${parts.join(' ').slice(0, 300)}` : 'ok'}`);
  child.stdin.end();
  break;
}
