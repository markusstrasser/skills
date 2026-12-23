#!/usr/bin/env python3
"""Standalone narrative-blind cross-lab challenger for /rsi.

Implements manufactured asymmetry (data-sighted, narrative-blind): collects ONLY
raw machine facts (goal snippet, recent git log + diffstat, and sanitized tail
of the experiment ledger with agent prose, self-verdicts, and PASS badges
stripped), invokes an unprimed cross-lab model via `llmx chat --subscription
--lean`, and writes a SHA-bound `challenger-receipt/1` JSON to
`<git-common-dir>/rsi-challenger-receipts/` (shared across worktrees).

Fails open cleanly on `llmx` exit 6 (quota), offline/transient errors, or
missing binary so workflows never deadlock.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "challenger-receipt/1"
DEFAULT_MODEL = "gpt-6.3-astra"
DEFAULT_EFFORT = "high"
DEFAULT_TIMEOUT = 1800
GOAL_MAX_LINES = 25
GIT_LOG_LIMIT = 15
LEDGER_TAIL_ROWS = 12

CANDIDATE_LEDGERS = (
    "bots/EXPERIMENTS.jsonl",
    "EXPERIMENTS.jsonl",
    "evolver/ledger.jsonl",
)

PROSE_KEYS = frozenset({
    "reason",
    "notes",
    "note",
    "summary",
    "narrative",
    "verdict",
    "self_verdict",
    "conclusion",
    "comment",
    "comments",
    "explanation",
    "revive_if",
    "analysis",
    "rationale",
    "lessons",
    "takeaway",
    "decision",
    "regime_note",
    "caveat",
    "caveats",
    "recommendation",
    "next_steps",
    "ssot_verdict",
    "ssot_verdict_pooled",
})

PROSE_KEY_SUBSTRINGS = (
    "verdict",
    "narrative",
    "rationale",
    "summary",
    "comment",
    "reason",
    "note",
    "explanation",
    "badge",
    "takeaway",
    "conclusion",
)

BADGE_LINE_RE = re.compile(r"^\s*\[?!\[[^\]]*\]\([^\)]*\)\]?(\([^\)]*\))?\s*$")
BADGE_TOKEN_RE = re.compile(
    r"(?:\[(?:PASS|FAIL|VERIFIED|SHIP|CLEAN|OK|WARN|PROVEN|GREEN)\]"
    r"|(?:✅|🟢|❌|🔴|⚠️|🎉)"
    r"|\b(?:PASS(?:ED)?|VERIFIED\s+PASS|SELF[-_ ]VERDICT|READY\s+TO\s+SHIP)\b)",
    re.IGNORECASE,
)

SYSTEM_PROMPT = """\
You are an independent, narrative-blind technical challenger auditing a repository from raw facts only.
All agent explanations, rationalizations, self-verdicts, and PASS badges have been stripped.

Rules:
1. Do NOT invent busywork. If the git activity and raw ledger metrics show healthy progress or no clear strategic blind spot, return verdict "NOOP".
2. Return verdict "CHALLENGE" ONLY when you see a concrete load-bearing unproved assumption, repeated same-basin failure, or speculative code-vs-evidence drift.
3. Propose a materially distinct alternative mechanism (never a hyperparameter tweak) and the cheapest discriminating check (math/code check or $0 probe) with an explicit kill rule.
4. Output a JSON object inside a ```json fenced block with EXACT keys:
   - "verdict": "CHALLENGE" or "NOOP"
   - "load_bearing_assumption": string (empty string if NOOP)
   - "distinct_alternative": string (empty string if NOOP)
   - "cheapest_probe": string (empty string if NOOP)
   - "kill_rule": string (empty string if NOOP)
You may include brief factual rationale after the JSON block."""

USER_PROMPT = (
    "Audit the attached raw repository packet (goal, recent git log, diffstat, "
    "and prose-stripped ledger tail). Return the ```json verdict block as instructed."
)


def _run_git(repo: Path, args: list[str]) -> tuple[int, str, str]:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=False,
    )
    return proc.returncode, proc.stdout, proc.stderr


def resolve_repo_root(repo: Path) -> Path:
    rc, out, _ = _run_git(repo, ["rev-parse", "--show-toplevel"])
    if rc == 0 and out.strip():
        return Path(out.strip()).resolve()
    return repo.resolve()


