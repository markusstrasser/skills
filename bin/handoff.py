#!/usr/bin/env python3
"""handoff — thin cross-harness handoff CLI over existing checkpoints + peer inbox.

Writes a structured handoff brief under `<repo>/.claude/handoff-<ts>-<to>.md`,
posts a compact structured pointer to the project's peer inbox via
`session-state-refresh.py`, and prints the exact ready-to-run launch/resume
command for the target harness (`agy`, `codex`, or `claude`).

No clipboard hacks, no new file-bus daemon — strictly extends the existing
peer-inbox + checkpoint layer.

Usage:
    handoff --to agy|codex|claude [--repo <path>] [--role <role>]
            [--summary "..."] [--file <path>] [--resume <id>] [--from <label>] [--json]
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shlex
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

UTC = timezone.utc
VALID_HARNESSES = ("agy", "codex", "claude")
ATTACHED_MAX_CHARS = 4000


def _load_ssr_module():
    ssr_path = Path(__file__).resolve().parents[1] / "hooks" / "session-state-refresh.py"
    spec = importlib.util.spec_from_file_location("session_state_refresh_handoff", ssr_path)
    if not spec or not spec.loader:
        raise RuntimeError(f"cannot load session-state-refresh.py from {ssr_path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _git_snapshot(repo: Path) -> dict[str, Any]:
    """Collect lightweight git state for the handoff brief (fail-open on non-git dirs)."""
    snap: dict[str, Any] = {
        "is_git": False,
        "toplevel": str(repo),
        "branch": "",
        "head": "",
        "subject": "",
        "dirty_count": 0,
    }
    try:
        top = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
        if top.returncode != 0 or not top.stdout.strip():
            return snap
        snap["is_git"] = True
        snap["toplevel"] = str(Path(top.stdout.strip()).resolve())

        br = subprocess.run(
            ["git", "-C", snap["toplevel"], "rev-parse", "--abbrev-ref", "HEAD"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
        if br.returncode == 0:
            snap["branch"] = br.stdout.strip()

        log = subprocess.run(
            ["git", "-C", snap["toplevel"], "log", "-1", "--format=%h%x1f%s"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
        if log.returncode == 0 and "\x1f" in log.stdout:
            sha, subj = log.stdout.strip().split("\x1f", 1)
            snap["head"] = sha
            snap["subject"] = subj[:140]

        st = subprocess.run(
            ["git", "-C", snap["toplevel"], "status", "--porcelain"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
        if st.returncode == 0:
            snap["dirty_count"] = sum(1 for ln in st.stdout.splitlines() if ln.strip())
    except (OSError, subprocess.SubprocessError):
        pass
    return snap


def _default_sender() -> str:
    for env_key in (
        "ANTIGRAVITY_CONVERSATION_ID",
        "CLAUDE_CODE_SESSION_ID",
        "CLAUDE_SESSION_ID",
        "CODEX_THREAD_ID",
    ):
        val = os.environ.get(env_key, "").strip()
        if val:
            return _load_ssr_module().short_id(val)
    return "unknown-agent"


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp_path, path)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _unique_handoff_path(repo: Path, to_harness: str, now_utc: datetime) -> Path:
    stamp = now_utc.strftime("%Y%m%d-%H%M%S")
    base_dir = repo / ".claude"
    cand = base_dir / f"handoff-{stamp}-{to_harness}.md"
    if not cand.exists():
        return cand
    for idx in range(1, 100):
        alt = base_dir / f"handoff-{stamp}-{idx}-{to_harness}.md"
        if not alt.exists():
            return alt
    return base_dir / f"handoff-{stamp}-{os.getpid()}-{to_harness}.md"


def build_launch_command(
    *,
    to_harness: str,
    repo: Path,
    handoff_path: Path,
    role: str = "",
    resume_id: str = "",
) -> str:
    """Build exact ready-to-run shell command for the target harness (no clipboard hacks)."""
    try:
        rel_ref = str(handoff_path.relative_to(repo))
    except ValueError:
        rel_ref = str(handoff_path)
    role_clause = f" as {role}" if role else ""
    prompt = f"Read {rel_ref} and continue{role_clause}. Verify repo is {repo.name} before editing."
    q_repo = shlex.quote(str(repo))
    q_prompt = shlex.quote(prompt)
    q_resume = shlex.quote(resume_id) if resume_id else ""

    if to_harness == "agy":
        if resume_id:
            return f"cd {q_repo} && agy -r {q_resume} -i {q_prompt}"
        return f"cd {q_repo} && agy -i {q_prompt}"
    if to_harness == "codex":
        if resume_id:
            return f"cd {q_repo} && codex resume {q_resume} {q_prompt}"
        return f"cd {q_repo} && codex {q_prompt}"
    if to_harness == "claude":
        if resume_id:
            return f"cd {q_repo} && claude --resume {q_resume} {q_prompt}"
        return f"cd {q_repo} && claude {q_prompt}"
    raise ValueError(f"unsupported target harness: {to_harness!r}")


def create_handoff(
    *,
    to_harness: str,
    repo: Path | str | None = None,
    role: str = "",
    summary: str = "",
    attached_file: Path | str | None = None,
    sender: str = "",
    resume_id: str = "",
    post_inbox: bool = True,
    now: datetime | None = None,
) -> dict[str, Any]:
    if to_harness not in VALID_HARNESSES:
        raise ValueError(f"--to must be one of {', '.join(VALID_HARNESSES)} (got {to_harness!r})")

    repo_raw = Path(repo).expanduser() if repo else Path(os.getcwd())
    if not repo_raw.is_dir():
        raise FileNotFoundError(f"repo directory does not exist: {repo_raw}")
    repo_resolved = repo_raw.resolve()
    snap = _git_snapshot(repo_resolved)
    target_repo = Path(snap["toplevel"]) if snap["is_git"] else repo_resolved

    attached_path: Path | None = None
    attached_excerpt = ""
    attached_truncated = False
    if attached_file:
        ap = Path(attached_file).expanduser()
        if not ap.is_absolute():
            # Resolve relative to cwd first, then target_repo.
            cand = (Path(os.getcwd()) / ap).resolve()
            ap = cand if cand.is_file() else (target_repo / ap).resolve()
        else:
            ap = ap.resolve()
        if not ap.is_file():
            raise FileNotFoundError(f"attached file not found: {attached_file}")
        attached_path = ap
        raw_text = ap.read_text(encoding="utf-8", errors="replace")
        if len(raw_text) > ATTACHED_MAX_CHARS:
            attached_excerpt = raw_text[:ATTACHED_MAX_CHARS].rstrip()
            attached_truncated = True
        else:
            attached_excerpt = raw_text.rstrip()

    now_utc = (now or datetime.now(UTC)).astimezone(UTC)
    ssr = _load_ssr_module()
    _, project = ssr._repo_root_and_project(str(target_repo))
    eff_sender = sender.strip() or _default_sender()
    eff_role = role.strip().lower()
    eff_summary = summary.strip() or "(no summary provided — inspect attached context and repo state)"

    mission_path = target_repo / ".claude" / "mission-state.md"
    handoff_path = _unique_handoff_path(target_repo, to_harness, now_utc)
    launch_cmd = build_launch_command(
        to_harness=to_harness,
        repo=target_repo,
        handoff_path=handoff_path,
        role=eff_role,
        resume_id=resume_id.strip(),
    )

    lines = [
        f"# Handoff → {to_harness}" + (f" ({eff_role})" if eff_role else ""),
        "",
        f"- **Created (UTC):** {now_utc.strftime('%Y-%m-%dT%H:%M:%SZ')}",
        f"- **From:** `{eff_sender}`",
        f"- **Target harness:** `{to_harness}`",
        f"- **Target repo:** `{target_repo}` (project `{project}`)",
    ]
    if eff_role:
        lines.append(f"- **Requested role:** `{eff_role}`")
    if snap["is_git"]:
        head_desc = f"`{snap['head']}` {snap['subject']}" if snap["head"] else "(no commits)"
        lines.append(
            f"- **Git state:** branch `{snap['branch'] or '?'}`, HEAD {head_desc}, dirty={snap['dirty_count']}"
        )
    if mission_path.is_file():
        lines.append(f"- **Mission state:** `{mission_path}`")
    if attached_path is not None:
        lines.append(f"- **Attached file:** `{attached_path}`")

    lines.extend([
        "",
        "## Summary",
        "",
        eff_summary,
        "",
    ])

    if attached_path is not None:
        lines.extend([
            "## Attached Context",
            "",
            f"Source: `{attached_path}`" + (" (truncated to 4000 chars)" if attached_truncated else ""),
            "",
            "```",
            attached_excerpt,
            "```",
            "",
        ])

    lines.extend([
        "## Receiving Checklist",
        "",
        f"1. Confirm working directory is `{target_repo}` (`{project}`) before editing.",
        "2. Check `PEER INBOX` / `ACTIVE PEERS` injected at startup to avoid coordinator collisions.",
        "3. Continue work directly without re-asking for already-authorized steps.",
        "",
    ])

    _atomic_write_text(handoff_path, "\n".join(lines))

    inbox_path: Path | None = None
    if post_inbox:
        try:
            rel_handoff = str(handoff_path.relative_to(target_repo))
        except ValueError:
            rel_handoff = str(handoff_path)
        role_note = f" role={eff_role}" if eff_role else ""
        compact_summary = " ".join(eff_summary.split())[:240]
        inbox_msg = f"Handoff -> {to_harness}{role_note} ({rel_handoff}): {compact_summary}"
        inbox_path = ssr.post_inbox_message(
            str(target_repo),
            inbox_msg,
            to="broadcast",
            sender=eff_sender,
            kind="handoff",
            target_repo=project,
            role=eff_role,
            handoff_file=str(handoff_path),
        )

    return {
        "to": to_harness,
        "from": eff_sender,
        "role": eff_role,
        "project": project,
        "target_repo": str(target_repo),
        "handoff_file": str(handoff_path),
        "inbox_file": str(inbox_path) if inbox_path else None,
        "command": launch_cmd,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Write a structured handoff brief, post to peer inbox, and print launch command."
    )
    ap.add_argument("--to", required=True, choices=VALID_HARNESSES, help="Target harness.")
    ap.add_argument("--repo", default="", help="Target repository path (default: current directory).")
    ap.add_argument("--role", default="", help="Target role (e.g. coordinator, builder, reviewer, worker).")
    ap.add_argument("--summary", default="", help="Concise handoff summary.")
    ap.add_argument("--file", dest="attached_file", default="", help="Optional context/plan file to reference & excerpt.")
    ap.add_argument("--from", dest="sender", default="", help="Sender label (default: session id prefix).")
    ap.add_argument("--resume", default="", help="Optional target conversation/session ID to resume.")
    ap.add_argument("--no-inbox", action="store_true", help="Skip posting pointer to project peer inbox.")
    ap.add_argument("--json", action="store_true", help="Emit JSON result.")
    args = ap.parse_args(argv)

    try:
        res = create_handoff(
            to_harness=args.to,
            repo=args.repo or None,
            role=args.role,
            summary=args.summary,
            attached_file=args.attached_file or None,
            sender=args.sender,
            resume_id=args.resume,
            post_inbox=not args.no_inbox,
        )
    except (FileNotFoundError, ValueError, OSError) as exc:
        print(f"handoff error: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(res, indent=2))
    else:
        print(f"Handoff brief: {res['handoff_file']}")
        if res["inbox_file"]:
            print(f"Peer inbox:    {res['inbox_file']}")
        print(f"Run next:\n  {res['command']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
