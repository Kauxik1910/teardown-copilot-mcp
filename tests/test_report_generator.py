"""Tests for the report generator."""

from pathlib import Path

from teardown_copilot.diff_engine import compute_diff
from teardown_copilot.report_generator import render_html

import json

SAMPLE_DIR = Path(__file__).parent.parent / "sample_data"


def _load(name: str) -> dict:
    return json.loads((SAMPLE_DIR / name).read_text())


class TestRenderHTML:

    def test_produces_valid_html(self):
        v1 = _load("v1-evidence.json")
        v2 = _load("v2-evidence.json")
        report = compute_diff(v1, v2, "v1.0", "v2.0")

        html = render_html(report, context="Sample App teardown")

        assert "<!DOCTYPE html>" in html
        assert "v1.0" in html
        assert "v2.0" in html
        assert "Sample App teardown" in html
        assert "Competitive Teardown" in html

    def test_includes_diff_entries(self):
        v1 = _load("v1-evidence.json")
        v2 = _load("v2-evidence.json")
        report = compute_diff(v1, v2)

        html = render_html(report)

        # Should contain some of the added items
        assert "ai:run-local-inference" in html or "chat-assistant" in html

    def test_includes_brief_when_provided(self):
        v1 = _load("v1-evidence.json")
        v2 = _load("v2-evidence.json")
        report = compute_diff(v1, v2)

        brief = "## New Capabilities\\n- **AI Chat** was added [evidence: mod-008]"
        html = render_html(report, brief_markdown=brief)

        assert "PM Teardown Brief" in html

    def test_write_to_file(self, tmp_path):
        v1 = _load("v1-evidence.json")
        v2 = _load("v2-evidence.json")
        report = compute_diff(v1, v2)

        out = tmp_path / "report.html"
        render_html(report, output_path=out)

        assert out.exists()
        assert out.stat().st_size > 0
