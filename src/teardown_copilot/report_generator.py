"""
Report Generator — renders the teardown brief as a styled HTML report.

Uses Jinja2 templates with an embedded modern CSS theme.
"""

import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from jinja2 import Environment, FileSystemLoader, BaseLoader

from .diff_engine import DiffReport

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Embedded HTML template (self-contained, no external CSS/JS)
# ---------------------------------------------------------------------------

EMBEDDED_TEMPLATE = """\
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Teardown: {{ v1_label }} → {{ v2_label }}</title>
<style>
  :root {
    --bg: #0f1117;
    --surface: #1a1d27;
    --border: #2a2d3a;
    --text: #e1e4ed;
    --text-muted: #8b8fa3;
    --accent: #6c5ce7;
    --green: #00b894;
    --red: #e17055;
    --yellow: #fdcb6e;
    --blue: #74b9ff;
  }
  * { margin: 0; padding: 0; box-sizing: border-box; }
  body {
    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
    background: var(--bg);
    color: var(--text);
    line-height: 1.6;
    padding: 2rem;
    max-width: 900px;
    margin: 0 auto;
  }
  .header {
    border-bottom: 2px solid var(--accent);
    padding-bottom: 1.5rem;
    margin-bottom: 2rem;
  }
  .header h1 {
    font-size: 1.8rem;
    font-weight: 700;
    margin-bottom: 0.5rem;
  }
  .header .meta {
    color: var(--text-muted);
    font-size: 0.9rem;
  }
  .stats-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
    gap: 1rem;
    margin-bottom: 2rem;
  }
  .stat-card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 1rem;
    text-align: center;
  }
  .stat-card .number {
    font-size: 2rem;
    font-weight: 700;
  }
  .stat-card .label {
    color: var(--text-muted);
    font-size: 0.8rem;
    text-transform: uppercase;
    letter-spacing: 0.05em;
  }
  .stat-card.added .number { color: var(--green); }
  .stat-card.removed .number { color: var(--red); }
  .stat-card.changed .number { color: var(--yellow); }
  .stat-card.total .number { color: var(--blue); }

  .brief-section {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 1.5rem;
    margin-bottom: 1.5rem;
  }
  .brief-section h2 {
    font-size: 1.1rem;
    margin-bottom: 1rem;
    color: var(--accent);
  }
  .brief-content {
    white-space: pre-wrap;
    font-size: 0.95rem;
    line-height: 1.8;
  }
  .brief-content h1, .brief-content h2, .brief-content h3 {
    color: var(--accent);
    margin-top: 1.2rem;
    margin-bottom: 0.5rem;
  }
  .brief-content ul { padding-left: 1.5rem; }
  .brief-content li { margin-bottom: 0.4rem; }
  .brief-content code {
    background: var(--bg);
    padding: 0.15em 0.4em;
    border-radius: 3px;
    font-size: 0.9em;
  }

  .diff-table {
    width: 100%;
    border-collapse: collapse;
    font-size: 0.85rem;
  }
  .diff-table th {
    background: var(--bg);
    padding: 0.6rem 0.8rem;
    text-align: left;
    font-weight: 600;
    color: var(--text-muted);
    border-bottom: 1px solid var(--border);
  }
  .diff-table td {
    padding: 0.5rem 0.8rem;
    border-bottom: 1px solid var(--border);
    vertical-align: top;
  }
  .diff-table tr:hover { background: rgba(108, 92, 231, 0.05); }
  .badge {
    display: inline-block;
    padding: 0.15em 0.5em;
    border-radius: 4px;
    font-size: 0.75rem;
    font-weight: 600;
    text-transform: uppercase;
  }
  .badge.added { background: rgba(0,184,148,0.15); color: var(--green); }
  .badge.removed { background: rgba(225,112,85,0.15); color: var(--red); }
  .badge.changed { background: rgba(253,203,110,0.15); color: var(--yellow); }

  .category-section { margin-bottom: 1.5rem; }
  .category-section h3 {
    font-size: 0.95rem;
    margin-bottom: 0.8rem;
    padding-bottom: 0.4rem;
    border-bottom: 1px solid var(--border);
  }

  .footer {
    margin-top: 3rem;
    padding-top: 1rem;
    border-top: 1px solid var(--border);
    color: var(--text-muted);
    font-size: 0.8rem;
    text-align: center;
  }
</style>
</head>
<body>

<div class="header">
  <h1>🔍 Competitive Teardown</h1>
  <div class="meta">
    <strong>{{ v1_label }}</strong> → <strong>{{ v2_label }}</strong>
    {% if context %} · {{ context }}{% endif %}
    · Generated {{ generated_at }}
  </div>
</div>

<div class="stats-grid">
  <div class="stat-card total">
    <div class="number">{{ total_changes }}</div>
    <div class="label">Total Changes</div>
  </div>
  <div class="stat-card added">
    <div class="number">{{ total_added }}</div>
    <div class="label">Added</div>
  </div>
  <div class="stat-card removed">
    <div class="number">{{ total_removed }}</div>
    <div class="label">Removed</div>
  </div>
  <div class="stat-card changed">
    <div class="number">{{ total_changed }}</div>
    <div class="label">Changed</div>
  </div>
</div>

{% if brief_markdown %}
<div class="brief-section">
  <h2>📋 PM Teardown Brief</h2>
  <div class="brief-content">{{ brief_html }}</div>
</div>
{% endif %}

{% for cat_name, cat_entries in categories.items() %}
<div class="category-section">
  <h3>{{ category_icons.get(cat_name, '📁') }} {{ cat_name | replace('_', ' ') | title }}</h3>
  <table class="diff-table">
    <thead>
      <tr>
        <th style="width:90px">Status</th>
        <th>Name</th>
        <th>Evidence ID</th>
      </tr>
    </thead>
    <tbody>
      {% for entry in cat_entries %}
      <tr>
        <td><span class="badge {{ entry.change_type }}">{{ entry.change_type }}</span></td>
        <td><code>{{ entry.name }}</code></td>
        <td>{{ entry.evidence_id or '—' }}</td>
      </tr>
      {% endfor %}
    </tbody>
  </table>
</div>
{% endfor %}

<div class="footer">
  Generated by Competitive Release Teardown Copilot · Powered by REA
</div>

</body>
</html>
"""


