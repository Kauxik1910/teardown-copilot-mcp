"""
MCP Server — exposes Competitive Release Teardown Copilot tools over stdio.

Implements the Model Context Protocol (JSON-RPC 2.0 over newline-delimited
stdin/stdout) with zero external MCP SDK dependencies so it runs on Python 3.9+.

Exposed tools:
- teardown_diff: Diff two REA evidence JSON files
- teardown_synthesize: Generate an evidence-grounded PM brief from a diff JSON
- teardown_report: Render a styled HTML report from a diff JSON and optional brief
- teardown_run: Run the full REA -> diff -> synthesize -> HTML pipeline
"""

import json
import logging
import sys
from pathlib import Path
from typing import Any, Callable, Optional

from . import __version__
from .diff_engine import DiffEntry, DiffReport, compute_diff, diff_from_files
from .llm_synthesizer import synthesize
from .rea_runner import analyze_pair
from .report_generator import render_html

# IMPORTANT: MCP uses stdout for JSON-RPC messages; all logs MUST go to stderr.
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    stream=sys.stderr,
)
logger = logging.getLogger("teardown_copilot.mcp")

SUPPORTED_PROTOCOL_VERSIONS = ("2025-03-26", "2024-11-05")


# ---------------------------------------------------------------------------
# Tool definitions (JSON Schema)
# ---------------------------------------------------------------------------

TOOLS: list[dict[str, Any]] = [
    {
        "name": "teardown_diff",
        "description": (
            "Compute a structural diff between two REA evidence JSON files "
            "(comparing modules, routes, IPC channels, dependencies, feature flags, "
            "and API endpoints). Optionally saves diff.json to disk."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "v1_evidence_path": {
                    "type": "string",
                    "description": "Path to the baseline (v1) REA evidence JSON file.",
                },
                "v2_evidence_path": {
                    "type": "string",
                    "description": "Path to the target (v2) REA evidence JSON file.",
                },
                "v1_label": {
                    "type": "string",
                    "description": "Display label for the old version (default: 'v1').",
                    "default": "v1",
                },
                "v2_label": {
                    "type": "string",
                    "description": "Display label for the new version (default: 'v2').",
                    "default": "v2",
                },
                "output_path": {
                    "type": "string",
                    "description": "Optional file path to write the diff JSON output.",
                },
            },
            "required": ["v1_evidence_path", "v2_evidence_path"],
        },
    },
    {
        "name": "teardown_synthesize",
        "description": (
            "Synthesize an evidence-grounded PM teardown brief (Markdown) from a "
            "diff JSON file. Uses a configured LLM provider (OPENAI_API_KEY, "
            "ANTHROPIC_API_KEY, or GOOGLE_API_KEY) or falls back to a structured "
            "citation-preserving template."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "diff_json_path": {
                    "type": "string",
                    "description": "Path to a diff.json file produced by teardown_diff.",
                },
                "context": {
                    "type": "string",
                    "description": "Optional context string (e.g., 'SampleApp v1.0 -> v2.0').",
                    "default": "",
                },
                "provider": {
                    "type": "string",
                    "enum": ["openai", "anthropic", "gemini"],
                    "description": "Optional LLM provider override; auto-detects if omitted.",
                },
                "model": {
                    "type": "string",
                    "description": "Optional model override for the chosen provider.",
                },
                "output_path": {
                    "type": "string",
                    "description": "Optional file path to write the generated brief.md.",
                },
            },
            "required": ["diff_json_path"],
        },
    },
    {
        "name": "teardown_report",
        "description": (
            "Render a self-contained styled HTML teardown report from an existing "
            "diff JSON file and an optional Markdown brief."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "diff_json_path": {
                    "type": "string",
                    "description": "Path to a diff.json file produced by teardown_diff.",
                },
                "output_path": {
                    "type": "string",
                    "description": "File path to write the HTML report (default: './teardown-output/teardown-report.html').",
                    "default": "./teardown-output/teardown-report.html",
                },
                "brief_path": {
                    "type": "string",
                    "description": "Optional path to a Markdown brief file to embed.",
                },
                "brief_markdown": {
                    "type": "string",
                    "description": "Optional inline Markdown brief string (used if brief_path is omitted).",
                    "default": "",
                },
                "context": {
                    "type": "string",
                    "description": "Optional context string shown in the report header.",
                    "default": "",
                },
            },
            "required": ["diff_json_path"],
        },
    },
    {
        "name": "teardown_run",
        "description": (
            "Run the full teardown pipeline on two app directories or bundles: "
            "REA analysis -> structural diff -> brief synthesis -> HTML report. "
            "Requires the REA CLI (`rea` or `npx rea-agents`) to be available."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "v1_path": {
                    "type": "string",
                    "description": "Path to the baseline (v1) app directory or bundle.",
                },
                "v2_path": {
                    "type": "string",
                    "description": "Path to the target (v2) app directory or bundle.",
                },
                "output_dir": {
                    "type": "string",
                    "description": "Directory for evidence, diff, brief, and HTML outputs (default: './teardown-output').",
                    "default": "./teardown-output",
                },
                "context": {
                    "type": "string",
                    "description": "Optional context string (e.g., 'Slack v4.38 -> v4.39').",
                    "default": "",
                },
                "v1_label": {
                    "type": "string",
                    "description": "Display label for v1 (default: 'v1').",
                    "default": "v1",
                },
                "v2_label": {
                    "type": "string",
                    "description": "Display label for v2 (default: 'v2').",
                    "default": "v2",
                },
                "provider": {
                    "type": "string",
                    "enum": ["openai", "anthropic", "gemini"],
                    "description": "Optional LLM provider override.",
                },
                "model": {
                    "type": "string",
                    "description": "Optional LLM model override.",
                },
                "no_llm": {
                    "type": "boolean",
                    "description": "If true, skip LLM synthesis and render diff tables only.",
                    "default": False,
                },
            },
            "required": ["v1_path", "v2_path"],
        },
    },
]