def resolve_git_common_dir(repo: Path) -> Path:
    rc, out, _ = _run_git(repo, ["rev-parse", "--path-format=absolute", "--git-common-dir"])
    if rc == 0 and out.strip():
        return Path(out.strip()).resolve()
    rc2, out2, _ = _run_git(repo, ["rev-parse", "--git-common-dir"])
    if rc2 == 0 and out2.strip():
        p = Path(out2.strip())
        return p.resolve() if p.is_absolute() else (repo / p).resolve()
    return repo.resolve() / ".git"


def resolve_git_sha(repo: Path) -> str:
    rc, out, _ = _run_git(repo, ["rev-parse", "HEAD"])
    if rc == 0 and out.strip():
        return out.strip()
    return "UNCOMMITTED"


def resolve_base_ref(repo: Path, base_ref: str | None) -> str | None:
    if base_ref:
        rc, out, _ = _run_git(repo, ["rev-parse", "--verify", base_ref])
        return base_ref if rc == 0 and out.strip() else None
    rc, out, _ = _run_git(repo, ["rev-list", "--max-count", str(GIT_LOG_LIMIT + 1), "HEAD"])
    if rc != 0:
        return None
    shas = [line.strip() for line in out.splitlines() if line.strip()]
    if len(shas) >= 2:
        return shas[-1]
    return None


def scrub_text(text: str) -> str:
    cleaned = BADGE_TOKEN_RE.sub("", text)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    return cleaned.strip(" :-|")


def collect_goal_snippet(repo_root: Path) -> tuple[str | None, str]:
    for rel in (".claude/mission-state.md", "README.md"):
        candidate = repo_root / rel
        if candidate.is_file():
            raw_lines = candidate.read_text(encoding="utf-8", errors="replace").splitlines()[:GOAL_MAX_LINES]
            kept: list[str] = []
            for line in raw_lines:
                if BADGE_LINE_RE.match(line):
                    continue
                kept.append(BADGE_TOKEN_RE.sub("", line).rstrip())
            return rel, "\n".join(kept).strip()
    return None, "(no .claude/mission-state.md or README.md found)"


def discover_ledger(repo_root: Path, explicit_ledger: str | None) -> Path | None:
    if explicit_ledger:
        p = Path(explicit_ledger)
        if not p.is_absolute():
            p = repo_root / p
        return p.resolve() if p.is_file() else None
    for rel in CANDIDATE_LEDGERS:
        p = repo_root / rel
        if p.is_file():
            return p.resolve()
    return None


def _sanitize_nested(obj: Any, depth: int = 0, max_dict_keys: int = 18) -> Any:
    if depth > 4:
        return None
    if isinstance(obj, bool) or obj is None or isinstance(obj, (int, float)):
        return obj
    if isinstance(obj, str):
        if len(obj) > 120:
            return None
        scrubbed = scrub_text(obj)
        return scrubbed if scrubbed else None
    if isinstance(obj, list):
        items = [_sanitize_nested(x, depth + 1, max_dict_keys) for x in obj[:12]]
        items = [x for x in items if x is not None]
        return items if items else None
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        omitted = 0
        for k, v in obj.items():
            kl = str(k).lower()
            if kl in PROSE_KEYS or any(sub in kl for sub in PROSE_KEY_SUBSTRINGS):
                continue
            if len(out) >= max_dict_keys:
                omitted += 1
                continue
            sv = _sanitize_nested(v, depth + 1, max_dict_keys)
            if sv is not None and sv != {} and sv != []:
                out[str(k)] = sv
        if omitted:
            out["_omitted_keys"] = omitted
        return out if out else None
    return None


def sanitize_ledger_row(row: dict[str, Any]) -> dict[str, Any]:
    """Strip narrative prose, self-verdicts, and PASS badges from a ledger row."""
    clean: dict[str, Any] = {}
    for key in ("id", "date", "status", "commit", "schema_version"):
        if key in row and row[key] is not None:
            clean[key] = row[key]
    if "name" in row and isinstance(row["name"], str):
        clean["name"] = scrub_text(row["name"])[:120]
    if isinstance(row.get("provenance"), dict):
        prov = row["provenance"]
        compact_prov = {}
        for pk in ("git_sha", "abi_epoch", "rules_revision"):
            if pk in prov and isinstance(prov[pk], str):
                compact_prov[pk] = prov[pk][:12]
        if isinstance(prov.get("artifact_sha"), dict):
            compact_prov["artifact_count"] = len(prov["artifact_sha"])
        if compact_prov:
            clean["provenance"] = compact_prov
    for struct_key in ("design", "assumptions", "metrics"):
        if struct_key in row and isinstance(row[struct_key], dict):
            sanitized = _sanitize_nested(row[struct_key], depth=0)
            if sanitized:
                clean[struct_key] = sanitized
    return clean


