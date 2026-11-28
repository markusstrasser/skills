# Observe: `lever`

Answers: **Where is a 10× win or an unframed blind spot that reactive failure logs never surface?**
Absorbs `lever`, `missing` (negative-space sweep), `generators` (minting new discovery questions from off-trail wins), and `architecture` (repeated cross-session workflows).

## 1. Frame the surface, consumer, and axis

Do not default to "make it cheaper/faster"—discover which axis actually moves the needle:

| Axis | Question | Measurement |
|---|---|---|
| **Faster** | 10× lower latency, turns, or cost? | wall-clock, turns, tokens, `$` |
| **Better** | Materially higher accuracy/recall/reliability? | eval / ground-truth score |
| **More** | Missing capability or data plane? | coverage % / existence |
| **Simpler** | Collapse moving parts, rules, or hooks? | components, LOC, cognitive load |
| **Unnecessary** | Should this task or layer exist at all? | need eliminated |

Name the **consumer** explicitly (agent vs human)—this immediately eliminates wrong-consumer ideas (e.g., interactive TUIs for headless agents).

## 2. Build the exclusion list (mandatory for negative-space / "what am I missing?")

Before proposing "missing" ideas, inventory what already exists, was parked, or was vetoed:
1. Grep the repo's docs, `ideas.md`, `CLAUDE.md`, `vetoed-decisions.md`, and sibling `~/Projects/*` READMEs.
2. Exclude everything already covered so the sweep searches **unframed categories** rather than rediscovering backlog items.

## 3. Hunt & ground candidates

Choose the lens that fits the question:
- **Known high-traffic surface (`lever`):** Trace the live end-to-end bottleneck (timing ledgers, profiling, real transcripts) before proposing a mechanism; check frontier prior art (`frontier find`) if ML/systems-adjacent.
- **Negative space (`missing`):** Ask across orthogonal angles—*what upstream/downstream boundary is treated as fixed? what failure mode has no ground-truth check? what manual step is the operator still acting as message bus for?*
- **Off-trail wins (`generators`):** Collect recent high-value wins that arrived outside standing checks; cluster the *abstract question* that would have produced each win systematically.

## 4. Validate and ship or propose

- Verify every candidate against actual files/callers/timings. Drop weak ideas—**0–2 strong levers beat a padded list of 10**.
- For reversible local improvements with one clear approach, implement and measure before/after. For architectural or cross-project changes, present a concise decision table (lever, axis, measured baseline, expected gain, maintenance cost).
