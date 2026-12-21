# Agent Skills

Shared skills following the [Agent Skills open standard](https://github.com/anthropics/agent-skills). Compatible with Claude Code, OpenAI Codex, and Gemini CLI.

## Cross-Tool Discovery

Select individual skills in Claude Code's discovery directories. The
[sync script](scripts/sync_skill_links.py) mirrors the selection using symlinks.

| Tool | User directory | Project directory |
|------|----------------|-------------------|
| Claude Code | `~/.claude/skills/` | `.claude/skills/` |
| OpenAI Codex | `~/.agents/skills/` | `.agents/skills/` |
| Gemini CLI | `~/.gemini/skills/` | No project mirror |
| Kimi | `~/.kimi/skills/` | Uses `.claude/skills/` directly |

## Skills

<!-- GENERATED — mirrors active, non-private skills in skill_manifest.jsonl (the source of truth).
     Do NOT hand-maintain these rows: this table had drifted to list 13 deleted skills
     (agent-pliability, model-review, researcher, project-upgrade, …) because it was edited by
     hand after the 2026-04-08 consolidation. Refresh from the manifest, not by editing rows. -->

| Skill | What it does |
|-------|--------------|
| `align` | Use only for /align or an explicit request like "let's align first". Compare concrete outcomes to settle a tradeoff together before acting. |
| `analyze` | Reusable reasoning lenses: null/base-rate, causal attribution, DAG adjustment, ACH hypotheses, weakest-link audit, and decision-impact stop. Use for why/root-cause/regression/confounder/anomaly questions when a project workflow needs sharper reasoning. Local only. |
| `bio-verify` | Verify hardcoded bio constants (coords, genes, ratios) vs Ensembl/ClinVar/ISBT/gnomAD/PanelApp. |
| `brainstorm` | Divergent ideation via systematic perturbation — denial cascades, domain forcing, constraint inversion. Multi-model dispatch optional (volume, not diversity). For convergent critique, use /critique. |
| `census-data` | Census Data API + IPUMS extract patterns (ACS, CPS, SIPP, QWI, decennial, USA microdata). Use for state/county aggregates, microdata extracts, immigrant shares, earnings-by-group, Card/Borjas-style panels. |
| `corpus` | Canonical local store for source bytes + parses + citation graph + annotations. 'check corpus store', 'cite something', 'find contradicting citations', 'has any repo already seen this DOI'. |
| `critique` | Adversarial review. Modes: model (Gemini+GPT), verify (fact-check), close (post-impl tests). 'review plan', 'what's wrong', 'fact-check'. |
| `data-acquisition` | Probe→stage→register for external datasets (research: Census/NCES/PSID; intel: `tools/download_*`, DATA_INVENTORY) |
| `dataset-register` | Register staged dataset in per-topic catalog with provenance, variables, access state, quirks. Use after /data-acquisition, adding a source to a topic, or formalizing an ad-hoc entry. |
| `de-slop` | Adversarial editor that hunts AI-prose patterns (vocabulary tells, structural padding, false authority). Use for "de-slop", "clean up prose", "check for AI writing" before publishing. |
| `emil-design-eng` | Emil Kowalski's philosophy on UI polish, component design, animation decisions, and the invisible details that make software feel great. |
| `entity-management` | Versioned, sourced entity dossiers across repos. Use when creating/updating company, stock, person, gene, drug, self, contract, or filing pages; routes intel public-company entities to analysis/entities and selve/general entities to docs/entities. |
| `figure` | Decide whether and how to show data: sentence vs table vs chart, forms /dataviz lacks (distributions, uncertainty, multiverse, sensitivity), tool by medium, and a blind-reader test graded against the data. |
| `first-principles` | Use for "help me think this through", "from first principles", or "what can we strip away?" when a decision or costly process needs its assumptions challenged and a fresh solution built from facts. |
| `goals` | Elicit or revise project goals and operating principles into docs/GOALS.md (mission, strategy, metrics, autonomy boundaries). Use when starting a project, pivoting strategy, or governance feels unclear. |
| `google-workspace` | Automate Google Workspace via gws CLI — Drive uploads, Sheets logs, Gmail alerts, Calendar. Use for session logs to sheets, artifact uploads, pipeline notifications. Not for general HTTP or interactive workflows. |
| `illustration-gen` | Generate designer-style SVGs from text prompts via Quiver Arrow API (paid). Use when: 'make a logo', 'generate an icon', 'illustrate this concept as SVG'. NOT for precise scientific/technical diagrams — use scientific-drawing instead. |
| `improve` | Use when: 'what should I fix next', 'suggest improvements', 'run maintenance'. Modes: harvest (gather+rank findings), suggest (repeated workflows → skills), maintain (quality checks + implement), tick (one orchestrator cycle). |
| `llmx-guide` | llmx CLI gotchas (Python/Bash). Use when writing llmx calls, debugging llmx failures, or choosing model/provider options. |
| `manim-animations` | Create mathematical animations using Manim. Use when the user mentions animations, mathematical visualizations, 3Blue1Brown-style videos, explaining math concepts visually, animating equations, or working with manim files. |
| `ml-ladder` | Before and during training or evaluating a learner: a preflight block (the harness ran, trivial policies on the exact panel, the smallest version, held-out really held out, one episode watched) with a checker, and which lever to change when a run fails or stalls. Built from our own dated incidents. |
| `modal` | Modal serverless Python. Writing/debugging Modal scripts, deploying, or choosing GPU/resource configs. |
| `model-guide` | Choose model and effort: cheapest frontier model that passes the verifier, cross-lab review for consequential judgment, facts from tools. Roster (Opus 5.6, GPT-6.3 Astra, GPT-6.2 Sol, Gemini 4, Fable 5.2, Grok 4.7, DeepSeek/LithosAI, SubQ Savant/Snap). Flags: /llmx-guide. |
| `observe` | Session/tool/hook health, retros, codebase audits, and 10x leverage sweeps (4 modes: `health`, `retro`, `audit`, `lever`). |
| `research` | 'find papers about', 'research X', 'what's known about'. One-shot research with source grading. /research-ops for cycles/compile/diff. |
| `research-ops` | Use when: 'run research cycle', 'compile memos into article', 'what's not in training data', 'dispatch parallel audit'. Autonomous research loops, knowledge compilation, training-data diff. For one-shot research questions use /research. |
| `scientific-drawing` | Use when: 'draw a diagram', 'scientific figure', 'visualize this', 'architecture diagram', 'plot this function'. Typst/CeTZ (fast, default), TikZ (math/circuits/chemistry), D2 (architecture/ERD), Asymptote (3D). |
| `socratic-tutor` | Vendored verbatim from janestreet/agent_skills (pin in `UPSTREAM.json`; `scripts/sync_upstream_skills.py` checks or pulls upstream). Socratic tutoring to mastery: diagnostic, 0-5 skill map, one question at a time, strict levels. |
| `sweep` | Codebase consistency scan (Flash classifier). Pattern/convention/config drift, function divergence. 'sweep', 'inconsistencies'. |
| `trending-scout` | Scan for new agent/AI ecosystem developments, filtered against what we already know. Use for "what's new", vendor updates, trending repos, "check for updates", weekly landscape scans. |
| `upgrade` | Full codebase audit, Gemini+GPT (inventory→plan→review→implement). 'audit codebase', 'find bugs'. Not /critique or /observe. |
| `verify-before` | Probe before acting, check status before claiming, predict before seeing outcomes. Modes: probe (validate on tiny slice), status (query live ground truth), preregister (lock prediction + decision rule before an experiment/eval reveals its result). |
| `writing-style` | Write emails, texts, outreach, scheduling notes, or any short prose on behalf of Markus Strasser in his voice. Embeds hard rules, register reference, and banned vocabulary; deeper guide lives in phenome. |
| `x-api` | X (Twitter) API v2 pay-per-use client — paginated user-tweets pull, cost-tracked Bearer auth, server-side cashtag extraction. Use when monitoring a curated set of finance/research accounts for ticker mentions and material claims. |
| `youtube-transcript` | Fetch YouTube transcripts via yt-dlp (auto-captions or subs, .vtt → plain text). Use when citing a podcast/video, quoting a speaker, or building a searchable video corpus. Transcript-only. |

## Hooks

`hooks/` contains shared hooks for Claude Code — safety gates, epistemic gates, session logging. Referenced by absolute path from each project's `settings.json`.

## Portability Notes

- **Portable**: Pure reasoning frameworks — work identically in any agent.
- **Mostly portable**: Reference Claude Code tool names (Bash, Grep, Glob, etc.) but core logic is prose. Other agents can follow the instructions even if tool names differ.
- **Claude-heavy**: Deep tool routing, embedded hooks, MCP orchestration. Need per-tool variants for full functionality elsewhere.
- **Claude-only**: Entirely dependent on Claude Code internals.

## Usage

To add the research skill to one project, run these commands from its root.

```bash
mkdir -p .claude/skills
ln -s ~/Projects/skills/research .claude/skills/research
```

From the skills repository, preview changes to the user directories and
projects under `~/Projects`. Review the output before applying the sync.

```bash
uv run --locked python3 scripts/sync_skill_links.py --dry-run
uv run --locked python3 scripts/sync_skill_links.py
```

The preview can create missing mirror directories. Applying the sync
can prune stale links and replace identical copies with links.
It skips project directories that already point to the same location.

## Lane CLI

`bin/lane` dispatches and supervises headless workers in recorded Git worktrees.
The review command builds a patch containing both tracked and untracked text
changes without touching the lane's index, then sends it to `llmx`:

```bash
bin/lane run fix-auth --repo ~/Projects/app --brief /tmp/fix-auth.md
bin/lane review fix-auth --model gpt-5.6 --effort high --bg
bin/lane ls
bin/lane resume fix-auth --note /tmp/fix-auth-resume.md
```

Review output defaults to `$LANE_HOME/<name>.review.md`; background completion
is recorded in `$LANE_HOME/<name>.review.done`, and a per-lane lock rejects
overlapping reviews. Worker and review liveness bind the PID to its recorded
process start time. Resume notes are lane-specific and atomically renamed to
`*.resume-note.consumed-<n>.md` before launch. Pass `--no-note` to resume
explicitly without a note.

A lane whose worker exits 0 is harvested to `$LANE_HOME/<name>.harvest/<UTC
stamp>/`, then its checkout is removed (`bin/lane-retire`). Read a finished
lane's work there, not in its worktree: `lane.patch` holds every change against
HEAD and is checked to reproduce the tree; `commits.patch` holds the lane's
commits, if any; `cache/` holds its `.claude/cache/` results and messages. The
harvest also keeps the other ignored files, `run.log.gz`, the brief and
`MANIFEST.json`, but skips rederivable caches: `.venv`, `node_modules` and the
like, and any directory a `CACHEDIR.TAG` marks, such as cargo's `target/`.
`lane review` reads the harvest. A checkout stays when the
worker failed, when the lane was launched with `--keep-checkout` (a lane you
will resume) or when a check fails, such as a process still inside it;
`$LANE_HOME/<name>.checkout-state` says which. `lane reap <name> --force`
harvests and removes it later. A worktree lane's branch is deleted only when
another ref holds its commits.

A repo that must not give a worker its full tree declares a checkout hook
(`git config lane.checkout <exe>`, or an executable `.claude/lane-checkout`).
Its lanes run in `$LANE_HOME/checkouts/<name>`, which the hook builds and
rechecks on reuse. There, `--seed-patch` and `--seed-file` start a new lane
from an earlier harvest. Genomics uses a hook for its donor-filtered checkouts:

```bash
bin/lane run fix-r2 --repo ~/Projects/genomics --brief /tmp/fix-r2.md --worker opencode \
  --seed-patch ~/.cache/lanes/fix.harvest/<stamp>/lane.patch \
  --seed-file ~/.cache/lanes/fix.harvest/<stamp>/cache/fix-result.md
```

## Archive

`_archive/` contains superseded skill versions.
