"""
Diff Engine — computes structural diffs between two REA Evidence files.

Compares modules, routes, IPC channels, dependencies, feature flags,
and API endpoints between v1 and v2.
"""

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class DiffEntry:
    """A single added, removed, or changed item."""

    category: str  # e.g., "modules", "routes", "ipc_channels"
    change_type: str  # "added", "removed", "changed"
    name: str
    evidence_id: str = ""
    details: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "category": self.category,
            "change_type": self.change_type,
            "name": self.name,
            "evidence_id": self.evidence_id,
            "details": self.details,
        }


@dataclass
class DiffReport:
    """Full structural diff between two versions."""

    v1_label: str = "v1"
    v2_label: str = "v2"
    entries: list[DiffEntry] = field(default_factory=list)
    stats: dict = field(default_factory=dict)

    @property
    def added(self) -> list[DiffEntry]:
        return [e for e in self.entries if e.change_type == "added"]

    @property
    def removed(self) -> list[DiffEntry]:
        return [e for e in self.entries if e.change_type == "removed"]

    @property
    def changed(self) -> list[DiffEntry]:
        return [e for e in self.entries if e.change_type == "changed"]

    def to_dict(self) -> dict:
        return {
            "v1_label": self.v1_label,
            "v2_label": self.v2_label,
            "stats": self.stats,
            "entries": [e.to_dict() for e in self.entries],
            "summary": {
                "total_changes": len(self.entries),
                "added": len(self.added),
                "removed": len(self.removed),
                "changed": len(self.changed),
            },
        }

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent)


# ---------------------------------------------------------------------------
# Extraction helpers — pull specific collections from an Evidence structure
# ---------------------------------------------------------------------------

def _extract_modules(evidence: dict) -> dict[str, dict]:
    """Extract module map {name/path -> module_info} from evidence."""
    modules = {}
    # REA evidence can have modules at various paths; try common ones
    for key in ("modules", "js_modules", "bundles"):
        items = evidence.get(key, [])
        if isinstance(items, list):
            for m in items:
                name = m.get("path") or m.get("name") or m.get("id", "unknown")
                modules[name] = m
        elif isinstance(items, dict):
            modules.update(items)
    return modules


def _extract_routes(evidence: dict) -> dict[str, dict]:
    """Extract route map {path -> route_info}."""
    routes = {}
    for key in ("routes", "pages", "navigation"):
        items = evidence.get(key, [])
        if isinstance(items, list):
            for r in items:
                path = r.get("path") or r.get("route") or r.get("url", "unknown")
                routes[path] = r
        elif isinstance(items, dict):
            routes.update(items)
    return routes


def _extract_ipc_channels(evidence: dict) -> dict[str, dict]:
    """Extract IPC channel map (Electron-specific)."""
    channels = {}
    for key in ("ipc_channels", "ipc", "electron_ipc", "preload_bridges"):
        items = evidence.get(key, [])
        if isinstance(items, list):
            for ch in items:
                name = ch.get("channel") or ch.get("name") or ch.get("id", "unknown")
                channels[name] = ch
        elif isinstance(items, dict):
            channels.update(items)
    return channels


def _extract_dependencies(evidence: dict) -> dict[str, str]:
    """Extract dependency map {package_name -> version}."""
    deps = {}
    for key in ("dependencies", "packages", "npm_dependencies"):
        items = evidence.get(key, {})
        if isinstance(items, dict):
            for name, val in items.items():
                version = val if isinstance(val, str) else val.get("version", "unknown")
                deps[name] = version
        elif isinstance(items, list):
            for d in items:
                name = d.get("name", "unknown")
                version = d.get("version", "unknown")
                deps[name] = version
    return deps


def _extract_feature_flags(evidence: dict) -> dict[str, Any]:
    """Extract feature flags."""
    flags = {}
    for key in ("feature_flags", "flags", "experiments", "toggles"):
        items = evidence.get(key, [])
        if isinstance(items, list):
            for f in items:
                name = f.get("name") or f.get("flag") or f.get("key", "unknown")
                flags[name] = f
        elif isinstance(items, dict):
            flags.update(items)
    return flags


