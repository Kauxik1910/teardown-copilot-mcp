"""Tests for the stdio MCP server."""

import json
import subprocess
import sys
from pathlib import Path

from teardown_copilot.mcp_server import TOOLS, handle_message

SAMPLE_DIR = Path(__file__).parent.parent / "sample_data"


class TestMCPProtocol:
    """JSON-RPC 2.0 & MCP lifecycle tests."""

    def test_initialize_negotiates_protocol_and_tools_capability(self):
        resp = handle_message({
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2025-03-26"},
        })
        assert resp["id"] == 1
        assert resp["result"]["protocolVersion"] == "2025-03-26"
        assert "tools" in resp["result"]["capabilities"]
        assert resp["result"]["serverInfo"]["name"] == "teardown-copilot"

    def test_notifications_return_none(self):
        resp = handle_message({
            "jsonrpc": "2.0",
            "method": "notifications/initialized",
        })
        assert resp is None

    def test_ping(self):
        resp = handle_message({"jsonrpc": "2.0", "id": 2, "method": "ping"})
        assert resp == {"jsonrpc": "2.0", "id": 2, "result": {}}

    def test_unknown_method_returns_jsonrpc_error(self):
        resp = handle_message({"jsonrpc": "2.0", "id": 3, "method": "does/not/exist"})
        assert resp["error"]["code"] == -32601

    def test_tools_list_exposes_expected_tools(self):
        resp = handle_message({"jsonrpc": "2.0", "id": 4, "method": "tools/list"})
        names = {t["name"] for t in resp["result"]["tools"]}
        assert names == {
            "teardown_diff",
            "teardown_synthesize",
            "teardown_report",
            "teardown_run",
        }
        assert len(resp["result"]["tools"]) == len(TOOLS)


class TestMCPTools:
    """End-to-end tool call tests over handle_message and stdio."""

    def test_teardown_diff_synthesize_and_report_pipeline(self, tmp_path, monkeypatch):
        # Force template fallback (no external API calls)
        monkeypatch.delenv("OPENAI_API_KEY", raising=False)
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
        monkeypatch.delenv("GOOGLE_API_KEY", raising=False)

        diff_out = tmp_path / "diff.json"
        diff_resp = handle_message({
            "jsonrpc": "2.0",
            "id": 10,
            "method": "tools/call",
            "params": {
                "name": "teardown_diff",
                "arguments": {
                    "v1_evidence_path": str(SAMPLE_DIR / "v1-evidence.json"),
                    "v2_evidence_path": str(SAMPLE_DIR / "v2-evidence.json"),
                    "v1_label": "v1.0",
                    "v2_label": "v2.0",
                    "output_path": str(diff_out),
                },
            },
        })
        assert diff_resp["result"]["isError"] is False
        assert diff_out.exists()
        diff_payload = json.loads(diff_resp["result"]["content"][0]["text"])
        assert diff_payload["summary"]["added"] == 15

        brief_out = tmp_path / "brief.md"
        synth_resp = handle_message({
            "jsonrpc": "2.0",
            "id": 11,
            "method": "tools/call",
            "params": {
                "name": "teardown_synthesize",
                "arguments": {
                    "diff_json_path": str(diff_out),
                    "context": "SampleApp v1.0 -> v2.0",
                    "output_path": str(brief_out),
                },
            },
        })
        assert synth_resp["result"]["isError"] is False
        assert brief_out.exists()

        html_out = tmp_path / "report.html"
        report_resp = handle_message({
            "jsonrpc": "2.0",
            "id": 12,
            "method": "tools/call",
            "params": {
                "name": "teardown_report",
                "arguments": {
                    "diff_json_path": str(diff_out),
                    "brief_path": str(brief_out),
                    "context": "SampleApp v1.0 -> v2.0",
                    "output_path": str(html_out),
                },
            },
        })
        assert report_resp["result"]["isError"] is False
        assert html_out.exists()
        assert "SampleApp v1.0 -&gt; v2.0" in html_out.read_text() or "SampleApp v1.0 -> v2.0" in html_out.read_text()

    def test_missing_file_returns_tool_error(self, tmp_path):
        resp = handle_message({
            "jsonrpc": "2.0",
            "id": 13,
            "method": "tools/call",
            "params": {
                "name": "teardown_diff",
                "arguments": {
                    "v1_evidence_path": str(tmp_path / "missing-v1.json"),
                    "v2_evidence_path": str(tmp_path / "missing-v2.json"),
                },
            },
        })
        assert resp["result"]["isError"] is True
        assert "not found" in resp["result"]["content"][0]["text"].lower()

    def test_unknown_tool_returns_invalid_params(self):
        resp = handle_message({
            "jsonrpc": "2.0",
            "id": 14,
            "method": "tools/call",
            "params": {"name": "nonexistent_tool", "arguments": {}},
        })
        assert resp["error"]["code"] == -32602

    def test_stdio_subprocess_roundtrip(self):
        requests = "\n".join([
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}}),
            json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}),
        ]) + "\n"

        proc = subprocess.run(
            [sys.executable, "-m", "teardown_copilot.mcp_server"],
            input=requests,
            capture_output=True,
            text=True,
            timeout=15,
        )
        assert proc.returncode == 0
        lines = [json.loads(line) for line in proc.stdout.strip().splitlines()]
        assert len(lines) == 2
        assert lines[0]["id"] == 1
        assert lines[0]["result"]["serverInfo"]["name"] == "teardown-copilot"
        assert lines[1]["id"] == 2
        assert len(lines[1]["result"]["tools"]) == 4
