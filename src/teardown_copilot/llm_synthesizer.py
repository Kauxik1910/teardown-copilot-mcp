"""
LLM Synthesizer — takes a DiffReport and generates a PM-friendly teardown brief.

Provider-agnostic: supports OpenAI, Anthropic, Google Gemini, or any
provider that accepts an OpenAI-compatible chat completion API.
Falls back to a template-only mode (no LLM) if no API key is set.
"""

import json
import logging
import os
from typing import Optional

from .diff_engine import DiffReport

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# System prompt — the heart of hallucination prevention
# ---------------------------------------------------------------------------

SYSTEM_PROMPT = """\
You are a senior Product Manager's competitive intelligence analyst.

You will receive a structured JSON diff comparing two versions of a software
application. Your job is to produce a clear, concise teardown brief.

## RULES (non-negotiable):
1. **Every factual claim MUST cite an evidence_id or module name** from the diff.
   Format citations as [evidence: <id_or_name>].
2. **If you cannot verify a claim from the provided data, place it under
   "Open Unknowns & Hypotheses"** — never state it as fact.
3. Group findings into these sections:
   - 🚀 New Capabilities
   - 🔄 Changed Behavior
   - 🗑️ Removed Features
   - 📦 Dependency & SDK Changes
   - 🏗️ Architectural Shifts (IPC, routes, infrastructure)
   - 🚩 Feature Flags & Experiments
   - ⚠️ Open Unknowns & Hypotheses
4. Write for a PM audience — explain *why it matters*, not just *what changed*.
5. Keep it under 800 words. Use bullet points. No filler.
6. Start with a 2-sentence executive summary.
"""


def _build_user_prompt(diff_report: DiffReport, context: str = "") -> str:
    """Build the user message containing the diff data."""
    prompt_parts = []

    if context:
        prompt_parts.append(f"**Context:** {context}\n")

    prompt_parts.append(
        f"**Comparing:** {diff_report.v1_label} → {diff_report.v2_label}\n"
    )
    prompt_parts.append(f"**Total changes:** {len(diff_report.entries)}\n")

    # Include the full diff as JSON
    prompt_parts.append("```json")
    prompt_parts.append(diff_report.to_json(indent=2))
    prompt_parts.append("```")

    prompt_parts.append(
        "\nProduce the PM Teardown Brief following all rules in your instructions."
    )

    return "\n".join(prompt_parts)


# ---------------------------------------------------------------------------
# Provider implementations
# ---------------------------------------------------------------------------

def _call_openai(system: str, user: str, model: str = "gpt-4o") -> str:
    """Call OpenAI-compatible API."""
    from openai import OpenAI  # type: ignore

    client = OpenAI()  # uses OPENAI_API_KEY env var
    resp = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        temperature=0.3,
        max_tokens=2048,
    )
    return resp.choices[0].message.content


def _call_anthropic(system: str, user: str, model: str = "claude-sonnet-4-20250514") -> str:
    """Call Anthropic API."""
    import anthropic  # type: ignore

    client = anthropic.Anthropic()  # uses ANTHROPIC_API_KEY env var
    resp = client.messages.create(
        model=model,
        max_tokens=2048,
        system=system,
        messages=[{"role": "user", "content": user}],
    )
    return resp.content[0].text


def _call_gemini(system: str, user: str, model: str = "gemini-2.0-flash") -> str:
    """Call Google Gemini API."""
    import google.generativeai as genai  # type: ignore

    genai.configure()  # uses GOOGLE_API_KEY env var
    gen_model = genai.GenerativeModel(
        model_name=model,
        system_instruction=system,
    )
    resp = gen_model.generate_content(user)
    return resp.text


# ---------------------------------------------------------------------------
# Auto-detect provider
# ---------------------------------------------------------------------------

PROVIDERS = {
    "openai": {
        "env_key": "OPENAI_API_KEY",
        "caller": _call_openai,
        "default_model": "gpt-4o",
    },
    "anthropic": {
        "env_key": "ANTHROPIC_API_KEY",
        "caller": _call_anthropic,
        "default_model": "claude-sonnet-4-20250514",
    },
    "gemini": {
        "env_key": "GOOGLE_API_KEY",
        "caller": _call_gemini,
        "default_model": "gemini-2.0-flash",
    },
}


def detect_provider() -> Optional[str]:
    """Auto-detect which LLM provider is configured via env vars."""
    for name, cfg in PROVIDERS.items():
        if os.environ.get(cfg["env_key"]):
            logger.info(f"Detected LLM provider: {name}")
            return name
    return None


def synthesize(
    diff_report: DiffReport,
    provider: Optional[str] = None,
    model: Optional[str] = None,
    context: str = "",
) -> str:
    """
    Generate a PM teardown brief from a DiffReport.

    Args:
        diff_report: The structural diff to analyze.
        provider: "openai", "anthropic", "gemini", or None for auto-detect.
        model: Override the default model for the provider.
        context: Optional context (e.g., "Notion v3.1 → v3.2, desktop Electron app").

    Returns:
        Markdown string of the teardown brief.
    """
    user_prompt = _build_user_prompt(diff_report, context)

    # Auto-detect provider if not specified
    if provider is None:
        provider = detect_provider()

    if provider is None:
        logger.warning(
            "No LLM provider configured. Set one of: "
            "OPENAI_API_KEY, ANTHROPIC_API_KEY, GOOGLE_API_KEY. "
            "Falling back to template-only output."
        )
        return _template_fallback(diff_report, context)

    if provider not in PROVIDERS:
        raise ValueError(f"Unknown provider '{provider}'. Use: {list(PROVIDERS.keys())}")

    cfg = PROVIDERS[provider]
    caller = cfg["caller"]
    use_model = model or cfg["default_model"]

    logger.info(f"Synthesizing brief with {provider}/{use_model}...")
    return caller(SYSTEM_PROMPT, user_prompt, use_model)


def _template_fallback(diff_report: DiffReport, context: str = "") -> str:
    """Generate a structured brief without an LLM — just organized diff data."""
    lines = []
    lines.append(f"# Competitive Teardown: {diff_report.v1_label} → {diff_report.v2_label}")
    if context:
        lines.append(f"\n> {context}")
    lines.append("")
    lines.append(f"**Total changes detected:** {len(diff_report.entries)}")
    lines.append("")

    # Group by category
    categories = {}
    for entry in diff_report.entries:
        categories.setdefault(entry.category, []).append(entry)

    category_labels = {
        "modules": "🚀 Module Changes",
        "routes": "🏗️ Route Changes",
        "ipc_channels": "🏗️ IPC Channel Changes",
        "dependencies": "📦 Dependency Changes",
        "feature_flags": "🚩 Feature Flags",
        "api_endpoints": "🏗️ API Endpoint Changes",
    }

    for cat, entries in categories.items():
        label = category_labels.get(cat, cat.replace("_", " ").title())
        lines.append(f"## {label}")
        lines.append("")

        for entry in entries:
            icon = {"added": "➕", "removed": "➖", "changed": "🔄"}.get(
                entry.change_type, "•"
            )
            citation = f" [evidence: {entry.evidence_id}]" if entry.evidence_id else ""
            lines.append(f"- {icon} **{entry.change_type.upper()}:** `{entry.name}`{citation}")

        lines.append("")

    lines.append("## ⚠️ Open Unknowns")
    lines.append("")
    lines.append(
        "- *LLM synthesis was skipped (no API key configured). "
        "Behavioral interpretation of these changes requires manual review or "
        "re-running with an LLM provider.*"
    )

    return "\n".join(lines)
