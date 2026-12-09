#!/usr/bin/env python3
"""userprompt-gate-digest: on a speed question in the arena repo, inject the landing-gate cost.

Gov-ID: hook:userprompt-gate-digest
goal: agents answered speed questions without the gate's cost in view
      (~/.cache/arena/findings/2026-12-01-harness-blindness/harness-blindness.md,
      "The smallest mechanism that would have surfaced it").
verifier: skills/tests/test_userprompt_gate_digest.py
blast_radius: shared (UserPromptSubmit for claude, codex, agy). Advisory, fail-open, local reads only.
"""
import json, os, re, statistics, subprocess, sys, time
from pathlib import Path

# The report's selection regex (scratch hb/um.py), the only copy.
SPEED_RE = re.compile(r'(slow|faster|speed|friction|bottleneck|time go|iterat|takes? (so )?long|taking (so )?long|days|wait|velocity|productiv|efficien|overhead|waste|holding|block|lag|10x|100x|pareto|why (is )?everything|time sink|minutes|hours|landing|ratchet|nextest|test)', re.I)
HARNESS_RE = re.compile(r'^\s*(<task-notification|<teammate-message|<system-reminder|<cross-session|This session is being continued|Stop hook feedback|\[Request interrupted|<command-)')
ARENA = Path(os.environ.get("GATE_DIGEST_REPO", "/Users/alien/Projects/arena"))
CACHE = Path(os.environ.get("GATE_DIGEST_CACHE", str(Path.home() / ".cache/arena")))
COUNTS = CACHE / "gate-digest-tests.json"
BASELINE_S = 28.0  # test step, 337 tests, 2026-10-24 (arena ad7e6566)
DAY = 86400
TEST_RE = re.compile(r'test\(=([^)]+)\)')
# Only the judge's checkout runs a fixed tree between a failure and its rerun; dev and lane
# trees change code between runs, so their reruns are fixes, not flakes.
JUDGE = "/.claude/worktrees/ratchet"


def gate_rows(now):
    """The judge's planned nextest legs of the last 7 days, plus all nextest rows, from cargo-timing.tsv.

    The Mac leg plans its own packages, so a --workspace filter would only see rare cold runs."""
    full, rows = [], []
    p = CACHE / "cargo-timing.tsv"
    with p.open(errors="replace") as fh:
        fh.seek(max(0, p.stat().st_size - 8_000_000))
        for line in fh:
            f = line.rstrip("\n").split("\t")
            if len(f) < 6 or "nextest run" not in f[5]:
                continue
            try:
                start, end, code = int(f[1]), int(f[2]), int(f[3])
            except ValueError:
                continue
            if start < now - 7 * DAY:
                continue
            host = "hetzner" if len(f) > 6 and f[6].startswith("hetzner") else "mac"
            rows.append((start, end, code, f[4], f[5], host))
    for r in rows:
        if (r[3].endswith(JUDGE) and "--no-fail-fast" in r[4] and "--no-run" not in r[4]
                and not TEST_RE.search(r[4]) and "--test all" not in r[4]):
            full.append(r)
    return full, rows


def wall_line(full):
    parts = []
    for host in ("mac", "hetzner"):
        w = [e - s for s, e, _, _, _, h in full if h == host]
        if w:
            med, mx = statistics.median(w), max(w)
            parts.append(f"{host.capitalize()} n={len(w)} median {med/60:.1f} min ({med/BASELINE_S:.0f}x) max {mx/60:.1f} min ({mx/BASELINE_S:.0f}x)")
        else:
            parts.append(f"{host.capitalize()} n=0")
    return "Gate (judge nextest legs, cargo-timing.tsv, 7 d): " + "; ".join(parts) + f"; baseline {BASELINE_S:.0f} s on 2026-10-24."


def _count_tests(rev):
    out = subprocess.run(["git", "-C", str(ARENA), "grep", "-c", "-F", "#[test]", rev, "--", "crates"],
                         capture_output=True, text=True, timeout=60).stdout
    return sum(int(l.rsplit(":", 1)[1]) for l in out.splitlines() if ":" in l)


def refresh_counts():
    """Slow path (~7 s), run detached: #[test] counts at main and at main 7 days ago."""
    def rev(*a):
        return subprocess.run(["git", "-C", str(ARENA), "rev-list", "-1", *a, "main"],
                              capture_output=True, text=True, timeout=10).stdout.strip()
    now_rev, old_rev = rev(), rev("--before=7 days ago")
    data = {"main": now_rev, "old": old_rev, "now_n": _count_tests(now_rev),
            "old_n": _count_tests(old_rev), "at": time.time()}
    tmp = COUNTS.with_suffix(".tmp")
    tmp.write_text(json.dumps(data))
    tmp.replace(COUNTS)


