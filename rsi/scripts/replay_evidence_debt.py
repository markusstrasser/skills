#!/usr/bin/env python3
"""Point-in-time historical replay of candidate `evidence_debt` triggers.

Reconstructs repository and experiment-ledger state strictly at each historical
commit timestamp `t` (using `git show <sha>:<ledger>` and receipt `created_utc`
<= `t` — zero lookahead), collapses adjacent triggers into independent episodes
with a configurable cooldown, and evaluates:

  - E1 (primary): >=2 consecutive `killed`/`shelved` rows in the SAME
    mechanism/campaign family at the ledger tail, followed by continued prod
    commits (>=3 prod commits or >=500 prod LOC; also reports strict AND).
  - E2: Unqualified >=2 consecutive `killed`/`shelved` rows at the ledger tail,
    followed by continued prod commits.
  - E3a: Prod commits >= 8 AND prod LOC >= 3000 since last qualifying ledger
    outcome (new row appended; administrative 0-row edits do NOT reset).
  - E3b: Prod commits >= 10 AND prod LOC >= 5000 since last qualifying ledger
    outcome.
  - E3c: `ledger_rows_since_best_moved` (rows appended without improving best
    comparable headline scalar metric).

Also reports path-scoped E3 (ML/bot paths only), diag-receipt-reset sensitivity,
and a no-ledger counterfactual on repos without an experiment ledger.
"""
from __future__ import annotations

import argparse
import collections
import dataclasses
import datetime as dt
import glob
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

NON_PROD_EXTS = frozenset({
    ".md",
    ".rst",
    ".txt",
    ".jsonl",
    ".lock",
    ".svg",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".pdf",
    ".csv",
    ".tsv",
})

NON_PROD_DIR_PARTS = frozenset({
    "docs",
    "doc",
    ".claude",
    ".github",
    "tests",
    "test",
    "__tests__",
    "fixtures",
    "testdata",
    "benches",
    "benchmarks",
    "scratch",
    ".model-review",
})

TEST_FILE_RE = re.compile(
    r"(?:^|/)(?:test_[^/]+|[^/]+_test\.[^/]+|[^/]+\.test\.[^/]+|[^/]+\.spec\.[^/]+|conftest\.py)$",
    re.IGNORECASE,
)

INFRA_SCOPE_RE = re.compile(
    r"^\[(?:core|client|sim|seat|seat-view|tests|test|docs|chore|tools|rig|cloud|dx|scripts|oracle|lakehouse|calling|report|v6|v5|prs|qualification|plans|engine|deliver|stage|feedback|referee)\b",
    re.IGNORECASE,
)

# Canonical campaign / mechanism family patterns checked in order
FAMILY_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("wave-c", re.compile(r"\bwave[-_ ]?c\b", re.IGNORECASE)),
    ("wave-4c", re.compile(r"\bwave[-_ ]?4c\b", re.IGNORECASE)),
    ("p0a-stream", re.compile(r"\bp0a\b", re.IGNORECASE)),
    ("b1-counterfactual", re.compile(r"\b(?:b1(?:v[0-9]+)?|counterfactual[-_ ]?loc|reach[-_ ]?gap[-_ ]?v1)\b", re.IGNORECASE)),
    ("b2-canary", re.compile(r"\bb2[-_ ]?(?:r[0-9]|mage|rogue)\b", re.IGNORECASE)),
    ("epoch-b3", re.compile(r"\b(?:epoch[-_ ]?b3|b3[-_ ]?)\b", re.IGNORECASE)),
    ("dual-teacher", re.compile(r"\bdual[-_ ]?teacher\b", re.IGNORECASE)),
    ("t2-arch", re.compile(r"\b(?:t2[-_ ]?(?:readout|crossattn|stage|arch)|arch5x[-_ ]?t2)\b", re.IGNORECASE)),
    ("s3-generalist", re.compile(r"\bs3[-_ ]?generalist\b", re.IGNORECASE)),
    ("r2-frost", re.compile(r"\br2[-_ ]?[ab]\b", re.IGNORECASE)),
    ("decode-override", re.compile(r"\bdecode[-_ ]?(?:confirm|override)\b", re.IGNORECASE)),
    ("anakin-t9", re.compile(r"\b(?:anakin[-_ ]?t9|t9[-_ ]?event[-_ ]?gate)\b", re.IGNORECASE)),
)