# ---------------------------------------------------------------------------
# Helpers & tool handlers
# ---------------------------------------------------------------------------

def _load_diff_report(diff_json_path: Path) -> DiffReport:
    """Load a serialized diff.json file back into a DiffReport instance."""
    if not diff_json_path.exists():
        raise FileNotFoundError(f"Diff JSON file not found: {diff_json_path}")
    data = json.loads(diff_json_path.read_text())
    return DiffReport(
        v1_label=data.get("v1_label", "v1"),
        v2_label=data.get("v2_label", "v2"),
        stats=data.get("stats", {}),
        entries=[DiffEntry(**entry) for entry in data.get("entries", [])],
    )


def _handle_teardown_diff(args: dict[str, Any]) -> dict[str, Any]:
    v1_path = Path(args["v1_evidence_path"])
    v2_path = Path(args["v2_evidence_path"])
    if not v1_path.exists():
        raise FileNotFoundError(f"v1 evidence file not found: {v1_path}")
    if not v2_path.exists():
        raise FileNotFoundError(f"v2 evidence file not found: {v2_path}")

    v1_label = args.get("v1_label") or "v1"
    v2_label = args.get("v2_label") or "v2"
    report = diff_from_files(v1_path, v2_path, v1_label=v1_label, v2_label=v2_label)
    payload = report.to_dict()

    output_path_str = args.get("output_path")
    if output_path_str:
        out = Path(output_path_str)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(payload, indent=2))
        payload["output_path"] = str(out.resolve())

    return payload


def _handle_teardown_synthesize(args: dict[str, Any]) -> dict[str, Any]:
    diff_report = _load_diff_report(Path(args["diff_json_path"]))
    brief_md = synthesize(
        diff_report,
        provider=args.get("provider"),
        model=args.get("model"),
        context=args.get("context") or "",
    )

    result: dict[str, Any] = {
        "v1_label": diff_report.v1_label,
        "v2_label": diff_report.v2_label,
        "brief_markdown": brief_md,
    }
    output_path_str = args.get("output_path")
    if output_path_str:
        out = Path(output_path_str)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(brief_md)
        result["output_path"] = str(out.resolve())

    return result


def _handle_teardown_report(args: dict[str, Any]) -> dict[str, Any]:
    diff_report = _load_diff_report(Path(args["diff_json_path"]))

    brief_md = args.get("brief_markdown") or ""
    brief_path_str = args.get("brief_path")
    if brief_path_str:
        bp = Path(brief_path_str)
        if not bp.exists():
            raise FileNotFoundError(f"Brief file not found: {bp}")
        brief_md = bp.read_text()

    out = Path(args.get("output_path") or "./teardown-output/teardown-report.html")
    render_html(
        diff_report,
        brief_markdown=brief_md,
        context=args.get("context") or "",
        output_path=out,
    )

    return {
        "output_path": str(out.resolve()),
        "v1_label": diff_report.v1_label,
        "v2_label": diff_report.v2_label,
        "summary": {
            "total_changes": len(diff_report.entries),
            "added": len(diff_report.added),
            "removed": len(diff_report.removed),
            "changed": len(diff_report.changed),
        },
    }