def collect_ledger_tail(ledger_path: Path | None) -> tuple[str | None, list[dict[str, Any]], int]:
    if ledger_path is None or not ledger_path.is_file():
        return None, [], 0
    raw_bytes = ledger_path.read_bytes()
    digest = hashlib.sha256(raw_bytes).hexdigest()
    lines = [l for l in raw_bytes.decode("utf-8", errors="replace").splitlines() if l.strip()]
    tail_lines = lines[-LEDGER_TAIL_ROWS:]
    sanitized_rows: list[dict[str, Any]] = []
    for line in tail_lines:
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            sanitized_rows.append(sanitize_ledger_row(obj))
    return digest, sanitized_rows, len(lines)


def build_packet(
    repo_root: Path,
    ledger_path: Path | None,
    base_ref: str | None,
) -> dict[str, Any]:
    git_sha = resolve_git_sha(repo_root)
    resolved_base = resolve_base_ref(repo_root, base_ref)
    goal_src, goal_text = collect_goal_snippet(repo_root)

    rc_log, log_out, _ = _run_git(repo_root, ["log", "--oneline", "-n", str(GIT_LOG_LIMIT)])
    git_log = log_out.strip() if rc_log == 0 else "(git log unavailable)"

    if resolved_base:
        rc_diff, diff_out, _ = _run_git(repo_root, ["diff", "--stat", f"{resolved_base}..HEAD"])
        git_diffstat = diff_out.strip() if rc_diff == 0 else "(git diff --stat unavailable)"
    else:
        rc_diff, diff_out, _ = _run_git(repo_root, ["show", "--stat", "--format=", "HEAD"])
        git_diffstat = diff_out.strip() if rc_diff == 0 else "(single-commit or no git history)"

    ledger_sha256, ledger_rows, total_ledger_rows = collect_ledger_tail(ledger_path)

    sections = [
        f"# Narrative-Blind Challenger Packet",
        f"- repo: {repo_root.name}",
        f"- git_sha: {git_sha}",
        f"- base_ref: {resolved_base or 'ROOT'}",
        f"- goal_source: {goal_src or 'none'}",
        f"- ledger_source: {ledger_path.relative_to(repo_root) if ledger_path and ledger_path.is_relative_to(repo_root) else (str(ledger_path) if ledger_path else 'none')}",
        f"- ledger_sha256: {ledger_sha256 or 'none'}",
        "",
        "## 1. Repo Goal (first 25 lines, badges stripped)",
        goal_text,
        "",
        f"## 2. Recent Git Log (last {GIT_LOG_LIMIT} commits)",
        "```text",
        git_log,
        "```",
        "",
        f"## 3. Git Diffstat ({resolved_base or 'HEAD'}..HEAD)",
        "```text",
        git_diffstat or "(no diff)",
        "```",
        "",
        f"## 4. Experiment Ledger Tail (last {len(ledger_rows)} of {total_ledger_rows} rows; prose & self-verdicts stripped)",
    ]
    if ledger_rows:
        sections.append("```jsonl")
        for row in ledger_rows:
            sections.append(json.dumps(row, sort_keys=True, separators=(",", ":")))
        sections.append("```")
    else:
        sections.append("(no experiment ledger present)")

    packet_md = "\n".join(sections) + "\n"
    return {
        "git_sha": git_sha,
        "base_ref": resolved_base,
        "goal_source": goal_src,
        "ledger_path": str(ledger_path) if ledger_path else None,
        "ledger_sha256": ledger_sha256,
        "ledger_rows_included": len(ledger_rows),
        "packet_sha256": hashlib.sha256(packet_md.encode("utf-8")).hexdigest(),
        "packet_markdown": packet_md,
    }