STOP_TOKENS = frozenset({
    "arena",
    "exp",
    "experiment",
    "fresh",
    "recount",
    "kill",
    "killed",
    "shelved",
    "active",
    "retired",
    "stage",
    "phase",
    "probe",
    "screen",
    "falsification",
    "confirm",
    "confirmation",
    "test",
    "run",
    "study",
    "audit",
    "eval",
    "bench",
    "v1",
    "v2",
    "v3",
    "v4",
    "s0",
    "s1",
    "s2",
    "s3",
})


@dataclasses.dataclass(frozen=True)
class CommitRecord:
    sha: str
    ts: int  # unix epoch seconds
    iso: str
    subject: str
    files: tuple[tuple[str, int, int], ...]  # (path, added, deleted)
    prod_added: int
    prod_deleted: int
    is_prod: bool
    scoped_prod_added: int
    is_scoped_prod: bool
    touches_ledger: bool


@dataclasses.dataclass(frozen=True)
class DiagReceipt:
    path: str
    created_ts: int
    created_iso: str
    git_sha: str
    config_hash: str


@dataclasses.dataclass
class Episode:
    trigger: str
    first_ts: int
    first_iso: str
    first_sha: str
    last_ts: int
    last_iso: str
    last_sha: str
    fire_count: int
    prod_commits: int
    prod_loc: int
    detail: str
    commit_subjects: list[str]
    infra_fraction: float


def is_prod_path(path: str) -> bool:
    norm = path.replace("\\", "/").strip()
    if not norm:
        return False
    p = Path(norm)
    if p.suffix.lower() in NON_PROD_EXTS:
        return False
    parts = set(p.parts[:-1])
    if parts & NON_PROD_DIR_PARTS:
        return False
    if TEST_FILE_RE.search(norm):
        return False
    if p.name in {"EXPERIMENTS.jsonl", "README.md", "CLAUDE.md", "AGENTS.md", "Cargo.lock", "uv.lock"}:
        return False
    return True


def matches_scope_prefixes(path: str, prefixes: tuple[str, ...]) -> bool:
    if not prefixes:
        return True
    norm = path.replace("\\", "/").strip()
    return any(norm.startswith(pref) for pref in prefixes)


def extract_family(row: dict[str, Any]) -> str:
    """Extract deterministic mechanism/campaign family for a ledger row."""
    for explicit_key in ("campaign", "family", "mechanism_family"):
        val = row.get(explicit_key)
        if isinstance(val, str) and val.strip():
            return val.strip().lower()
    tags = row.get("tags")
    if isinstance(tags, list) and tags:
        first = str(tags[0]).strip().lower()
        if first:
            return first

    row_id = str(row.get("id") or "")
    row_name = str(row.get("name") or "")
    combined = f"{row_id} {row_name}"

    for label, pat in FAMILY_PATTERNS:
        if pat.search(combined):
            return label

    # Generic fallback: normalize id without repo prefix and YYYYMMDD date token
    cleaned = re.sub(r"^[a-z]+-20\d{6}-", "", row_id.lower())
    cleaned = re.sub(r"20\d{6}[-_]?", "", cleaned)
    tokens = [
        tok for tok in re.split(r"[-_\s/]+", cleaned)
        if tok and tok not in STOP_TOKENS and not tok.isdigit()
    ]
    if len(tokens) >= 2:
        return f"{tokens[0]}-{tokens[1]}"
    if tokens:
        return tokens[0]
    return row_id.lower() or "unknown"