def _extract_api_endpoints(evidence: dict) -> dict[str, dict]:
    """Extract API endpoint map."""
    endpoints = {}
    for key in ("api_endpoints", "endpoints", "api_calls", "network_calls"):
        items = evidence.get(key, [])
        if isinstance(items, list):
            for ep in items:
                url = ep.get("url") or ep.get("endpoint") or ep.get("path", "unknown")
                endpoints[url] = ep
        elif isinstance(items, dict):
            endpoints.update(items)
    return endpoints


# ---------------------------------------------------------------------------
# Core diff logic
# ---------------------------------------------------------------------------

def _diff_sets(
    v1_items: dict,
    v2_items: dict,
    category: str,
) -> list[DiffEntry]:
    """Diff two name->info dictionaries and produce DiffEntry list."""
    entries = []
    v1_keys = set(v1_items.keys())
    v2_keys = set(v2_items.keys())

    for name in sorted(v2_keys - v1_keys):
        item = v2_items[name]
        eid = ""
        if isinstance(item, dict):
            eid = item.get("id") or item.get("evidence_id", "")
        entries.append(DiffEntry(
            category=category,
            change_type="added",
            name=name,
            evidence_id=eid,
            details=item if isinstance(item, dict) else {"value": item},
        ))

    for name in sorted(v1_keys - v2_keys):
        item = v1_items[name]
        eid = ""
        if isinstance(item, dict):
            eid = item.get("id") or item.get("evidence_id", "")
        entries.append(DiffEntry(
            category=category,
            change_type="removed",
            name=name,
            evidence_id=eid,
            details=item if isinstance(item, dict) else {"value": item},
        ))

    # Detect changes in items present in both
    for name in sorted(v1_keys & v2_keys):
        old, new = v1_items[name], v2_items[name]
        if old != new:
            eid = ""
            if isinstance(new, dict):
                eid = new.get("id") or new.get("evidence_id", "")
            entries.append(DiffEntry(
                category=category,
                change_type="changed",
                name=name,
                evidence_id=eid,
                details={
                    "before": old if isinstance(old, dict) else {"value": old},
                    "after": new if isinstance(new, dict) else {"value": new},
                },
            ))

    return entries


def compute_diff(
    v1_evidence: dict,
    v2_evidence: dict,
    v1_label: str = "v1",
    v2_label: str = "v2",
) -> DiffReport:
    """
    Compute a full structural diff between two Evidence dictionaries.

    Compares modules, routes, IPC channels, dependencies, feature flags,
    and API endpoints.
    """
    report = DiffReport(v1_label=v1_label, v2_label=v2_label)

    extractors = {
        "modules": _extract_modules,
        "routes": _extract_routes,
        "ipc_channels": _extract_ipc_channels,
        "dependencies": _extract_dependencies,
        "feature_flags": _extract_feature_flags,
        "api_endpoints": _extract_api_endpoints,
    }

    for category, extractor in extractors.items():
        v1_items = extractor(v1_evidence)
        v2_items = extractor(v2_evidence)
        entries = _diff_sets(v1_items, v2_items, category)
        report.entries.extend(entries)

        report.stats[category] = {
            "v1_count": len(v1_items),
            "v2_count": len(v2_items),
            "added": sum(1 for e in entries if e.change_type == "added"),
            "removed": sum(1 for e in entries if e.change_type == "removed"),
            "changed": sum(1 for e in entries if e.change_type == "changed"),
        }

    logger.info(
        f"Diff complete: {len(report.added)} added, "
        f"{len(report.removed)} removed, {len(report.changed)} changed"
    )
    return report


def diff_from_files(
    v1_path: Path,
    v2_path: Path,
    v1_label: str = "v1",
    v2_label: str = "v2",
) -> DiffReport:
    """Load two evidence JSON files and compute their diff."""
    v1_evidence = json.loads(Path(v1_path).read_text())
    v2_evidence = json.loads(Path(v2_path).read_text())
    return compute_diff(v1_evidence, v2_evidence, v1_label, v2_label)
