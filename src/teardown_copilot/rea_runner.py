"""
REA Runner — invokes the REA CLI to analyze JavaScript/Electron app bundles.

Produces structured Evidence JSON files for each app version.
"""

import json
import logging
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)


@dataclass
class REAResult:
    """Result of a single REA analysis run."""

    app_path: Path
    evidence_path: Path
    summary_path: Optional[Path] = None
    raw_evidence: dict = field(default_factory=dict)
    summary: dict = field(default_factory=dict)
    success: bool = False
    error: Optional[str] = None


def find_rea_cli() -> str:
    """Locate the REA CLI binary. Prefers a global `rea` install, falls back to npx."""
    rea_path = shutil.which("rea")
    if rea_path:
        return rea_path
    # Fallback: use npx to run rea-agents
    npx_path = shutil.which("npx")
    if npx_path:
        return f"{npx_path} -y rea-agents@6.10.1"
    raise FileNotFoundError(
        "Neither `rea` nor `npx` found on PATH. "
        "Install REA: npm install -g rea-agents@6.10.1"
    )


def analyze_app(app_path: Path, output_dir: Path, label: str = "") -> REAResult:
    """
    Run `rea analyze-javascript-application` on a single app directory/bundle.

    Args:
        app_path: Absolute path to the app directory, .asar, or extracted bundle.
        output_dir: Directory to write evidence and summary files.
        label: Optional label (e.g., "v1", "v2") for naming output files.

    Returns:
        REAResult with paths to evidence and summary files.
    """
    app_path = Path(app_path).resolve()
    output_dir = Path(output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    suffix = f"-{label}" if label else ""
    evidence_path = output_dir / f"evidence{suffix}.json"
    summary_path = output_dir / f"summary{suffix}.json"

    result = REAResult(app_path=app_path, evidence_path=evidence_path)

    if not app_path.exists():
        result.error = f"App path does not exist: {app_path}"
        logger.error(result.error)
        return result

    # --- Step 1: Run full analysis ---
    try:
        rea_cli = find_rea_cli()
        cmd = f"{rea_cli} analyze-javascript-application {app_path} --json"
        logger.info(f"Running REA analysis: {cmd}")

        proc = subprocess.run(
            cmd,
            shell=True,
            capture_output=True,
            text=True,
            timeout=600,  # 10-minute timeout for large apps
        )

        if proc.returncode != 0:
            result.error = f"REA exited with code {proc.returncode}: {proc.stderr[:500]}"
            logger.error(result.error)
            return result

        result.raw_evidence = json.loads(proc.stdout)
        evidence_path.write_text(json.dumps(result.raw_evidence, indent=2))
        result.success = True
        logger.info(f"Evidence written to {evidence_path}")

    except subprocess.TimeoutExpired:
        result.error = "REA analysis timed out after 600s"
        logger.error(result.error)
        return result
    except json.JSONDecodeError as e:
        result.error = f"Failed to parse REA output as JSON: {e}"
        logger.error(result.error)
        return result
    except FileNotFoundError as e:
        result.error = str(e)
        logger.error(result.error)
        return result

    # --- Step 2: Generate compact summary via inspect-analysis-view ---
    try:
        summary_input = json.dumps({
            "source": {"kind": "evidence-file", "path": str(evidence_path)},
            "view": {"kind": "summary"},
        })
        summary_cmd = f"echo '{summary_input}' | {rea_cli} inspect-analysis-view -"
        logger.info(f"Generating summary view...")

        proc = subprocess.run(
            summary_cmd,
            shell=True,
            capture_output=True,
            text=True,
            timeout=120,
        )

        if proc.returncode == 0:
            result.summary = json.loads(proc.stdout)
            summary_path.write_text(json.dumps(result.summary, indent=2))
            result.summary_path = summary_path
            logger.info(f"Summary written to {summary_path}")
        else:
            logger.warning(f"Summary generation failed (non-fatal): {proc.stderr[:200]}")

    except Exception as e:
        logger.warning(f"Summary generation failed (non-fatal): {e}")

    return result


def analyze_pair(
    v1_path: Path,
    v2_path: Path,
    output_dir: Path,
) -> tuple[REAResult, REAResult]:
    """Analyze two app versions and return both REA results."""
    logger.info(f"Analyzing v1: {v1_path}")
    r1 = analyze_app(v1_path, output_dir, label="v1")

    logger.info(f"Analyzing v2: {v2_path}")
    r2 = analyze_app(v2_path, output_dir, label="v2")

    return r1, r2
