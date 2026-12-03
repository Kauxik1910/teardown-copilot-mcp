"""
CLI entrypoint — the main `teardown` command.

Usage:
    teardown run ./app-v1 ./app-v2 --context "Notion v3.1 → v3.2"
    teardown diff ./v1-evidence.json ./v2-evidence.json
    teardown report ./diff.json --brief ./brief.md
"""

import json
import logging
import sys
from pathlib import Path

try:
    import click
except ImportError:
    # Graceful fallback if click isn't installed yet
    print("Error: `click` is required. Run: pip install click")
    sys.exit(1)

from rich.console import Console
from rich.logging import RichHandler

from . import __version__
from .diff_engine import DiffReport, compute_diff, diff_from_files
from .llm_synthesizer import synthesize, detect_provider
from .rea_runner import analyze_pair
from .report_generator import render_html

console = Console()


def _setup_logging(verbose: bool) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(message)s",
        handlers=[RichHandler(console=console, rich_tracebacks=True)],
    )


@click.group()
@click.version_option(__version__)
@click.option("--verbose", "-v", is_flag=True, help="Enable debug logging.")
def main(verbose: bool) -> None:
    """🔍 Competitive Release Teardown Copilot — evidence-grounded PM briefs."""
    _setup_logging(verbose)


# ---------------------------------------------------------------------------
# `teardown run` — full pipeline: REA → diff → synthesize → report
# ---------------------------------------------------------------------------

@main.command()
@click.argument("v1_path", type=click.Path(exists=True))
@click.argument("v2_path", type=click.Path(exists=True))
@click.option("--output", "-o", default="./teardown-output", help="Output directory.")
@click.option("--context", "-c", default="", help='Context string, e.g. "Slack v4.38 → v4.39".')
@click.option("--v1-label", default="v1", help="Label for the old version.")
@click.option("--v2-label", default="v2", help="Label for the new version.")
@click.option("--provider", type=click.Choice(["openai", "anthropic", "gemini"]), default=None)
@click.option("--model", default=None, help="Override LLM model name.")
@click.option("--no-llm", is_flag=True, help="Skip LLM synthesis, template-only output.")
def run(
    v1_path: str,
    v2_path: str,
    output: str,
    context: str,
    v1_label: str,
    v2_label: str,
    provider: str,
    model: str,
    no_llm: bool,
) -> None:
    """Run the full pipeline: analyze → diff → synthesize → HTML report."""
    output_dir = Path(output)
    output_dir.mkdir(parents=True, exist_ok=True)

    # Step 1: REA analysis
    console.rule("[bold blue]Step 1/4: REA Analysis")
    r1, r2 = analyze_pair(Path(v1_path), Path(v2_path), output_dir)

    if not r1.success:
        console.print(f"[red]❌ v1 analysis failed:[/red] {r1.error}")
        sys.exit(1)
    if not r2.success:
        console.print(f"[red]❌ v2 analysis failed:[/red] {r2.error}")
        sys.exit(1)

    console.print("[green]✅ Both versions analyzed successfully.[/green]")

    # Step 2: Diff
    console.rule("[bold blue]Step 2/4: Structural Diff")
    diff_report = compute_diff(r1.raw_evidence, r2.raw_evidence, v1_label, v2_label)
    diff_path = output_dir / "diff.json"
    diff_path.write_text(diff_report.to_json())
    console.print(
        f"[green]✅ Diff complete:[/green] "
        f"{len(diff_report.added)} added, "
        f"{len(diff_report.removed)} removed, "
        f"{len(diff_report.changed)} changed"
    )

    # Step 3: LLM Synthesis
    console.rule("[bold blue]Step 3/4: LLM Synthesis")
    if no_llm:
        console.print("[yellow]⏭️  LLM synthesis skipped (--no-llm).[/yellow]")
        brief = ""
    else:
        brief = synthesize(diff_report, provider=provider, model=model, context=context)
        brief_path = output_dir / "brief.md"
        brief_path.write_text(brief)
        console.print(f"[green]✅ Brief written to {brief_path}[/green]")

    # Step 4: HTML Report
    console.rule("[bold blue]Step 4/4: HTML Report")
    report_path = output_dir / "teardown-report.html"
    render_html(diff_report, brief_markdown=brief, context=context, output_path=report_path)
    console.print(f"[green]✅ Report: {report_path}[/green]")
    console.print()
    console.print(f"[bold]🎉 Done! Open {report_path} in your browser.[/bold]")


# ---------------------------------------------------------------------------
# `teardown diff` — diff two existing evidence files (skip REA step)
# ---------------------------------------------------------------------------

@main.command()
@click.argument("v1_evidence", type=click.Path(exists=True))
@click.argument("v2_evidence", type=click.Path(exists=True))
@click.option("--output", "-o", default="./teardown-output/diff.json", help="Output path.")
@click.option("--v1-label", default="v1")
@click.option("--v2-label", default="v2")
def diff(v1_evidence: str, v2_evidence: str, output: str, v1_label: str, v2_label: str) -> None:
    """Diff two existing REA evidence JSON files."""
    report = diff_from_files(Path(v1_evidence), Path(v2_evidence), v1_label, v2_label)

    out = Path(output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(report.to_json())

    console.print(
        f"[green]✅ Diff:[/green] {len(report.added)} added, "
        f"{len(report.removed)} removed, {len(report.changed)} changed"
    )
    console.print(f"[green]Written to {out}[/green]")


# ---------------------------------------------------------------------------
# `teardown report` — generate HTML from an existing diff + optional brief
# ---------------------------------------------------------------------------

@main.command()
@click.argument("diff_json", type=click.Path(exists=True))
@click.option("--brief", type=click.Path(exists=True), default=None, help="Path to brief.md.")
@click.option("--output", "-o", default="./teardown-output/teardown-report.html")
@click.option("--context", "-c", default="")
def report(diff_json: str, brief: str, output: str, context: str) -> None:
    """Generate an HTML report from an existing diff JSON and optional brief."""
    diff_data = json.loads(Path(diff_json).read_text())

    # Reconstruct DiffReport from JSON
    from .diff_engine import DiffEntry

    dr = DiffReport(
        v1_label=diff_data.get("v1_label", "v1"),
        v2_label=diff_data.get("v2_label", "v2"),
        stats=diff_data.get("stats", {}),
        entries=[
            DiffEntry(**e) for e in diff_data.get("entries", [])
        ],
    )

    brief_md = Path(brief).read_text() if brief else ""

    out = Path(output)
    render_html(dr, brief_markdown=brief_md, context=context, output_path=out)
    console.print(f"[green]✅ Report written to {out}[/green]")


if __name__ == "__main__":
    main()