def extract_comparable_headline_metric(row: dict[str, Any]) -> tuple[str, float] | None:
    """Extract a comparable headline win-rate metric if present (Arena nine_greedy / win_rate)."""
    metrics = row.get("metrics")
    if not isinstance(metrics, dict):
        return None

    # Prefer standardized Arena nine-cell greedy win rate in percentage points [0..100]
    if isinstance(metrics.get("nine_greedy_pts"), dict):
        vals = [float(v) for v in metrics["nine_greedy_pts"].values() if isinstance(v, (int, float))]
        if vals:
            return ("nine_greedy_pp", max(vals))
    if isinstance(metrics.get("nine"), dict) and isinstance(metrics["nine"].get("greedy"), (int, float)):
        return ("nine_greedy_pp", float(metrics["nine"]["greedy"]))
    if isinstance(metrics.get("c0_delay_baseline"), dict):
        v = metrics["c0_delay_baseline"].get("nine_greedy_mean_sd_pp")
        if isinstance(v, list) and v and isinstance(v[0], (int, float)):
            return ("nine_greedy_pp", float(v[0]))
    if isinstance(metrics.get("scores"), dict):
        vals = [
            float(v) for k, v in metrics["scores"].items()
            if isinstance(v, (int, float)) and k not in {"always-same-action", "blind", "random"}
        ]
        if vals:
            return ("scores_max", max(vals))
    for key in ("nine_greedy_pp", "headline_wr_pp", "win_rate_pp", "win_rate"):
        if isinstance(metrics.get(key), (int, float)):
            val = float(metrics[key])
            if key == "win_rate" and val <= 1.0:
                val *= 100.0
            return ("headline_wr_pp", val)
    return None


def tail_kill_streak(rows: list[dict[str, Any]], same_family: bool) -> tuple[int, str | None, list[str]]:
    """Return (streak_len, family_or_none, row_ids) for consecutive killed/shelved rows at ledger tail."""
    if not rows:
        return 0, None, []
    streak_ids: list[str] = []
    target_family: str | None = None
    for row in reversed(rows):
        status = str(row.get("status") or "").strip().lower()
        if status not in ("killed", "shelved"):
            break
        fam = extract_family(row)
        if same_family:
            if target_family is None:
                target_family = fam
            elif fam != target_family:
                break
        streak_ids.append(str(row.get("id") or "?"))
    streak_ids.reverse()
    return len(streak_ids), target_family, streak_ids


def parse_iso_ts(raw: str) -> int:
    s = raw.strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    return int(dt.datetime.fromisoformat(s).timestamp())


def load_diag_receipts(receipt_dir: Path | None) -> list[DiagReceipt]:
    if not receipt_dir or not receipt_dir.is_dir():
        return []
    receipts: list[DiagReceipt] = []
    for p in sorted(receipt_dir.glob("diag-receipt-*.json")):
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        created = data.get("created_utc")
        if not isinstance(created, str):
            continue
        try:
            ts = parse_iso_ts(created)
        except Exception:
            continue
        receipts.append(
            DiagReceipt(
                path=str(p),
                created_ts=ts,
                created_iso=created,
                git_sha=str(data.get("git_sha") or ""),
                config_hash=str(data.get("config_hash") or ""),
            )
        )
    receipts.sort(key=lambda r: r.created_ts)
    return receipts


def load_git_commits(
    repo: Path,
    since: str | None,
    ledger_rel: str | None,
    scope_prefixes: tuple[str, ...] = (),
) -> list[CommitRecord]:
    cmd = [
        "git",
        "-C",
        str(repo),
        "log",
        "--first-parent",
        "--reverse",
        "--format=@@@%H\t%ct\t%aI\t%s",
        "--numstat",
    ]
    if since:
        cmd.append(f"--since={since}")
    out = subprocess.check_output(cmd, text=True, errors="replace")

    records: list[CommitRecord] = []
    cur_meta: tuple[str, int, str, str] | None = None
    cur_files: list[tuple[str, int, int]] = []

    def _flush() -> None:
        if cur_meta is None:
            return
        sha, ts, iso, subj = cur_meta
        prod_add = 0
        prod_del = 0
        scoped_add = 0
        touches_ledger = False
        for path, add_n, del_n in cur_files:
            norm = path.replace("\\", "/")
            if ledger_rel and norm == ledger_rel:
                touches_ledger = True
            if is_prod_path(norm):
                prod_add += add_n
                prod_del += del_n
                if matches_scope_prefixes(norm, scope_prefixes):
                    scoped_add += add_n
        records.append(
            CommitRecord(
                sha=sha,
                ts=ts,
                iso=iso,
                subject=subj,
                files=tuple(cur_files),
                prod_added=prod_add,
                prod_deleted=prod_del,
                is_prod=prod_add > 0 or prod_del > 0,
                scoped_prod_added=scoped_add,
                is_scoped_prod=scoped_add > 0,
                touches_ledger=touches_ledger,
            )
        )

    for line in out.splitlines():
        if line.startswith("@@@"):
            _flush()
            parts = line[3:].split("\t", 3)
            if len(parts) == 4:
                cur_meta = (parts[0], int(parts[1]), parts[2], parts[3])
            else:
                cur_meta = None
            cur_files = []
        elif line.strip() and cur_meta is not None:
            parts = line.split("\t")
            if len(parts) >= 3:
                add_s, del_s, path = parts[0], parts[1], parts[2]
                # Handle rename format `a/{old => new}/b`
                if " => " in path:
                    path = re.sub(r"\{[^{}]*=>\s*([^{}]*)\}", r"\1", path)
                    if " => " in path:
                        path = path.split(" => ", 1)[1]
                add_n = int(add_s) if add_s.isdigit() else 0
                del_n = int(del_s) if del_s.isdigit() else 0
                cur_files.append((path.strip(), add_n, del_n))
    _flush()
    return records


