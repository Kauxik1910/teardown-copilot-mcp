# Competitive Release Teardown Copilot

> Turn manual, subjective competitor release teardowns into automated, evidence-grounded Product Briefs powered by REA.

## Quick Start

```bash
# Install
pip install -e .

# Full pipeline — analyze two app versions end-to-end
teardown run ./app-v1 ./app-v2 \
  --context "Notion v3.1 → v3.2" \
  --v1-label "v3.1" --v2-label "v3.2"

# Or work with existing REA evidence files
teardown diff ./v1-evidence.json ./v2-evidence.json
teardown report ./teardown-output/diff.json --brief ./teardown-output/brief.md
```

## Prerequisites

- **Python 3.9+**
- **REA CLI** — `npm install -g rea-agents@6.10.1` (or use via `npx`)
- **(Optional) LLM API key** — set one of:
  - `OPENAI_API_KEY`
  - `ANTHROPIC_API_KEY`
  - `GOOGLE_API_KEY`

Without an LLM key, the tool still generates a structured template-based report.

## How It Works

```
App v1 + v2 bundles
      │
      ▼
REA CLI (analyze-javascript-application --json)
      │
      ▼
Evidence files + summary views
      │
      ▼
Diff Engine (structural comparison)
      │
      ▼
LLM Synthesis (citation-grounded, no hallucinations)
      │
      ▼
Styled HTML Report
```

## Project Structure

```
src/teardown_copilot/
├── __init__.py            # Package init
├── cli.py                 # Click CLI entrypoint
├── mcp_server.py          # Stdio MCP server (exposes teardown_* tools)
├── rea_runner.py          # REA CLI wrapper
├── diff_engine.py         # Structural diff computation
├── llm_synthesizer.py     # LLM-agnostic synthesis with strict prompting
└── report_generator.py    # Jinja2 → styled HTML report

.agents/plugins/teardown-copilot/
├── plugin.json            # Antigravity workspace plugin manifest
└── mcp_config.json        # Registers the teardown-copilot MCP server

tests/                     # Pytest test suite
sample_data/               # Sample evidence files for testing
```

## Antigravity MCP Server

> 📖 **Full setup, tool schemas, JSON-RPC examples, and troubleshooting:** see **[docs/MCP_GUIDE.md](docs/MCP_GUIDE.md)**.

This repo ships an Antigravity plugin at `.agents/plugins/teardown-copilot/` that registers the `teardown-copilot` stdio MCP server (`python3 -m teardown_copilot.mcp_server`, or `teardown-mcp`).

Exposed MCP tools:

| Tool | Description |
|------|-------------|
| `teardown_diff` | Diff two REA evidence JSON files |
| `teardown_synthesize` | Generate an evidence-grounded Markdown brief from `diff.json` |
| `teardown_report` | Render a styled HTML report from `diff.json` + optional brief |
| `teardown_run` | Run the full `REA → diff → brief → HTML` pipeline |

To enable it globally across all Antigravity workspaces instead of just this repo, copy `.agents/plugins/teardown-copilot/mcp_config.json` into `~/.gemini/config/mcp_config.json`.

## CLI Commands

| Command | Description |
|---------|-------------|
| `teardown run <v1> <v2>` | Full pipeline: REA → diff → synthesize → HTML |
| `teardown diff <v1.json> <v2.json>` | Diff two existing evidence files |
| `teardown report <diff.json>` | Generate HTML from existing diff + brief |

### Common Options

- `--context "App Name vX → vY"` — context string shown in the report
- `--provider openai|anthropic|gemini` — force a specific LLM provider
- `--no-llm` — skip LLM synthesis, use template-only output
- `--output ./path` — output directory
- `-v` — verbose logging

## Running Tests

```bash
pip install -e ".[dev]"
pytest tests/ -v
```

## Demo with Sample Data

```bash
# Try the diff engine on included sample data (no REA or LLM needed)
teardown diff sample_data/v1-evidence.json sample_data/v2-evidence.json
teardown report teardown-output/diff.json -o teardown-output/sample-report.html
```

## LLM Hallucination Prevention

The LLM synthesis step uses a strict system prompt that enforces:

1. **Every claim must cite an `evidence_id` or module name** — no unsourced statements
2. **Unverifiable observations go under "Open Unknowns"** — never stated as fact
3. **PM-oriented framing** — explains *why it matters*, not just *what changed*

Without an API key, the tool falls back to a structured template that organizes the diff data without interpretation.
