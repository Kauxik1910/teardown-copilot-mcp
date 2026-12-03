"""Tests for the diff engine."""

import json
from pathlib import Path

from teardown_copilot.diff_engine import compute_diff, diff_from_files, DiffReport


SAMPLE_DIR = Path(__file__).parent.parent / "sample_data"


def _load(name: str) -> dict:
    return json.loads((SAMPLE_DIR / name).read_text())


class TestComputeDiff:
    """Core diff logic tests."""

    def test_basic_diff_produces_entries(self):
        v1 = _load("v1-evidence.json")
        v2 = _load("v2-evidence.json")
        report = compute_diff(v1, v2, "v1.0", "v2.0")

        assert isinstance(report, DiffReport)
        assert len(report.entries) > 0
        assert report.v1_label == "v1.0"
        assert report.v2_label == "v2.0"

    def test_added_modules_detected(self):
        v1 = _load("v1-evidence.json")
        v2 = _load("v2-evidence.json")
        report = compute_diff(v1, v2)

        added_modules = [
            e for e in report.added if e.category == "modules"
        ]
        added_names = {e.name for e in added_modules}

        # v2 has ai-chat, ai-local-runner, team-insights that v1 doesn't
        assert "src/ai/chat-assistant.js" in added_names
        assert "src/ai/local-inference.js" in added_names
        assert "src/analytics/team-insights.js" in added_names

    def test_removed_modules_detected(self):
        v1 = _load("v1-evidence.json")
        v2 = _load("v2-evidence.json")
        report = compute_diff(v1, v2)

        removed_modules = [
            e for e in report.removed if e.category == "modules"
        ]
        removed_names = {e.name for e in removed_modules}

        # v1 had legacy-export-handler, v2 doesn't
        assert "src/legacy/export-handler.js" in removed_names

    def test_added_routes_detected(self):
        v1 = _load("v1-evidence.json")
        v2 = _load("v2-evidence.json")
        report = compute_diff(v1, v2)

        added_routes = [e for e in report.added if e.category == "routes"]
        added_paths = {e.name for e in added_routes}

        assert "/ai-chat" in added_paths
        assert "/team/analytics" in added_paths

    def test_added_ipc_channels_detected(self):
        v1 = _load("v1-evidence.json")
        v2 = _load("v2-evidence.json")
        report = compute_diff(v1, v2)

        added_ipc = [e for e in report.added if e.category == "ipc_channels"]
        added_names = {e.name for e in added_ipc}

        assert "ai:run-local-inference" in added_names
        assert "ai:stream-response" in added_names

    def test_dependency_changes_detected(self):
        v1 = _load("v1-evidence.json")
        v2 = _load("v2-evidence.json")
        report = compute_diff(v1, v2)

        dep_entries = [e for e in report.entries if e.category == "dependencies"]
        dep_names = {e.name for e in dep_entries}

        # New deps in v2
        assert "@anthropic-ai/sdk" in dep_names
        assert "onnxruntime-node" in dep_names
        # Removed dep from v1
        assert "lodash" in dep_names
        # Changed version
        assert "react" in dep_names

    def test_feature_flags_detected(self):
        v1 = _load("v1-evidence.json")
        v2 = _load("v2-evidence.json")
        report = compute_diff(v1, v2)

        flag_added = [e for e in report.added if e.category == "feature_flags"]
        flag_names = {e.name for e in flag_added}

        assert "enable_ai_chat" in flag_names
        assert "enable_local_ai_mode" in flag_names
        assert "enable_team_analytics_v2" in flag_names

    def test_api_endpoints_detected(self):
        v1 = _load("v1-evidence.json")
        v2 = _load("v2-evidence.json")
        report = compute_diff(v1, v2)

        api_added = [e for e in report.added if e.category == "api_endpoints"]
        api_names = {e.name for e in api_added}

        assert "POST /api/ai/completions" in api_names
        assert "GET /api/team/analytics" in api_names

    def test_to_json_roundtrip(self):
        v1 = _load("v1-evidence.json")
        v2 = _load("v2-evidence.json")
        report = compute_diff(v1, v2)

        json_str = report.to_json()
        parsed = json.loads(json_str)

        assert parsed["summary"]["total_changes"] == len(report.entries)
        assert parsed["summary"]["added"] == len(report.added)

    def test_stats_populated(self):
        v1 = _load("v1-evidence.json")
        v2 = _load("v2-evidence.json")
        report = compute_diff(v1, v2)

        assert "modules" in report.stats
        assert "routes" in report.stats
        assert report.stats["modules"]["v1_count"] == 7
        assert report.stats["modules"]["v2_count"] == 9


class TestDiffFromFiles:
    """Test file-based diff loading."""

    def test_diff_from_files(self):
        report = diff_from_files(
            SAMPLE_DIR / "v1-evidence.json",
            SAMPLE_DIR / "v2-evidence.json",
            "sample-v1",
            "sample-v2",
        )
        assert report.v1_label == "sample-v1"
        assert len(report.entries) > 0