def load_ledger_at_commit(repo: Path, sha: str, ledger_rel: str) -> list[dict[str, Any]]:
    proc = subprocess.run(
        ["git", "-C", str(repo), "show", f"{sha}:{ledger_rel}"],
        capture_output=True,
        text=True,
        errors="replace",
        check=False,
    )
    if proc.returncode != 0:
        return []
    rows: list[dict[str, Any]] = []
    for line in proc.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            rows.append(obj)
    return rows


def collapse_episodes(
    raw_fires: list[dict[str, Any]],
    cooldown_hours: float = 4.0,
) -> list[Episode]:
    """Collapse fires within a fixed `cooldown_hours` window from episode start.

    Models a real live cooldown: firing at `t0` suppresses repeats during
    `[t0, t0 + cooldown_s]`; the next eligible fire strictly after `t0 + cooldown_s`
    opens a new independent alert episode.
    """
    cooldown_s = int(cooldown_hours * 3600)
    episodes: list[Episode] = []
    for fire in raw_fires:
        if episodes and (fire["ts"] - episodes[-1].first_ts) <= cooldown_s:
            ep = episodes[-1]
            ep.last_ts = fire["ts"]
            ep.last_iso = fire["iso"]
            ep.last_sha = fire["sha"]
            ep.fire_count += 1
            ep.prod_commits = max(ep.prod_commits, fire["prod_commits"])
            ep.prod_loc = max(ep.prod_loc, fire["prod_loc"])
            if fire["subject"] not in ep.commit_subjects:
                ep.commit_subjects.append(fire["subject"])
            ep.infra_fraction = _infra_fraction(ep.commit_subjects)
        else:
            subjects = list(fire.get("window_subjects") or [fire["subject"]])
            episodes.append(
                Episode(
                    trigger=fire["trigger"],
                    first_ts=fire["ts"],
                    first_iso=fire["iso"],
                    first_sha=fire["sha"],
                    last_ts=fire["ts"],
                    last_iso=fire["iso"],
                    last_sha=fire["sha"],
                    fire_count=1,
                    prod_commits=fire["prod_commits"],
                    prod_loc=fire["prod_loc"],
                    detail=fire["detail"],
                    commit_subjects=subjects,
                    infra_fraction=_infra_fraction(subjects),
                )
            )
    return episodes


def _infra_fraction(subjects: list[str]) -> float:
    if not subjects:
        return 0.0
    infra = sum(1 for s in subjects if INFRA_SCOPE_RE.match(s.strip()))
    return round(infra / len(subjects), 3)


