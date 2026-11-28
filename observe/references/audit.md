# Observe: `audit`

Answers: **Where is this codebase silently wrong, inconsistent, or missing enforcement?**
Combines correctness auditing, harness-gap checks, and convention sweeps into one evidence-gated pipeline.

## 1. Mechanical checks first ($0)

Before spending model review tokens, run what deterministic tools already catch:
- Repo test suite, typechecker, linter (`ruff`, `clippy`, `tsc`, etc.).
- Recent churn & high-risk seams: `git log --oneline --stat --no-merges -30` (bulk commits and fix-of-fix chains have the highest defect density).
- Dead-code / dangling-reference checks (grep for callers; targets referenced only by their own definition and tests are dead code—delete them, don't refactor them).

## 2. Cross-family code audit

For silent semantic, math, contract, or harness bugs that survive local tests:
- Dispatch two different model families reading the **actual codebase** (never prose-only summaries)—e.g., a read-only Codex Astra scout (`codex exec -s read-only -m gpt-6.2-astra -c model_reasoning_effort=high -C <repo>`) alongside Claude/Gemini subagents, or use `dump_codebase.py` for compact context packets when needed.
- Focus priority order: `BROKEN_REFERENCE > SILENT_WRONG_RESULT / ERROR_SWALLOWED > CONTRACT_DRIFT > HARNESS_ENFORCEMENT_GAP > DUPLICATION / INCONSISTENCY > DEAD_CODE`.
- For **harness gaps**: ask *why didn't tests, types, or a single shared definition catch this bug class?* Prefer collapsing duplicated invariants or adding one positive-control regression test over adding a new hook.

## 3. Evidence-gated triage & execution

Every finding disposition must cite primary evidence:
- **FIX:** Confirmed defect → root-cause fix + positive-control regression test (that fails when the bug returns). One logical change per commit.
- **REJECT ("already handled"):** Cite the exact `file:line` or passing test name.
- **DEFER:** Cite why it is out of scope or lower priority; never defer dead code with zero callers as "needs canary".

Verify all fixes with the repo's tests/checks before reporting completion.
