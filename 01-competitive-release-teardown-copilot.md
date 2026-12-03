# Project 1: Competitive Release Teardown Copilot

> **Target PM Roles:** General PM, Growth PM, B2B SaaS PM, Product Strategy PM  
> **Core Value Prop:** Turn manual, subjective competitor release teardowns into automated, evidence-grounded Product Briefs powered by REA.

---

## 1. Problem Statement

Product Managers regularly analyze competitor product updates (desktop Electron apps, web apps, and client SDKs) to spot new capabilities, pricing/gating signals, and integration shifts. Today, that process has three flaws:

1. **Slow & Manual:** PMs spend 4–8 hours clicking through UI updates and guessing what changed from vague marketing release notes.
2. **Shallow Visibility:** Marketing changelogs omit architectural shifts (new routes, API endpoints, IPC bridges, feature flags, or third-party SDKs).
3. **LLM Hallucination Risk:** Asking a standard AI chatbot to analyze a release often mixes verified facts with guesses.

---

## 2. Target User & Jobs-to-be-Done

- **Primary Persona:** Product Manager / Competitive Intelligence Lead preparing monthly competitor briefs or quarterly roadmap reviews.
- **Job-to-be-Done:** *"When a competitor (or an open-source benchmark app) ships a new release, show me exactly what changed under the hood, tie every claim to verifiable proof, and clearly flag what remains unknown."*

---

## 3. Solution Overview (MVP)

A lightweight **CLI + Web/Markdown Brief Generator** built on top of REA's JavaScript/Electron analysis and Evidence ledger:

1. **Ingest Two Builds (`v1` and `v2`):** Accepts two extracted web bundles, `.asar` archives, or local app directories (authorized/open-source or owned test builds).
2. **Run Static Extraction via REA:** Runs REA's JavaScript application analysis and stores immutable Evidence files (`v1.evidence.json`, `v2.evidence.json`).
3. **Compute Structural Diff:** Compares module graphs, Electron IPC boundaries/preloads, route inventories, and declared dependencies.
4. **Generate PM Teardown Brief:** Summarizes new capabilities, changed user/API surfaces, and explicit **Unknowns**—every bullet links to a REA Evidence ID or file/module node.

---

## 4. How It Uses REA (Verified Commands)

```bash
# 1. Analyze release v1 and v2 (outputs full Evidence JSON)
rea analyze-javascript-application /abs/path/to/app-v1 --json > v1-evidence.json
rea analyze-javascript-application /abs/path/to/app-v2 --json > v2-evidence.json

# 2. Project compact summaries (keeps agent context small even on 300+ MB Evidence files)
jq -nc '{source: {kind: "evidence-file", path: "v1-evidence.json"}, view: {kind: "summary"}}' | rea inspect-analysis-view - > v1-summary.json
jq -nc '{source: {kind: "evidence-file", path: "v2-evidence.json"}, view: {kind: "summary"}}' | rea inspect-analysis-view - > v2-summary.json

# 3. Page through modules or inspect specific bundles as needed
jq -nc '{source: {kind: "evidence-file", path: "v2-evidence.json"}, view: {kind: "page", collection: "modules", offset: 0, limit: 32}}' | rea inspect-analysis-view -
```

> **Optional Extension:** For web apps (SPAs), pair static JS bundle analysis with REA's `capture_browser_scenario` / `inspect-web-network-capture` (from a user-owned session or HAR) to correlate UI clicks with API calls.

---

## 5. MVP Architecture & Weekend Build Plan

### Architecture
```text
[App v1 & v2 Bundles]
        │
        ▼
[REA CLI (`analyze-javascript-application --json`)]
        │
        ▼
[Evidence Files + `inspect-analysis-view` Summaries]
        │
        ▼
[Python / TypeScript Diff & Prompt Layer]
        │
        ▼
[Markdown / Notion / Next.js "PM Release Brief" with Evidence IDs + Unknowns]
```

### 2-Day Build Checklist
- **Day 1:**
  - Pick 2 sequential versions of an open-source Electron or web app (e.g., an open-source note-taking or dev tool) as your benchmark dataset.
  - Write a Node/Python runner invoking `rea analyze-javascript-application` and `rea inspect-analysis-view`.
  - Build a clean JSON diff script (added/removed modules, new IPC channels, new routes).
- **Day 2:**
  - Add an LLM synthesis step with a strict system rule: *every claim must cite a `module_id` or `evidence_id`; unverified behavior goes under "Open Unknowns".*
  - Render a clean 1-page HTML/Markdown or Next.js report with side-by-side diffs and an "Unknowns & Coverage" box.

---

## 6. Success Metrics & PM Evaluation Plan

Measure your MVP on 3–5 real release pairs:
- **Time-to-Brief:** Manual teardown time vs. automated brief generation time (e.g., ~4 hours → < 10 minutes).
- **Citation Grounding Rate:** `%` of claims in the generated brief backed by a valid REA Evidence/module ID (target: 100%).
- **False Claim Rate:** `%` of claims later disproven vs. correctly bucketed as `Unknown`.
- **Token/Cost Efficiency:** Context size using `inspect-analysis-view` summaries vs. dumping raw JS files.

---

## 7. Scope, Ethics & Trade-offs

- **Scope Choice:** Focused on JavaScript/Electron and web bundles first (no Ghidra/IDA setup required, runs cleanly on any laptop).
- **Ethical/Legal Guardrail:** Built for inspecting open-source releases, your own shipped builds (catching unintended regressions), or authorized competitive benchmarks—never for copying proprietary source code.

---

## 8. Resume & Interview Positioning

### Sample Resume Bullets
- *Built a **Competitive Release Teardown Copilot** on top of REA (CLI/MCP), automating static diffs across Electron/JS app versions into evidence-backed PM feature briefs with 100% claim-to-evidence traceability.*
- *Reduced competitive release analysis time from ~4 hours to <10 minutes while eliminating unsupported LLM guesses via summary-first Evidence paging (`inspect-analysis-view`) and explicit unknown tracking.*

### Likely PM Interview Questions to Prepare For
1. *"How did you prevent the AI from hallucinating features that weren't actually added?"* → Explain REA's Observation vs. Inference vs. Unknown separation.
2. *"Why didn't you just feed the raw source files to an LLM?"* → Explain context-window limits on 100+ MB bundles and why summary-first Evidence views cut token cost and noise.