def _extract_json_object(text: str) -> dict[str, Any] | None:
    stripped = text.strip()
    if stripped.startswith("{"):
        try:
            obj = json.loads(stripped)
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            pass

    for match in re.finditer(r"```(?:json)?\s*\n(.*?)```", text, re.DOTALL | re.IGNORECASE):
        candidate = match.group(1).strip()
        try:
            obj = json.loads(candidate)
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            continue

    # Balanced-brace scan for first JSON object containing "verdict"
    decoder = json.JSONDecoder()
    idx = 0
    while idx < len(text):
        brace = text.find("{", idx)
        if brace == -1:
            break
        try:
            obj, end = decoder.raw_decode(text, brace)
            if isinstance(obj, dict) and "verdict" in obj:
                return obj
            idx = end
        except json.JSONDecodeError:
            idx = brace + 1
    return None


def parse_challenger_response(raw_text: str) -> dict[str, str]:
    obj = _extract_json_object(raw_text)
    if obj is not None:
        raw_verdict = str(obj.get("verdict", "NOOP")).strip().upper()
        verdict = "CHALLENGE" if raw_verdict == "CHALLENGE" else "NOOP"
        return {
            "verdict": verdict,
            "load_bearing_assumption": str(obj.get("load_bearing_assumption", "") or "").strip(),
            "distinct_alternative": str(obj.get("distinct_alternative", "") or "").strip(),
            "cheapest_probe": str(obj.get("cheapest_probe", "") or "").strip(),
            "kill_rule": str(obj.get("kill_rule", "") or "").strip(),
        }

    # Fallback key: value parser
    fields = {
        "verdict": "NOOP",
        "load_bearing_assumption": "",
        "distinct_alternative": "",
        "cheapest_probe": "",
        "kill_rule": "",
    }
    for key in list(fields.keys()):
        m = re.search(rf"^\s*[-*]?\s*\*?\*?{key}\*?\*?\s*:\s*(.+)$", raw_text, re.IGNORECASE | re.MULTILINE)
        if m:
            fields[key] = m.group(1).strip().strip("`\"'")
    fields["verdict"] = "CHALLENGE" if fields["verdict"].upper().startswith("CHALLENGE") else "NOOP"
    return fields


