# MCP Server Guide

The portal ships a Model Context Protocol (MCP) server. An MCP client — Claude Code, Codex, or any agent host with
stdio MCP support — can call the portal as tools instead of going through the web page or the skill Gateway.

- Transport: stdio (JSON-RPC 2.0, one message per line). Protocol versions 2025-11-25, 2025-06-18, 2025-03-26 and
  2024-11-05 are negotiated.
- Every tool call is one portal job. The portal's queue, engines, model policy and preservation checks apply
  unchanged, so a result from MCP is exactly what the web page would deliver.
- No extra dependency: the server is plain Node (`src/mcp/`, built to `dist/mcp/server.js`).
- The portal must be running. It is managed by the Hermes service on this Mac (`http://127.0.0.1:7882`).

## Tools

| Tool | Arguments | Result |
|---|---|---|
| `humanize_text` | `text` (required, ≤100,000 chars), `strength`, `engine`, `model`, `effort`, the rule arguments | The verified rewritten text, then a short report: strength, chunks, time and the portal's warnings. |
| `humanize_file` | `path` (required, absolute; `.txt` `.md` `.docx` `.pptx`), `outputPath`, `strength`, `engine`, `model`, `effort`, the rule arguments (TXT/MD only) | Writes a new file next to the source (`<name>-humanized.<ext>`, then `-2`, `-3`…) or at `outputPath`, and reports where. The source file is never changed and no existing file is overwritten. |
| `humanize_status` | none | The portal's health: readiness, CLIs, strength descriptions, model options and defaults, input limits, queue. |

- `strength`: `normal` (default), `medium`, `strong`, `very-strong`, `rewrite`. It applies to text and TXT/MD files.
  DOCX/PPTX keep the default strength (their edits stay inside formatting runs), and the tool refuses a strength for them.
- `engine`: `codex` (default) or `claude`. `model` and `effort` default to the portal's defaults; `humanize_status`
  lists the valid values.