def replay_repo(
    repo: Path,
    since: str | None = "2026-11-25",
    ledger_rel: str | None = None,
    receipt_dir: Path | None = None,
    scope_prefixes: tuple[str, ...] = (),
    cooldown_hours: float = 4.0,
    allow_no_ledger_e3: bool = False,
) -> dict[str, Any]:
    """Run strict zero-lookahead historical replay over `repo`."""
    commits = load_git_commits(repo, since=since, ledger_rel=ledger_rel, scope_prefixes=scope_prefixes)
    receipts = load_diag_receipts(receipt_dir)

    active_days = sorted({dt.datetime.fromtimestamp(c.ts, dt.timezone.utc).strftime("%Y-%m-%d") for c in commits})
    n_active_days = max(1, len(active_days))

    # Point-in-time state
    ledger_exists = False
    cur_rows: list[dict[str, Any]] = []
    prev_row_count = 0
    ledger_commit_count = 0
    qualifying_ledger_commits = 0
    admin_ledger_commits = 0

    # Counters since last qualifying ledger outcome
    prod_commits_since_ledger = 0
    prod_loc_since_ledger = 0
    window_subjects_ledger: list[str] = []

    # Counters since last qualifying ledger outcome OR diag receipt (sensitivity)
    prod_commits_since_ledger_or_rcpt = 0
    prod_loc_since_ledger_or_rcpt = 0
    window_subjects_lr: list[str] = []
    receipt_idx = 0

    # Path-scoped counters (e.g. bots/ only) since last qualifying ledger outcome
    scoped_commits_since_ledger = 0
    scoped_loc_since_ledger = 0
    window_subjects_scoped: list[str] = []

    # Counters since current kill-streak started (for E1 / E2)
    prod_commits_since_kill = 0
    prod_loc_since_kill = 0
    window_subjects_kill: list[str] = []

    # Metric ratchet state (for E3c: ledger_rows_since_best_moved)
    best_by_metric: dict[str, float] = {}
    rows_since_best_moved = 0
    rows_since_best_moved_seeded = 0  # only starts counting once >=1 comparable metric has been seen
    comparable_metric_rows = 0
    total_qualifying_rows_seen = 0

    raw_fires: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)

    # Also seed ledger state from parent of first commit in window if ledger already existed before `since`
    if ledger_rel and commits:
        first_parent_rows = load_ledger_at_commit(repo, f"{commits[0].sha}~1", ledger_rel)
        if first_parent_rows:
            ledger_exists = True
            cur_rows = first_parent_rows
            prev_row_count = len(first_parent_rows)
            for r in first_parent_rows:
                m = extract_comparable_headline_metric(r)
                if m:
                    k, v = m
                    best_by_metric[k] = max(best_by_metric.get(k, float("-inf")), v)

    for c in commits:
        # Advance diag-receipts strictly <= c.ts (zero lookahead!)
        new_receipt_seen = False
        while receipt_idx < len(receipts) and receipts[receipt_idx].created_ts <= c.ts:
            new_receipt_seen = True
            receipt_idx += 1
        if new_receipt_seen:
            prod_commits_since_ledger_or_rcpt = 0
            prod_loc_since_ledger_or_rcpt = 0
            window_subjects_lr = []

        # Process ledger update AT commit c
        if ledger_rel and c.touches_ledger:
            ledger_commit_count += 1
            new_rows = load_ledger_at_commit(repo, c.sha, ledger_rel)
            if new_rows:
                ledger_exists = True
            delta = len(new_rows) - prev_row_count
            if delta > 0:
                qualifying_ledger_commits += 1
                added_rows = new_rows[prev_row_count:]
                total_qualifying_rows_seen += len(added_rows)
                for r in added_rows:
                    m = extract_comparable_headline_metric(r)
                    if m is not None:
                        comparable_metric_rows += 1
                        mk, mv = m
                        if mv > best_by_metric.get(mk, float("-inf")):
                            best_by_metric[mk] = mv
                            rows_since_best_moved = 0
                            rows_since_best_moved_seeded = 0
                        else:
                            rows_since_best_moved += 1
                            rows_since_best_moved_seeded += 1
                    else:
                        rows_since_best_moved += 1
                        if best_by_metric:
                            rows_since_best_moved_seeded += 1

                # Reset outcome counters on qualifying new ledger rows
                prod_commits_since_ledger = 0
                prod_loc_since_ledger = 0
                window_subjects_ledger = []
                prod_commits_since_ledger_or_rcpt = 0
                prod_loc_since_ledger_or_rcpt = 0
                window_subjects_lr = []
                scoped_commits_since_ledger = 0
                scoped_loc_since_ledger = 0
                window_subjects_scoped = []

                # Reset kill-window building counters when new rows land
                prod_commits_since_kill = 0
                prod_loc_since_kill = 0
                window_subjects_kill = []
            else:
                # Administrative / tag / correction edit (0 net new rows)
                admin_ledger_commits += 1

            cur_rows = new_rows
            prev_row_count = len(new_rows)

        # Update prod counters if this commit modified prod code
        if c.is_prod:
            prod_commits_since_ledger += 1
            prod_loc_since_ledger += c.prod_added
            window_subjects_ledger.append(c.subject)

            prod_commits_since_ledger_or_rcpt += 1
            prod_loc_since_ledger_or_rcpt += c.prod_added
            window_subjects_lr.append(c.subject)

            prod_commits_since_kill += 1
            prod_loc_since_kill += c.prod_added
            window_subjects_kill.append(c.subject)

        if c.is_scoped_prod:
            scoped_commits_since_ledger += 1
            scoped_loc_since_ledger += c.scoped_prod_added
            window_subjects_scoped.append(c.subject)

        # Evaluate E1 & E2 (require an active ledger in repo)
        if ledger_exists and c.is_prod:
            s_same, fam, ids_same = tail_kill_streak(cur_rows, same_family=True)
            s_any, _, ids_any = tail_kill_streak(cur_rows, same_family=False)

            if s_same >= 2 and (prod_commits_since_kill >= 3 or prod_loc_since_kill >= 500):
                raw_fires["E1_same_family_or"].append({
                    "trigger": "E1_same_family_or",
                    "ts": c.ts,
                    "iso": c.iso,
                    "sha": c.sha[:9],
                    "subject": c.subject,
                    "prod_commits": prod_commits_since_kill,
                    "prod_loc": prod_loc_since_kill,
                    "window_subjects": list(window_subjects_kill[-12:]),
                    "detail": f"family={fam} streak={s_same} tail={ids_same}",
                })
            if s_same >= 2 and prod_commits_since_kill >= 3 and prod_loc_since_kill >= 500:
                raw_fires["E1_same_family_and"].append({
                    "trigger": "E1_same_family_and",
                    "ts": c.ts,
                    "iso": c.iso,
                    "sha": c.sha[:9],
                    "subject": c.subject,
                    "prod_commits": prod_commits_since_kill,
                    "prod_loc": prod_loc_since_kill,
                    "window_subjects": list(window_subjects_kill[-12:]),
                    "detail": f"family={fam} streak={s_same} tail={ids_same}",
                })
            if s_any >= 2 and (prod_commits_since_kill >= 3 or prod_loc_since_kill >= 500):
                raw_fires["E2_any_kill_or"].append({
                    "trigger": "E2_any_kill_or",
                    "ts": c.ts,
                    "iso": c.iso,
                    "sha": c.sha[:9],
                    "subject": c.subject,
                    "prod_commits": prod_commits_since_kill,
                    "prod_loc": prod_loc_since_kill,
                    "window_subjects": list(window_subjects_kill[-12:]),
                    "detail": f"streak={s_any} tail={ids_any}",
                })
            if s_any >= 2 and prod_commits_since_kill >= 3 and prod_loc_since_kill >= 500:
                raw_fires["E2_any_kill_and"].append({
                    "trigger": "E2_any_kill_and",
                    "ts": c.ts,
                    "iso": c.iso,
                    "sha": c.sha[:9],
                    "subject": c.subject,
                    "prod_commits": prod_commits_since_kill,
                    "prod_loc": prod_loc_since_kill,
                    "window_subjects": list(window_subjects_kill[-12:]),
                    "detail": f"streak={s_any} tail={ids_any}",
                })

        # Evaluate E3a / E3b (ledger-contract gated, or counterfactual if allow_no_ledger_e3)
        if (ledger_exists or allow_no_ledger_e3) and c.is_prod:
            if prod_commits_since_ledger >= 8 and prod_loc_since_ledger >= 3000:
                raw_fires["E3a_8c_3000loc"].append({
                    "trigger": "E3a_8c_3000loc",
                    "ts": c.ts,
                    "iso": c.iso,
                    "sha": c.sha[:9],
                    "subject": c.subject,
                    "prod_commits": prod_commits_since_ledger,
                    "prod_loc": prod_loc_since_ledger,
                    "window_subjects": list(window_subjects_ledger[-12:]),
                    "detail": f"{prod_commits_since_ledger}c/+{prod_loc_since_ledger}loc since ledger",
                })
            if prod_commits_since_ledger >= 10 and prod_loc_since_ledger >= 5000:
                raw_fires["E3b_10c_5000loc"].append({
                    "trigger": "E3b_10c_5000loc",
                    "ts": c.ts,
                    "iso": c.iso,
                    "sha": c.sha[:9],
                    "subject": c.subject,
                    "prod_commits": prod_commits_since_ledger,
                    "prod_loc": prod_loc_since_ledger,
                    "window_subjects": list(window_subjects_ledger[-12:]),
                    "detail": f"{prod_commits_since_ledger}c/+{prod_loc_since_ledger}loc since ledger",
                })
            if prod_commits_since_ledger_or_rcpt >= 8 and prod_loc_since_ledger_or_rcpt >= 3000:
                raw_fires["E3a_8c_3000loc_rcpt_reset"].append({
                    "trigger": "E3a_8c_3000loc_rcpt_reset",
                    "ts": c.ts,
                    "iso": c.iso,
                    "sha": c.sha[:9],
                    "subject": c.subject,
                    "prod_commits": prod_commits_since_ledger_or_rcpt,
                    "prod_loc": prod_loc_since_ledger_or_rcpt,
                    "window_subjects": list(window_subjects_lr[-12:]),
                    "detail": f"{prod_commits_since_ledger_or_rcpt}c/+{prod_loc_since_ledger_or_rcpt}loc since ledger/rcpt",
                })

        if ledger_exists and scope_prefixes and c.is_scoped_prod:
            if scoped_commits_since_ledger >= 8 and scoped_loc_since_ledger >= 3000:
                raw_fires["E3a_scoped_8c_3000loc"].append({
                    "trigger": "E3a_scoped_8c_3000loc",
                    "ts": c.ts,
                    "iso": c.iso,
                    "sha": c.sha[:9],
                    "subject": c.subject,
                    "prod_commits": scoped_commits_since_ledger,
                    "prod_loc": scoped_loc_since_ledger,
                    "window_subjects": list(window_subjects_scoped[-12:]),
                    "detail": f"scoped {scoped_commits_since_ledger}c/+{scoped_loc_since_ledger}loc",
                })

        # Evaluate E3c: ledger_rows_since_best_moved (fires on qualifying ledger commit with >=5 or >=8 rows since best moved)
        if ledger_exists and c.touches_ledger and rows_since_best_moved >= 5:
            raw_fires["E3c_rows_since_best_ge5"].append({
                "trigger": "E3c_rows_since_best_ge5",
                "ts": c.ts,
                "iso": c.iso,
                "sha": c.sha[:9],
                "subject": c.subject,
                "prod_commits": prod_commits_since_ledger,
                "prod_loc": prod_loc_since_ledger,
                "window_subjects": [c.subject],
                "detail": f"rows_since_best_moved={rows_since_best_moved} best={best_by_metric}",
            })
        if ledger_exists and c.touches_ledger and rows_since_best_moved_seeded >= 8:
            raw_fires["E3c_rows_since_best_seeded_ge8"].append({
                "trigger": "E3c_rows_since_best_seeded_ge8",
                "ts": c.ts,
                "iso": c.iso,
                "sha": c.sha[:9],
                "subject": c.subject,
                "prod_commits": prod_commits_since_ledger,
                "prod_loc": prod_loc_since_ledger,
                "window_subjects": [c.subject],
                "detail": f"rows_since_best_seeded={rows_since_best_moved_seeded} best={best_by_metric}",
            })

    trigger_names = [
        "E1_same_family_or",
        "E1_same_family_and",
        "E2_any_kill_or",
        "E2_any_kill_and",
        "E3a_8c_3000loc",
        "E3a_8c_3000loc_rcpt_reset",
        "E3a_scoped_8c_3000loc",
        "E3b_10c_5000loc",
        "E3c_rows_since_best_ge5",
        "E3c_rows_since_best_seeded_ge8",
    ]

    collapsed: dict[str, list[Episode]] = {
        name: collapse_episodes(raw_fires.get(name, []), cooldown_hours=cooldown_hours)
        for name in trigger_names
    }

    return {
        "repo": str(repo),
        "since": since,
        "ledger_rel": ledger_rel,
        "ledger_present": ledger_exists,
        "allow_no_ledger_e3": allow_no_ledger_e3,
        "total_commits": len(commits),
        "prod_commits": sum(1 for c in commits if c.is_prod),
        "active_days": n_active_days,
        "date_span": [active_days[0], active_days[-1]] if active_days else [],
        "ledger_commits_total": ledger_commit_count,
        "ledger_commits_qualifying": qualifying_ledger_commits,
        "ledger_commits_admin_noop": admin_ledger_commits,
        "diag_receipts_loaded": len(receipts),
        "comparable_metric_rows": comparable_metric_rows,
        "total_qualifying_rows_seen": total_qualifying_rows_seen,
        "cooldown_hours": cooldown_hours,
        "triggers": {
            name: {
                "raw_fires": len(raw_fires.get(name, [])),
                "episodes": len(eps),
                "episodes_per_active_day": round(len(eps) / n_active_days, 3),
                "infra_majority_episodes": sum(1 for e in eps if e.infra_fraction >= 0.5),
                "episode_list": [dataclasses.asdict(e) for e in eps],
            }
            for name, eps in collapsed.items()
        },
    }


