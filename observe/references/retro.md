# Observe: `retro`

Answers: **What failed, wasted turns, or required human steering in *this* session?**
Local capture only: no external model dispatch, no codebase-wide audit, and no unrequested fixes.

## Procedure

1. **Read the raw turns of this session** (not just your recollection of the end state):
   - **Failures:** commands, tools, or edits that errored or returned wrong results.
   - **User corrections / steers:** every place the user had to redirect, supply missing context, or catch a mistake.
   - **Time sinks:** loops, redundant checks, slow tooling, or dead ends that burned disproportionate turns. Mark each as agent-chosen or harness-imposed. Harness-imposed means a rule, hook, skill step, or budget demanded it; name the line that did, because its fix is a removal or a rewrite of that line and the agent's behavior was correct.
   - **What worked:** concrete techniques or tool choices worth keeping.
2. **Check recurrence** before proposing anything: grep `~/Projects/agent-infra/improvement-log.md` and the repo's `CLAUDE.md`/hooks for each issue.
   - 1st occurrence → log as observation only (do not propose a global rule or hook).
   - 2nd+ occurrence across sessions → propose a concrete architectural/hook/skill fix with a checkable predicate. For a harness-imposed sink the proposal is the removal, routed through `health` bucket 3.
3. **Output a concise table:**

| # | Category | What happened | Evidence (turn/file/cmd) | Recurrence | Proposed fix (or `none`) |
|---|---|---|---|---|---|

Keep recommendations proportional—most sessions produce 0–2 real action items, and **0 is a healthy result**.