- TXT/MD files are read like the web page reads them (UTF-8, UTF-16 with BOM, or CP949; at most 1 MiB) and written
  back as UTF-8. Office files may be up to 50 MiB, and the portal's other Office limits (expanded size, XML structure,
  text, paragraphs, model batches; see [Documents](documents.md#크기와-파일-제한)) apply: an over-limit file comes back
  as `DOCUMENT_TOO_LARGE` with the portal's Korean message naming the limit, before any model call.
- `outputPath` must be an absolute path to a new file with the source's extension, in the **source file's own folder or
  a folder below it** that already exists. Both folders are compared after resolving symbolic links, and the file is
  created exclusively (never over an existing file). The tool's arguments may come from an agent that read untrusted
  text, so `outputPath` cannot place a file anywhere else the user can write, such as a startup folder. The path is
  checked before the job starts and again just before writing.
- Long jobs send `notifications/progress` when the client passes a progress token. A `notifications/cancelled` from
  the client aborts the portal job.
- Tool failures come back as tool errors (`isError: true`) with the portal's message and code, for example
  `INVALID_MODEL_SETTINGS`, `QUEUE_FULL`, `DOCUMENT_TOO_LARGE` or `PORTAL_UNREACHABLE`.

## Rule arguments

`humanize_text` and `humanize_file` (TXT/MD) accept the owner's terms of one job. Super Sejong runs
a job with rules on every portal, whichever engine the portal was started with; an older portal answers
`RULES_UNAVAILABLE` instead of ignoring them. `rewrite` strength and Office files do not take them yet.

| Argument | Meaning |
|---|---|
| `keep` | Words that must stay as written (names, terms shared between documents). A sentence that lost one is retried once, then put back. |
| `ban` | Words not to use: a string (`"솔루션"`, or `"적습니다 → 기재합니다"` with the word to use instead), or `{"term": "적습니다", "use": "기재합니다"}`. `"~을 통해"` matches after another word. Requested at every strength; a reply that adds a banned word is refused. A banned word also matches at the start of a longer word (`실시` in `실시계획`), so put fixed compounds such as `실시계획` or `수시 위험성평가` in `keep`. |
| `contract` | `national`, `local` or `private` (국가계약, 지방계약, 민간 계약). Only corrections and banned words are requested, and every sentence must keep the number and order of its legal words. |
| `strict` | Default `true`: a reply sentence must also pass the default engine's preservation check. |
| `documentType` | `report`, `safety`, `blog`, `notice` or `promotion` (보고서·제안서, 안전보건 문서, 블로그, 공지·안내문, 홍보글). Sets which expressions are looked for. A report has plain sentence-final verbs (씁니다, 적습니다), spoken words and empty openers replaced at every strength, and the first person, `~을 통해`, `~에 대해` and stock words from `medium` on; what stays is listed. `safety` has the same rules and keeps 144 statutory safety terms. A contract is chosen with `contract` instead. |
| `range` | `wording` (default) or `spelling`: only spelling, spacing and marks are corrected, and an edit that changes a word is refused. A contract always has `spelling`. |
| `ending` | `keep` (default), `nominal` (~함, ~음), `haera` (~한다), `hapsyo` (~합니다) or `haeyo` (~해요). Changes statements only; questions, requests, headings and quotations keep their form. Statements that could not be changed are listed. |
| `rulesPath` | Absolute path of a JSON file with these fields. `keep` and `ban` of the call are added to the file's lists; `contract` and `strict` of the call win. |

At most 300 words per list, 2 to 60 characters each (`use` may be one character). The report after the text lists what was
**not** changed: banned words that stay, statements that kept another ending, report wording that stays, terms of the
other contract law, and contract terms with an official plain wording. Keep a rules file with company or person names outside this public repository. The portal's log holds counts only.

```json
{ "keep": ["본사", "안전관리자"], "ban": ["솔루션", { "term": "적습니다", "use": "기재합니다" }, "~을 통해"], "strict": true }
```

## Register the server

Build once, then register `dist/mcp/server.js` with your client:

- **Mac:** `npm run build`, with the Node of the Hermes service (`~/.hermes/node/bin/node`) or any Node 24.
- **Windows (PowerShell):** `npm.cmd run build`, with the Node.js installed for the portal (`where.exe node`, usually `C:\Program Files\nodejs\node.exe`).

An existing Windows portal does not rebuild while `dist\server.js` exists, so build by hand after pulling. The portal itself is started by the Hermes service on the Mac, and by `start-portal.cmd` on Windows; both listen on `http://127.0.0.1:7882`. In the Windows examples below, `C:\work\ai-text-makes-likes-human` stands for wherever the repository was cloned.

Claude Code (`-s user` makes it available in every project; without it the server is added for the current project
only). Check it with `claude mcp list`, or `/mcp` inside a session:

```bash
# Mac
claude mcp add -s user humanize-kr -- ~/.hermes/node/bin/node /Users/wisdom/wisdom_project/gpt/ai-text-makes-likes-human/dist/mcp/server.js
```

```powershell
# Windows
claude mcp add -s user humanize-kr -- node C:\work\ai-text-makes-likes-human\dist\mcp\server.js
```

Codex stops a tool call after 60 seconds by default, and a rewrite can take several minutes plus queue time, so raise
`tool_timeout_sec` (see [Time limits](#time-limits)). `codex mcp add` cannot set it, so edit the file.

Mac (`~/.codex/config.toml`):

```toml
[mcp_servers.humanize-kr]
command = "/Users/wisdom/.hermes/node/bin/node"
args = ["/Users/wisdom/wisdom_project/gpt/ai-text-makes-likes-human/dist/mcp/server.js"]
tool_timeout_sec = 3600
```

Windows (`%USERPROFILE%\.codex\config.toml`). The single-quoted TOML literal strings keep the backslashes as they are:

```toml
[mcp_servers.humanize-kr]
command = 'C:\Program Files\nodejs\node.exe'
args = ['C:\work\ai-text-makes-likes-human\dist\mcp\server.js']
tool_timeout_sec = 3600
```

To check a registration on either OS:

```bash
claude -p "Call humanize_status once and report the status." --allowedTools mcp__humanize-kr__humanize_status
```

Any other stdio MCP client: command `node`, argument `<repo>/dist/mcp/server.js`.

To try it on the Mac without changing any client configuration:

```bash
echo "Call humanize_status once and report the status." | claude -p --strict-mcp-config \
  --mcp-config '{"mcpServers":{"humanize-kr":{"command":"node","args":["<repo>/dist/mcp/server.js"]}}}' \
  --allowedTools mcp__humanize-kr__humanize_status
```

## Settings

| Variable | Default | Meaning |
|---|---|---|
| `HUMANIZE_PORTAL_URL` | `http://127.0.0.1:7882` | Portal address on this computer. Set it only when the portal listens on another port, e.g. `http://127.0.0.1:7890`. |

The portal accepts connections from its own computer only, so run the MCP server on the portal's computer. Connecting
the MCP server to a portal on another computer is not supported: the portal's public address requires a browser login,
which the MCP server does not perform. `humanize_file` reads and writes files on the computer where the MCP server
runs and uploads them to the portal.

## Time limits

A call lasts as long as its portal job, including time waiting in the queue behind up to two other jobs. Three limits
apply:

| Layer | Limit |
|---|---|
| MCP client | Codex: `tool_timeout_sec`, 60 s by default; set it to `3600` (1 hour) as above, or higher for very long documents. Claude Code: if a call is cut off, start Claude Code with a larger `MCP_TOOL_TIMEOUT` in milliseconds: `MCP_TOOL_TIMEOUT=3600000 claude` on the Mac, `$env:MCP_TOOL_TIMEOUT='3600000'; claude` in Windows PowerShell. |
| MCP server | No limit of its own. It talks to the portal over `node:http`, because Node's built-in `fetch` drops a response that stays silent for 5 minutes, and a queued job or one long chunk sends nothing for that long. |
| Portal | Each chunk may run up to 10 minutes; a chunk that runs longer fails the job with `ENGINE_TIMEOUT`. A stuck job therefore ends on the portal side, and a generous client limit does not leave a call hanging forever. |

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `PORTAL_UNREACHABLE` | The portal is not running or `HUMANIZE_PORTAL_URL` is wrong. On the Mac check `node dist/ops/hermes-service.js status`; on Windows check that the `start-portal.cmd` window is open and `http://localhost:7882` loads. |
| The client gives up after about a minute | The client's tool timeout is shorter than the job. Raise it (Codex `tool_timeout_sec`; Claude Code `MCP_TOOL_TIMEOUT`, in milliseconds); see [Time limits](#time-limits). |
| `ENGINE_TIMEOUT` | One chunk ran longer than 10 minutes on the portal. Retry, or choose a lighter model or effort. |
| `QUEUE_FULL` | Three jobs are already accepted. Retry when the queue drains. |
| `INVALID_MODEL_SETTINGS` | The model or effort is not offered. Call `humanize_status` for the list. |
| "DOCX·PPTX는 … 보통으로만" | A strength was given for an Office file. Drop `strength`. |
| "같은 이름의 파일이 이미 있습니다" | `outputPath` exists. Choose a new path, or omit it for an automatic name. |
| "같은 폴더나 그 하위 폴더에만" | `outputPath` is outside the source file's folder (after resolving links). Choose a path inside it, or omit `outputPath`. |
| "폴더를 찾을 수 없습니다" | The folder of `outputPath` does not exist. The tool does not create folders. |
| `DOCUMENT_TOO_LARGE` | The Office file crossed one of the portal's document limits; the message names it. Split the document and retry. |