def evaluate_steer_overlap(
    episodes: list[dict[str, Any]],
    steers: list[dict[str, str]],
    lead_window_hours: float = 12.0,
) -> dict[str, Any]:
    """Check how many known steers had an alert episode firing BEFORE them within `lead_window_hours`."""
    lead_s = int(lead_window_hours * 3600)
    matched: list[dict[str, Any]] = []
    missed: list[str] = []
    matched_episode_indices: set[int] = set()

    for steer in steers:
        steer_ts = parse_iso_ts(steer["ts_utc"])
        best_hit: tuple[int, int, dict[str, Any]] | None = None
        for idx, ep in enumerate(episodes):
            # Must fire at or before steer_ts within lead_window_hours (zero lookahead)
            lead = steer_ts - ep["first_ts"]
            if 0 <= lead <= lead_s:
                if best_hit is None or lead < best_hit[0]:
                    best_hit = (lead, idx, ep)
        if best_hit is not None:
            lead, idx, ep = best_hit
            matched_episode_indices.add(idx)
            matched.append({
                "steer_id": steer["id"],
                "steer_ts": steer["ts_utc"],
                "episode_first_iso": ep["first_iso"],
                "lead_min": round(lead / 60.0, 1),
                "detail": ep["detail"],
            })
        else:
            missed.append(steer["id"])

    unmatched_episodes = len(episodes) - len(matched_episode_indices)
    return {
        "steers_total": len(steers),
        "steers_caught": len(matched),
        "matched": matched,
        "missed": missed,
        "episodes_total": len(episodes),
        "episodes_matching_steer": len(matched_episode_indices),
        "episodes_outside_known_steers": unmatched_episodes,
    }