def test_counts(now):
    """Rust #[test] attributes at main vs 7 days ago, cached per main sha (judge nextest
    output is not persisted, so no logged test count exists; this is the report's proxy)."""
    head = ""
    try:
        ref = ARENA / ".git/refs/heads/main"
        head = ref.read_text().strip() if ref.is_file() else ""
    except OSError:
        pass
    data = {}
    try:
        data = json.loads(COUNTS.read_text())
    except (OSError, ValueError):
        pass
    if data.get("main") != head or now - data.get("at", 0) > DAY:
        if not (sys.argv[1:] == ["--refresh"]):
            subprocess.Popen([sys.executable, __file__, "--refresh"], stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    if not data:
        return "Tests: count refreshing (Rust #[test] at main vs 7 d ago); ask again in ~10 s."
    stale = "" if data.get("main") == head else ", cache from an older main"
    return (f"Tests: {data['now_n']} Rust #[test] attributes at main ({data['now_n'] - data['old_n']:+d} vs 7 d ago; "
            f"source: git grep, a proxy since judge nextest counts are not logged{stale}).")


def flake_line(now, rows):
    requeues = 0
    od = CACHE / "ratchet/land/outcomes"
    for p in od.glob("*.json"):
        try:
            if p.stat().st_mtime < now - 7 * DAY:
                continue
            if "requeue" in (json.loads(p.read_text()).get("reason") or ""):
                requeues += 1
        except (OSError, ValueError):
            continue
    reruns = {}
    last = {}
    fails = [r for r in rows if r[2] != 0 and not TEST_RE.search(r[4]) and r[3].endswith(JUDGE)]
    def after_failure(s, cwd):
        return any(f[3] == cwd and 0 <= s - f[1] <= 2 * 3600 for f in fails)
    # The judge also runs some single tests on every landing (TRAJECTORY_WITNESS); a name seen
    # without a preceding failure is routine, so its runs after failures are not reruns.
    routine = {TEST_RE.search(r[4]).group(1).split("::")[-1] for r in rows
               if TEST_RE.search(r[4]) and r[3].endswith(JUDGE) and not after_failure(r[0], r[3])}
    for s, e, code, cwd, cmd, h in rows:
        m = TEST_RE.search(cmd)
        if m and m.group(1).split("::")[-1] in routine:
            continue
        if code == 0 and m and cwd.endswith(JUDGE) and any(f[3] == cwd and 0 <= s - f[1] <= 2 * 3600 for f in fails):
            name = m.group(1).split("::")[-1]
            reruns[name] = reruns.get(name, 0) + 1
            last[name] = max(last.get(name, 0), s)
    top = ", ".join(f"{k} x{v} (last {time.strftime('%m-%d', time.localtime(last[k]))})"
                    for k, v in sorted(reruns.items(), key=lambda kv: -kv[1])[:4]) or "none"
    return f"Flaky (7 d): {requeues} landings requeued after a non-reproducing failure; single-test reruns passing after a failed run: {top}."


DIGEST = CACHE / "gate-digest.json"
STALE_S = 600


def write_digest():
    text = digest()
    tmp = DIGEST.with_suffix(".tmp")
    tmp.write_text(json.dumps({"at": time.time(), "text": text}))
    tmp.replace(DIGEST)
    return text


def cached_digest():
    """Serve the last digest (<10 min old: as is; older: as is plus a detached refresh) so the
    hook stays well under 300 ms; compute inline only when no cache exists."""
    try:
        data = json.loads(DIGEST.read_text())
    except (OSError, ValueError):
        return write_digest()
    if time.time() - data.get("at", 0) > STALE_S:
        subprocess.Popen([sys.executable, __file__, "--refresh"], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    return data["text"]


def digest(now=None):
    now = now or time.time()
    full, rows = gate_rows(now)
    return "\n".join([wall_line(full), test_counts(now), flake_line(now, rows)])


def _log_trigger(action, detail):
    """One hook-trigger-log row per fire. Fail open."""
    helper = Path(__file__).resolve().parent / "hook-trigger-log.sh"
    try:
        subprocess.run([str(helper), "gate-digest", action, detail[:120]],
                       timeout=1.0, capture_output=True, check=False)
    except (OSError, subprocess.SubprocessError):
        pass


def main():
    try:
        data = json.loads(sys.stdin.read() or "{}")
        prompt, cwd = data.get("prompt") or "", data.get("cwd") or os.getcwd()
        if HARNESS_RE.match(prompt) or not SPEED_RE.search(prompt):
            return
        c = os.path.realpath(cwd)
        if not (c == str(ARENA) or c.startswith(str(ARENA) + os.sep)):
            return
        if not (CACHE / "cargo-timing.tsv").is_file():
            return
        _log_trigger("remind", "speed prompt in arena")
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": cached_digest()}}))
    except Exception:
        return


if __name__ == "__main__":
    if sys.argv[1:] == ["--refresh"]:
        try:
            refresh_counts()
            write_digest()
        except Exception:
            pass
    else:
        main()