def invoke_llmx(
    packet_md: str,
    model: str,
    effort: str,
    timeout: int,
) -> tuple[bool, int, str, str]:
    """Invoke llmx chat --subscription --lean. Returns (ok, exit_code, response_text, error_msg)."""
    with tempfile.TemporaryDirectory(prefix="rsi-challenger-") as tmpdir:
        packet_file = Path(tmpdir) / "packet.md"
        out_file = Path(tmpdir) / "response.md"
        packet_file.write_text(packet_md, encoding="utf-8")
        cmd = [
            "llmx",
            "chat",
            "--subscription",
            "--lean",
            "-m",
            model,
            "-e",
            effort,
            "--timeout",
            str(timeout),
            "-s",
            SYSTEM_PROMPT,
            "-f",
            str(packet_file),
            "-o",
            str(out_file),
            USER_PROMPT,
        ]
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout + 30,
                check=False,
            )
        except FileNotFoundError:
            return False, 127, "", "llmx binary not found on PATH"
        except subprocess.TimeoutExpired:
            return False, 124, "", f"llmx timed out after {timeout}s"

        if proc.returncode != 0:
            err_tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-3:]
            err_msg = " | ".join(err_tail) if err_tail else f"llmx exited {proc.returncode}"
            return False, proc.returncode, "", err_msg

        if not out_file.is_file():
            return False, 1, "", "llmx succeeded without writing -o output file"
        return True, 0, out_file.read_text(encoding="utf-8", errors="replace"), ""


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".tmp-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def default_receipt_path(common_dir: Path, git_sha: str, now_utc: dt.datetime) -> Path:
    stamp = now_utc.strftime("%Y%m%dT%H%M%SZ")
    sha8 = git_sha[:8] if git_sha else "nogit"
    return common_dir / "rsi-challenger-receipts" / f"challenger-{stamp}-{sha8}.json"


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Narrative-blind cross-lab challenger producing SHA-bound challenger-receipt/1 JSON."
    )
    p.add_argument("--repo", default=".", help="Path inside target git repo (default: .)")
    p.add_argument("--ledger", default=None, help="Explicit path to experiment ledger JSONL")
    p.add_argument("--base-ref", default=None, help="Git base ref for diffstat (default: HEAD~15 clamped)")
    p.add_argument("--model", default=DEFAULT_MODEL, help=f"Challenger model (default: {DEFAULT_MODEL})")
    p.add_argument("--effort", default=DEFAULT_EFFORT, help=f"Reasoning effort (default: {DEFAULT_EFFORT})")
    p.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT, help=f"llmx timeout seconds (default: {DEFAULT_TIMEOUT})")
    p.add_argument("--out", default=None, help="Explicit output JSON receipt path")
    p.add_argument("--dry-run", action="store_true", help="Print packet & dispatch metadata without calling llmx")
    p.add_argument("--mock-response", default=None, help="Read model response from file instead of invoking llmx")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    repo_root = resolve_repo_root(Path(args.repo))
    common_dir = resolve_git_common_dir(repo_root)
    ledger_path = discover_ledger(repo_root, args.ledger)
    packet = build_packet(repo_root, ledger_path, args.base_ref)
    now_utc = dt.datetime.now(dt.timezone.utc)
    ts_iso = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")

    out_path = Path(args.out).resolve() if args.out else default_receipt_path(common_dir, packet["git_sha"], now_utc)
    raw_md_path = out_path.with_suffix(".md")

    if args.dry_run:
        plan = {
            "dry_run": True,
            "schema": SCHEMA_VERSION,
            "repo_root": str(repo_root),
            "git_sha": packet["git_sha"],
            "base_ref": packet["base_ref"],
            "ledger_path": packet["ledger_path"],
            "ledger_sha256": packet["ledger_sha256"],
            "ledger_rows_included": packet["ledger_rows_included"],
            "packet_sha256": packet["packet_sha256"],
            "model": args.model,
            "effort": args.effort,
            "out_path": str(out_path),
            "packet_markdown": packet["packet_markdown"],
        }
        print(json.dumps(plan, indent=2))
        return 0

    fail_open = False
    fail_open_reason = ""
    llmx_exit_code = 0

    if args.mock_response:
        mock_path = Path(args.mock_response)
        raw_response = mock_path.read_text(encoding="utf-8", errors="replace")
    else:
        ok, llmx_exit_code, raw_response, err_msg = invoke_llmx(
            packet_md=packet["packet_markdown"],
            model=args.model,
            effort=args.effort,
            timeout=args.timeout,
        )
        if not ok:
            fail_open = True
            fail_open_reason = err_msg
            raw_response = (
                f"# Challenger Fail-Open\n\n"
                f"- status: fail_open\n"
                f"- model: {args.model}\n"
                f"- exit_code: {llmx_exit_code}\n"
                f"- reason: {err_msg}\n"
            )
            print(
                f"[CHALLENGER-FAIL-OPEN] model={args.model} exit={llmx_exit_code} reason={err_msg}",
                file=sys.stderr,
            )

    if fail_open:
        parsed = {
            "verdict": "NOOP",
            "load_bearing_assumption": "",
            "distinct_alternative": "",
            "cheapest_probe": "",
            "kill_rule": "",
        }
    else:
        parsed = parse_challenger_response(raw_response)

    atomic_write_text(raw_md_path, raw_response)

    receipt: dict[str, Any] = {
        "schema": SCHEMA_VERSION,
        "status": "fail_open" if fail_open else "ok",
        "fail_open": fail_open,
        "fail_open_reason": fail_open_reason if fail_open else None,
        "llmx_exit_code": llmx_exit_code,
        "authored_by": "challenger.py",
        "git_sha": packet["git_sha"],
        "base_ref": packet["base_ref"],
        "ledger_path": packet["ledger_path"],
        "ledger_sha256": packet["ledger_sha256"],
        "ledger_rows_included": packet["ledger_rows_included"],
        "packet_sha256": packet["packet_sha256"],
        "ts": ts_iso,
        "model": args.model,
        "effort": args.effort,
        "verdict": parsed["verdict"],
        "load_bearing_assumption": parsed["load_bearing_assumption"],
        "distinct_alternative": parsed["distinct_alternative"],
        "cheapest_probe": parsed["cheapest_probe"],
        "kill_rule": parsed["kill_rule"],
        "raw_markdown_path": str(raw_md_path),
    }

    atomic_write_text(out_path, json.dumps(receipt, indent=2) + "\n")
    print(json.dumps({"receipt_path": str(out_path), **receipt}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