def _handle_teardown_run(args: dict[str, Any]) -> dict[str, Any]:
    v1_path = Path(args["v1_path"])
    v2_path = Path(args["v2_path"])
    if not v1_path.exists():
        raise FileNotFoundError(f"v1 app path not found: {v1_path}")
    if not v2_path.exists():
        raise FileNotFoundError(f"v2 app path not found: {v2_path}")

    output_dir = Path(args.get("output_dir") or "./teardown-output")
    output_dir.mkdir(parents=True, exist_ok=True)

    r1, r2 = analyze_pair(v1_path, v2_path, output_dir)
    if not r1.success:
        raise RuntimeError(f"v1 REA analysis failed: {r1.error}")
    if not r2.success:
        raise RuntimeError(f"v2 REA analysis failed: {r2.error}")

    v1_label = args.get("v1_label") or "v1"
    v2_label = args.get("v2_label") or "v2"
    context = args.get("context") or ""

    diff_report = compute_diff(r1.raw_evidence, r2.raw_evidence, v1_label, v2_label)
    diff_path = output_dir / "diff.json"
    diff_path.write_text(diff_report.to_json())

    brief = ""
    brief_path: Optional[Path] = None
    if not args.get("no_llm", False):
        brief = synthesize(
            diff_report,
            provider=args.get("provider"),
            model=args.get("model"),
            context=context,
        )
        brief_path = output_dir / "brief.md"
        brief_path.write_text(brief)

    report_path = output_dir / "teardown-report.html"
    render_html(diff_report, brief_markdown=brief, context=context, output_path=report_path)

    return {
        "v1_evidence_path": str(r1.evidence_path.resolve()),
        "v2_evidence_path": str(r2.evidence_path.resolve()),
        "diff_path": str(diff_path.resolve()),
        "brief_path": str(brief_path.resolve()) if brief_path else None,
        "report_path": str(report_path.resolve()),
        "summary": diff_report.to_dict()["summary"],
    }


TOOL_HANDLERS: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
    "teardown_diff": _handle_teardown_diff,
    "teardown_synthesize": _handle_teardown_synthesize,
    "teardown_report": _handle_teardown_report,
    "teardown_run": _handle_teardown_run,
}


# ---------------------------------------------------------------------------
# JSON-RPC 2.0 dispatcher
# ---------------------------------------------------------------------------

def _success_response(req_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _error_response(req_id: Any, code: int, message: str) -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": code, "message": message},
    }


def handle_message(message: dict[str, Any]) -> Optional[dict[str, Any]]:
    """
    Process a single JSON-RPC 2.0 request or notification.

    Returns a response dict for requests (messages with an 'id'), or None
    for notifications.
    """
    req_id = message.get("id")
    method = message.get("method")
    params = message.get("params") or {}

    if not method:
        if req_id is not None:
            return _error_response(req_id, -32600, "Invalid Request: missing method")
        return None

    # Notifications have no 'id' and must not receive a response.
    if req_id is None:
        logger.debug(f"Received notification: {method}")
        return None

    if method == "initialize":
        requested = params.get("protocolVersion")
        negotiated = (
            requested
            if requested in SUPPORTED_PROTOCOL_VERSIONS
            else SUPPORTED_PROTOCOL_VERSIONS[0]
        )
        return _success_response(
            req_id,
            {
                "protocolVersion": negotiated,
                "capabilities": {"tools": {}},
                "serverInfo": {
                    "name": "teardown-copilot",
                    "version": __version__,
                },
            },
        )

    if method == "ping":
        return _success_response(req_id, {})

    if method == "tools/list":
        return _success_response(req_id, {"tools": TOOLS})

    if method == "tools/call":
        tool_name = params.get("name")
        arguments = params.get("arguments") or {}
        handler = TOOL_HANDLERS.get(tool_name)
        if handler is None:
            return _error_response(req_id, -32602, f"Unknown tool: {tool_name}")

        try:
            output = handler(arguments)
            return _success_response(
                req_id,
                {
                    "content": [{"type": "text", "text": json.dumps(output, indent=2)}],
                    "isError": False,
                },
            )
        except Exception as exc:
            logger.exception(f"Tool '{tool_name}' failed")
            return _success_response(
                req_id,
                {
                    "content": [{"type": "text", "text": f"Error: {exc}"}],
                    "isError": True,
                },
            )

    return _error_response(req_id, -32601, f"Method not found: {method}")


def serve_stdio(stdin=None, stdout=None) -> None:
    """Run the blocking newline-delimited JSON-RPC stdio loop."""
    in_stream = stdin or sys.stdin
    out_stream = stdout or sys.stdout

    logger.info("teardown-copilot MCP server starting on stdio")
    for raw_line in in_stream:
        line = raw_line.strip()
        if not line:
            continue

        try:
            message = json.loads(line)
        except json.JSONDecodeError as exc:
            resp = _error_response(None, -32700, f"Parse error: {exc}")
            out_stream.write(json.dumps(resp) + "\n")
            out_stream.flush()
            continue

        response = handle_message(message)
        if response is not None:
            out_stream.write(json.dumps(response) + "\n")
            out_stream.flush()


def main() -> None:
    """Console script entrypoint for `teardown-mcp`."""
    serve_stdio()


if __name__ == "__main__":
    main()