def _simple_md_to_html(md: str) -> str:
    """Very basic Markdown-to-HTML for the brief section. Not a full parser."""
    import re

    html = md
    # Headers
    html = re.sub(r'^### (.+)$', r'<h3>\1</h3>', html, flags=re.MULTILINE)
    html = re.sub(r'^## (.+)$', r'<h2>\1</h2>', html, flags=re.MULTILINE)
    html = re.sub(r'^# (.+)$', r'<h1>\1</h1>', html, flags=re.MULTILINE)
    # Bold
    html = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', html)
    # Inline code
    html = re.sub(r'`([^`]+)`', r'<code>\1</code>', html)
    # Bullet points
    html = re.sub(r'^- (.+)$', r'<li>\1</li>', html, flags=re.MULTILINE)
    # Wrap consecutive <li> in <ul>
    html = re.sub(r'((?:<li>.*</li>\n?)+)', r'<ul>\1</ul>', html)
    # Line breaks
    html = html.replace('\n\n', '<br><br>')

    return html


CATEGORY_ICONS = {
    "modules": "📦",
    "routes": "🗺️",
    "ipc_channels": "⚡",
    "dependencies": "📚",
    "feature_flags": "🚩",
    "api_endpoints": "🌐",
}


def render_html(
    diff_report: DiffReport,
    brief_markdown: str = "",
    context: str = "",
    output_path: Optional[Path] = None,
) -> str:
    """
    Render a styled HTML report from a DiffReport and optional LLM brief.

    Args:
        diff_report: The structural diff.
        brief_markdown: Markdown text from the LLM synthesizer.
        context: Optional context string (e.g., app name and versions).
        output_path: If set, write the HTML to this file.

    Returns:
        The rendered HTML string.
    """
    # Group entries by category
    categories = {}
    for entry in diff_report.entries:
        categories.setdefault(entry.category, []).append(entry)

    # Render template
    env = Environment(loader=BaseLoader())
    template = env.from_string(EMBEDDED_TEMPLATE)

    html = template.render(
        v1_label=diff_report.v1_label,
        v2_label=diff_report.v2_label,
        context=context,
        generated_at=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        total_changes=len(diff_report.entries),
        total_added=len(diff_report.added),
        total_removed=len(diff_report.removed),
        total_changed=len(diff_report.changed),
        brief_markdown=brief_markdown,
        brief_html=_simple_md_to_html(brief_markdown) if brief_markdown else "",
        categories=categories,
        category_icons=CATEGORY_ICONS,
    )

    if output_path:
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(html)
        logger.info(f"HTML report written to {output_path}")

    return html
