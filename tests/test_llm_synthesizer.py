"""Tests for the LLM synthesizer (template fallback only — no API keys needed)."""

import json
from pathlib import Path

from teardown_copilot.diff_engine import compute_diff
from teardown_copilot.llm_synthesizer import synthesize, _template_fallback, SYSTEM_PROMPT

SAMPLE_DIR = Path(__file__).parent.parent / "sample_data"


def _load(name: str) -> dict:
    return json.loads((SAMPLE_DIR / name).read_text())


class TestTemplateFallback:

    def test_fallback_produces_markdown(self):
        v1 = _load("v1-evidence.json")
        v2 = _load("v2-evidence.json")
        report = compute_diff(v1, v2, "v1.0", "v2.0")

        md = _template_fallback(report, context="Sample App")

        assert "v1.0 → v2.0" in md
        assert "Sample App" in md
        assert "ADDED" in md
        assert "REMOVED" in md

    def test_synthesize_falls_back_without_api_key(self, monkeypatch):
        """With no API keys set, synthesize should use the template fallback."""
        # Ensure no API keys
        monkeypatch.delenv("OPENAI_API_KEY", raising=False)
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
        monkeypatch.delenv("GOOGLE_API_KEY", raising=False)

        v1 = _load("v1-evidence.json")
        v2 = _load("v2-evidence.json")
        report = compute_diff(v1, v2)

        result = synthesize(report, context="fallback test")

        assert "Total changes detected" in result or "Open Unknowns" in result

    def test_system_prompt_has_citation_rules(self):
        assert "evidence_id" in SYSTEM_PROMPT
        assert "Open Unknowns" in SYSTEM_PROMPT