PROSPECTIVE_FREEZE_DATE = "2026-12-23"
E1_FROZEN_SPEC = {
    "freeze_date_utc": PROSPECTIVE_FREEZE_DATE,
    "min_consecutive_same_family_kills": 2,
    "min_prod_commits_after": 3,
    "min_prod_loc_after": 500,
    "cooldown_hours": 4.0,
    "target_review_window_days": 60,
}


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Historical zero-lookahead replay for evidence_debt triggers.")
    p.add_argument("--repo", required=True, help="Path to git repository")
    p.add_argument("--since", default="2026-11-25", help="Start date for git log (default: 2026-11-25)")
    p.add_argument("--prospective", action="store_true", help=f"Score only prospective commits since frozen date ({PROSPECTIVE_FREEZE_DATE})")
    p.add_argument("--ledger", default=None, help="Repo-relative path to ledger JSONL (e.g. bots/EXPERIMENTS.jsonl)")
    p.add_argument("--receipt-dir", default=None, help="Optional directory containing diag-receipt-*.json")
    p.add_argument("--scope-prefix", action="append", default=[], help="Optional prod path prefix for scoped E3 (repeatable)")
    p.add_argument("--cooldown-hours", type=float, default=4.0, help="Episode collapse cooldown in hours (default: 4.0)")
    p.add_argument("--allow-no-ledger-e3", action="store_true", help="Also run counterfactual E3 when repo has no ledger")
    p.add_argument("--json-out", default=None, help="Optional path to write full JSON results")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    since = PROSPECTIVE_FREEZE_DATE if args.prospective else args.since
    result = replay_repo(
        repo=Path(args.repo).resolve(),
        since=since,
        ledger_rel=args.ledger,
        receipt_dir=Path(args.receipt_dir).expanduser().resolve() if args.receipt_dir else None,
        scope_prefixes=tuple(args.scope_prefix),
        cooldown_hours=args.cooldown_hours,
        allow_no_ledger_e3=args.allow_no_ledger_e3,
    )
    if args.prospective:
        result["prospective_freeze"] = E1_FROZEN_SPEC
    text = json.dumps(result, indent=2)
    if args.json_out:
        Path(args.json_out).write_text(text + "\n", encoding="utf-8")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
