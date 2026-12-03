# Competitive Release Teardown Copilot — MCP Server Guide

A complete guide to installing, configuring, testing, and using the **`teardown-copilot`** Model Context Protocol (MCP) server.

---

## Table of Contents

1. [Overview & Architecture](#1-overview--architecture)
2. [Prerequisites & Installation](#2-prerequisites--installation)
3. [Connecting to MCP Clients](#3-connecting-to-mcp-clients)
   - [Antigravity (Workspace Plugin — Automatic)](#antigravity-workspace-plugin--automatic)
   - [Antigravity (Global Config)](#antigravity-global-config)
   - [Other MCP Clients (Claude Desktop, Cursor, etc.)](#other-mcp-clients-claude-desktop-cursor-etc)
4. [Tool Reference](#4-tool-reference)
   - [`teardown_diff`](#teardown_diff)
   - [`teardown_synthesize`](#teardown_synthesize)
   - [`teardown_report`](#teardown_report)
   - [`teardown_run`](#teardown_run)
5. [Walkthroughs](#5-walkthroughs)
   - [Quick Demo Using Included Sample Evidence](#quick-demo-using-included-sample-evidence)
   - [Full Pipeline on a Real Electron / Web App](#full-pipeline-on-a-real-electron--web-app)
6. [Configuring an LLM Provider](#6-configuring-an-llm-provider)
7. [Manual Stdio Testing (JSON-RPC 2.0)](#7-manual-stdio-testing-json-rpc-20)
8. [Troubleshooting](#8-troubleshooting)

---

## 1. Overview & Architecture

The MCP server lives in [`src/teardown_copilot/mcp_server.py`](../src/teardown_copilot/mcp_server.py) and speaks **newline-delimited JSON-RPC 2.0 over stdio** (supporting MCP protocol versions `2025-03-26` and `2024-11-05`). It has **zero external MCP SDK dependencies** and runs on Python 3.9+.

```text
MCP Client (Antigravity / IDE / Agent)
   │  JSON-RPC 2.0 over stdin/stdout
   ▼
teardown_copilot.mcp_server
   ├── teardown_diff        ──▶ diff_engine.diff_from_files()
   ├── teardown_synthesize  ──▶ llm_synthesizer.synthesize()
   ├── teardown_report      ──▶ report_generator.render_html()
   └── teardown_run         ──▶ rea_runner.analyze_pair() → diff → synthesize → HTML
```

> **Note:** All diagnostic logs are written strictly to `stderr`, keeping `stdout` dedicated to clean JSON-RPC messages.

---

## 2. Prerequisites & Installation

- **Python 3.9+**
- **(Optional) REA CLI** — only needed for `teardown_run` when analyzing raw app bundles/directories directly:
  ```bash
  npm install -g rea-agents@6.10.1
  ```
- **(Optional) LLM API key** — for AI-synthesized PM briefs (`teardown_synthesize` / `teardown_run`). Without a key, the server automatically falls back to a citation-preserving structured template.

### Install the Package

```bash
git clone https://github.com/Kauxik1910/teardown-copilot-mcp.git
cd teardown-copilot-mcp

# Core install (includes CLI `teardown` and MCP server `teardown-mcp`)
pip install -e .

# Optional: install LLM provider SDKs you plan to use
pip install -e ".[openai]"      # for OpenAI
pip install -e ".[anthropic]"   # for Anthropic Claude
pip install -e ".[google]"      # for Google Gemini

# Optional: dev/test dependencies
pip install -e ".[dev]"
```

Verify the MCP binary/module runs:

```bash
python3 -m teardown_copilot.mcp_server --help 2>/dev/null || \
printf '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26"}}\n' | python3 -m teardown_copilot.mcp_server
```

---

## 3. Connecting to MCP Clients

### Antigravity (Workspace Plugin — Automatic)

This repository already ships an Antigravity plugin at `.agents/plugins/teardown-copilot/`:

- `.agents/plugins/teardown-copilot/plugin.json`
- `.agents/plugins/teardown-copilot/mcp_config.json`

When you open this repository in Antigravity (after `pip install -e .`), the `teardown-copilot` MCP server is discovered automatically. You can inspect it in **Additional Options (...) > MCP Servers**.

### Antigravity (Global Config)

To make `teardown-copilot` available in **every** workspace, add it to `~/.gemini/config/mcp_config.json`:

```json
{
  "mcpServers": {
    "teardown-copilot": {
      "command": "python3",
      "args": ["-m", "teardown_copilot.mcp_server"]
    }
  }
}
```

If you want LLM synthesis enabled inside the MCP server process, pass your API key via `env` (choose one):

```json
{
  "mcpServers": {
    "teardown-copilot": {
      "command": "python3",
      "args": ["-m", "teardown_copilot.mcp_server"],
      "env": {
        "GOOGLE_API_KEY": "your-key-here"
      }
    }
  }
}
```

*(If `teardown-copilot` is installed in a virtualenv rather than system Python, set `"command"` to `/abs/path/to/.venv/bin/python` or `/abs/path/to/.venv/bin/teardown-mcp` with `"args": []`.)*

### Other MCP Clients (Claude Desktop, Cursor, etc.)

Any stdio-compatible MCP client can launch the server using the same `mcpServers` block:

```json
{
  "mcpServers": {
    "teardown-copilot": {
      "command": "/abs/path/to/python3",
      "args": ["-m", "teardown_copilot.mcp_server"],
      "env": {
        "OPENAI_API_KEY": "sk-..."
      }
    }
  }
}
```

---

## 4. Tool Reference

### `teardown_diff`

Computes a structural diff between two REA evidence JSON files across six categories: `modules`, `routes`, `ipc_channels`, `dependencies`, `feature_flags`, and `api_endpoints`.

**Parameters:**

| Name | Type | Required | Default | Description |
|---|---|---|---|---|
| `v1_evidence_path` | `string` | Yes | — | Path to the baseline (`v1`) REA evidence JSON file. |
| `v2_evidence_path` | `string` | Yes | — | Path to the target (`v2`) REA evidence JSON file. |
| `v1_label` | `string` | No | `"v1"` | Display label for the old version. |
| `v2_label` | `string` | No | `"v2"` | Display label for the new version. |
| `output_path` | `string` | No | — | Optional file path to save `diff.json`. |

**Example Call:**

```json
{
  "name": "teardown_diff",
  "arguments": {
    "v1_evidence_path": "sample_data/v1-evidence.json",
    "v2_evidence_path": "sample_data/v2-evidence.json",
    "v1_label": "SampleApp v1.0",
    "v2_label": "SampleApp v2.0",
    "output_path": "teardown-output/diff.json"
  }
}
```

**Returns:** JSON containing `v1_label`, `v2_label`, `stats` (per-category counts), `entries` (every added/removed/changed item with `evidence_id` and `details`), `summary` (`total_changes`, `added`, `removed`, `changed`), and `output_path` (if provided).

---

### `teardown_synthesize`

Generates an evidence-grounded PM teardown brief (Markdown) from a `diff.json` file. Enforces strict citation rules (`[evidence: <id_or_name>]`) and places unverifiable behavior under **Open Unknowns & Hypotheses**.

**Parameters:**

| Name | Type | Required | Default | Description |
|---|---|---|---|---|
| `diff_json_path` | `string` | Yes | — | Path to a `diff.json` file produced by `teardown_diff`. |
| `context` | `string` | No | `""` | Context string (e.g., `"Notion v3.1 -> v3.2, desktop app"`). |
| `provider` | `string` | No | auto-detect | `"openai"`, `"anthropic"`, or `"gemini"`. |
| `model` | `string` | No | provider default | Override the default model for the chosen provider. |
| `output_path` | `string` | No | — | Optional file path to save `brief.md`. |

**Example Call:**

```json
{
  "name": "teardown_synthesize",
  "arguments": {
    "diff_json_path": "teardown-output/diff.json",
    "context": "SampleApp v1.0 -> v2.0",
    "output_path": "teardown-output/brief.md"
  }
}
```

**Returns:** JSON containing `v1_label`, `v2_label`, `brief_markdown`, and `output_path` (if provided).

---

### `teardown_report`

Renders a self-contained dark-theme HTML report containing summary stat cards, the PM brief (if supplied), and categorized diff tables with evidence IDs.

**Parameters:**

| Name | Type | Required | Default | Description |
|---|---|---|---|---|
| `diff_json_path` | `string` | Yes | — | Path to a `diff.json` file produced by `teardown_diff`. |
| `output_path` | `string` | No | `"./teardown-output/teardown-report.html"` | Destination HTML file path. |
| `brief_path` | `string` | No | — | Path to a Markdown brief file to embed. |
| `brief_markdown` | `string` | No | `""` | Inline Markdown brief (used if `brief_path` is omitted). |
| `context` | `string` | No | `""` | Context string displayed in the report header. |

**Example Call:**

```json
{
  "name": "teardown_report",
  "arguments": {
    "diff_json_path": "teardown-output/diff.json",
    "brief_path": "teardown-output/brief.md",
    "context": "SampleApp v1.0 -> v2.0",
    "output_path": "teardown-output/teardown-report.html"
  }
}
```

**Returns:** JSON containing resolved `output_path`, `v1_label`, `v2_label`, and `summary`.

---

### `teardown_run`

Runs the entire 4-stage pipeline end-to-end on two raw application directories or bundles:
1. Run `rea analyze-javascript-application` on both `v1_path` and `v2_path`
2. Compute structural diff (`diff.json`)
3. Synthesize PM brief (`brief.md`, unless `no_llm: true`)
4. Render HTML report (`teardown-report.html`)

**Parameters:**

| Name | Type | Required | Default | Description |
|---|---|---|---|---|
| `v1_path` | `string` | Yes | — | Path to the baseline (`v1`) app directory, `.asar`, or bundle. |
| `v2_path` | `string` | Yes | — | Path to the target (`v2`) app directory, `.asar`, or bundle. |
| `output_dir` | `string` | No | `"./teardown-output"` | Directory for all output files. |
| `context` | `string` | No | `""` | Context string for synthesis and report header. |
| `v1_label` | `string` | No | `"v1"` | Display label for `v1`. |
| `v2_label` | `string` | No | `"v2"` | Display label for `v2`. |
| `provider` | `string` | No | auto-detect | `"openai"`, `"anthropic"`, or `"gemini"`. |
| `model` | `string` | No | provider default | Override the default model for the chosen provider. |
| `no_llm` | `boolean` | No | `false` | If `true`, skip synthesis and render diff tables only. |

**Example Call:**

```json
{
  "name": "teardown_run",
  "arguments": {
    "v1_path": "/abs/path/to/app-v1",
    "v2_path": "/abs/path/to/app-v2",
    "v1_label": "v4.38",
    "v2_label": "v4.39",
    "context": "Slack Desktop v4.38 -> v4.39",
    "output_dir": "./teardown-output/slack-4.39"
  }
}
```

---

## 5. Walkthroughs

### Quick Demo Using Included Sample Evidence

You can prompt your MCP-enabled agent with:

> *"Use `teardown_diff` on `sample_data/v1-evidence.json` and `sample_data/v2-evidence.json` saving to `teardown-output/diff.json`, then run `teardown_synthesize` and `teardown_report` to generate `teardown-output/report.html`."*

Expected results on the sample dataset:
- **25 total changes**: 15 added, 3 removed, 7 changed
- Highlights include new AI chat/local inference modules (`mod-008`, `mod-009`), IPC channels (`ai:run-local-inference`, `ai:stream-response`), routes (`/ai-chat`, `/team/analytics`), dependencies (`@anthropic-ai/sdk`, `onnxruntime-node`), and feature flags (`enable_ai_chat`, `enable_local_ai_mode`, `enable_team_analytics_v2`).

### Full Pipeline on a Real Electron / Web App

1. Install REA: `npm install -g rea-agents@6.10.1`
2. Prepare two extracted builds (e.g., two sequential releases of an open-source Electron app such as Joplin or Standard Notes).
3. Ask the agent to run `teardown_run` pointing at both absolute paths.
4. Open the generated `teardown-report.html` in your browser.

---

## 6. Configuring an LLM Provider

`teardown_synthesize` auto-detects the first configured environment variable in this order:

| Provider | Env Variable | Default Model | Extra Dependency |
|---|---|---|---|
| OpenAI | `OPENAI_API_KEY` | `gpt-4o` | `pip install -e ".[openai]"` |
| Anthropic | `ANTHROPIC_API_KEY` | `claude-sonnet-4-20250514` | `pip install -e ".[anthropic]"` |
| Google Gemini | `GOOGLE_API_KEY` | `gemini-2.0-flash` | `pip install -e ".[google]"` |

If no key is set, the server does not fail — it falls back to a deterministic Markdown template organized by change category with all `[evidence: <id>]` citations preserved and an explicit **Open Unknowns** note.

---

## 7. Manual Stdio Testing (JSON-RPC 2.0)

You can test the server directly from a shell without any MCP client:

```bash
printf '%s\n' \
  '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26"}}' \
  '{"jsonrpc":"2.0","method":"notifications/initialized"}' \
  '{"jsonrpc":"2.0","id":2,"method":"tools/list"}' \
  '{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"teardown_diff","arguments":{"v1_evidence_path":"sample_data/v1-evidence.json","v2_evidence_path":"sample_data/v2-evidence.json","output_path":"teardown-output/manual-diff.json"}}}' \
| python3 -m teardown_copilot.mcp_server
```

Or run the unit & integration test suite:

```bash
pytest tests/ -v
```

---

## 8. Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `ModuleNotFoundError: No module named 'teardown_copilot'` | Package isn't installed in the Python interpreter configured in `mcp_config.json`. | Run `pip install -e .` using the exact `python3` binary listed in `mcp_config.json`, or point `"command"` at your venv's `python`. |
| `teardown_run` fails with `Neither rea nor npx found on PATH` | REA CLI isn't installed or Node isn't on the MCP server's `PATH`. | Install `npm install -g rea-agents@6.10.1` and ensure `node`/`rea` directory is on `PATH` (or in `mcp_config.json` `env.PATH`). |
| `teardown_synthesize` returns template-only output | No LLM API key env var is visible to the MCP server process. | Add `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, or `GOOGLE_API_KEY` inside `mcp_config.json` under `env`, plus `pip install -e ".[provider]"`. |
| Tool returns `isError: true` with `file not found` | Relative paths resolved from a different working directory than expected. | Pass absolute file paths when calling tools from external directories. |
