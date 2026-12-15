#!/usr/bin/env python3
"""sync_global_rules.py — single-source global rules generator for Claude Code, agy, and Codex.

Canonical source of truth:
  - ~/.claude/CLAUDE.md
  - ~/.claude/rules/*.md (all rules except explicit Claude-only exclusions)

Generated targets (deterministic, drift-checked with `--check`):
  1. ~/.gemini/config/plugins/claude-rules/rules/AGENTS.md
     (canonical non-Claude-only rules + agy-specific Claude project/checkpoint interop)
  2. ~/.gemini/config/plugins/claude-rules/plugin.json
     (ensures `"version"` is present so `agy plugin validate --strict` passes)
  3. ~/.codex/AGENTS.md
     (regular generated file combining ~/.claude/CLAUDE.md + canonical non-Claude-only
      rules; atomically replaces any symlink without mutating ~/.claude/CLAUDE.md)

Also provides `--emit-agy-worker-context` for `agy` SessionStart: top-level `agy`
already loads `plugins/claude-rules/rules/AGENTS.md` into `<user_rules>`, whereas
`agy` swarm workers (`ANTIGRAVITY_ROOT_CONVERSATION_ID != ANTIGRAVITY_CONVERSATION_ID`)
do not receive user plugin rules. This flag emits the synced rules ONLY for swarm
workers so top-level sessions pay zero duplication.

Usage:
  uv run --no-project python3 scripts/sync_global_rules.py
  uv run --no-project python3 scripts/sync_global_rules.py --check
  python3 scripts/sync_global_rules.py --emit-agy-worker-context
"""
# Gov-ID: tool:sync_global_rules
# goal: keep global rules single-sourced across Claude Code, agy, and Codex with zero drift
# verifier: scripts/tests/test_sync_global_rules.py
# blast_radius: shared
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

CLAUDE_ONLY_RULES: frozenset[str] = frozenset({
    "research-tool-gotchas.md",
})

CLAUDE_MD_MAX_BYTES = 12_288       # 12 KiB governance budget for ~/.claude/CLAUDE.md (9,190 B measured 2026-12-15)
GLOBAL_ALWAYS_MAX_BYTES = 16_384   # 16 KiB governance budget for stripped canonical CLAUDE.md + always-loaded rules/*.md
AGY_RULES_CAP_BYTES = 16_384       # 16 KiB governance budget for synced agy rules/AGENTS.md (10,156 B measured 2026-12-15)
CODEX_AGENTS_CAP_BYTES = 24_576    # 24 KiB governance budget for synced ~/.codex/AGENTS.md (18,477 B measured 2026-12-15)
AGY_RULE_MAX_BYTES = 24_000        # hard agy per-file platform cap
CODEX_DOC_MAX_BYTES = 32_768       # hard Codex 32 KiB doc cap
PLUGIN_VERSION = "1.0.0"

AGY_INTEROP_SECTION = """\
## Claude Project & Checkpoint Interop (`agy`)

- `agy` only auto-loads `AGENTS.md`/`GEMINI.md`; when `SessionStart` surfaces `<repo>/CLAUDE.md` or `<repo>/.claude/rules/*.md`, read them before editing.
- On continuation or cross-agent handoff, read the surfaced `.claude/checkpoint*.md` (respecting its `<!-- session: ... -->` owner stamp and held-out prohibitions) and verify claimed commits against `git log` before trusting them.
- `agy` has no `PreCompact` hook: when pausing long/unfinished work or handing off to Claude Code, write `<repo>/.claude/checkpoint-<convId[:8]>.md` stamped `<!-- session: <conversationId> -->` (never overwrite `.claude/current-session-id` or peer files). Delete **only your own** `checkpoint-<convId[:8]>.md` once its tasks finish — never delete another session's checkpoint or curated `.claude/checkpoint.md`."""

_FRONTMATTER_RE = re.compile(r"\A---\r?\n(.*?)\r?\n---\r?\n*", re.DOTALL)
_HEADING_RE = re.compile(r"^(#{1,5})(\s+.*)$")
_FENCE_RE = re.compile(r"^[ \t]{0,3}(`{3,}|~{3,})")


def _strip_html_comments(text: str) -> str:
    """Strip HTML `<!-- ... -->` comments ONLY outside fenced code blocks and inline backticks.

    Applied strictly to canonical source inputs (CLAUDE.md and rule bodies), never to
    generated headers or AGY_INTEROP_SECTION, so literal backticked `` `<!-- session: ... -->` ``
    stamps and fenced examples survive intact.
    """
    out: list[str] = []
    i = 0
    n = len(text)
    in_fence = False
    fence_char = ""
    fence_len = 0
    inline_ticks = 0

    while i < n:
        at_line_start = i == 0 or text[i - 1] == "\n"
        if at_line_start and inline_ticks == 0:
            line_end = text.find("\n", i)
            line = text[i:] if line_end == -1 else text[i:line_end]
            fm = _FENCE_RE.match(line)
            if fm:
                marker = fm.group(1)
                if not in_fence:
                    in_fence = True
                    fence_char = marker[0]
                    fence_len = len(marker)
                elif marker[0] == fence_char and len(marker) >= fence_len and not line[fm.end() :].strip():
                    in_fence = False
                    fence_char = ""
                    fence_len = 0
                seg_end = n if line_end == -1 else line_end + 1
                out.append(text[i:seg_end])
                i = seg_end
                continue

        if in_fence:
            line_end = text.find("\n", i)
            seg_end = n if line_end == -1 else line_end + 1
            out.append(text[i:seg_end])
            i = seg_end
            continue

        ch = text[i]
        if ch == "`":
            j = i
            while j < n and text[j] == "`":
                j += 1
            run = j - i
            if inline_ticks == 0:
                inline_ticks = run
            elif run == inline_ticks:
                inline_ticks = 0
            out.append(text[i:j])
            i = j
            continue

        if inline_ticks == 0 and text.startswith("<!--", i):
            end = text.find("-->", i + 4)
            if end != -1:
                i = end + 3
                continue

        out.append(ch)
        i += 1

    cleaned = "".join(out)
    cleaned = re.sub(r"[ \t]+\n", "\n", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


@dataclass(frozen=True)
class SyncPaths:
    claude_md: Path
    claude_rules_dir: Path
    agy_plugin_dir: Path
    codex_agents: Path

    @classmethod
    def default(cls, home: Path | None = None) -> SyncPaths:
        root = home if home is not None else Path.home()
        return cls(
            claude_md=root / ".claude" / "CLAUDE.md",
            claude_rules_dir=root / ".claude" / "rules",
            agy_plugin_dir=root / ".gemini" / "config" / "plugins" / "claude-rules",
            codex_agents=root / ".codex" / "AGENTS.md",
        )

    @property
    def agy_rules_md(self) -> Path:
        return self.agy_plugin_dir / "rules" / "AGENTS.md"

    @property
    def agy_plugin_json(self) -> Path:
        return self.agy_plugin_dir / "plugin.json"


@dataclass
class TargetStatus:
    name: str
    path: Path
    in_sync: bool
    action: str
    size_bytes: int
    detail: str = ""


@dataclass(frozen=True)
class ByteCapStatus:
    name: str
    path: Path
    size_bytes: int
    max_bytes: int

    @property
    def ok(self) -> bool:
        return self.size_bytes <= self.max_bytes

    @property
    def over_by(self) -> int:
        return max(0, self.size_bytes - self.max_bytes)


def _parse_frontmatter(text: str) -> tuple[list[str], str]:
    """Strip leading YAML frontmatter and extract any `paths:` glob list."""
    m = _FRONTMATTER_RE.match(text)
    if not m:
        return [], text.strip()
    fm = m.group(1)
    body = text[m.end() :].strip()
    paths: list[str] = []
    in_paths = False
    for raw in fm.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("paths:"):
            in_paths = True
            rest = line.split(":", 1)[1].strip()
            if rest.startswith("[") and rest.endswith("]"):
                for item in rest[1:-1].split(","):
                    cleaned = item.strip().strip("\"'")
                    if cleaned:
                        paths.append(cleaned)
                in_paths = False
            continue
        if in_paths:
            if line.startswith("-"):
                cleaned = line[1:].strip().strip("\"'")
                if cleaned:
                    paths.append(cleaned)
            else:
                in_paths = False
    return paths, body


def _demote_headings(body: str, filename: str) -> str:
    """Shift Markdown headings down one level and tag the top heading with its source file."""
    out_lines: list[str] = []
    in_fence = False
    tagged_first = False
    for line in body.splitlines():
        stripped = line.lstrip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            in_fence = not in_fence
            out_lines.append(line)
            continue
        if not in_fence:
            hm = _HEADING_RE.match(line)
            if hm:
                hashes, rest = hm.group(1), hm.group(2)
                new_hashes = "#" * min(len(hashes) + 1, 6)
                if len(hashes) == 1 and not tagged_first:
                    out_lines.append(f"{new_hashes}{rest} (`~/.claude/rules/{filename}`)")
                    tagged_first = True
                    continue
                out_lines.append(f"{new_hashes}{rest}")
                continue
        out_lines.append(line)
    if not tagged_first:
        out_lines.insert(0, f"## `{filename}` (`~/.claude/rules/{filename}`)")
    return "\n".join(out_lines)


def collect_canonical_rules(
    rules_dir: Path,
    *,
    excluded: frozenset[str] = CLAUDE_ONLY_RULES,
) -> list[tuple[str, list[str], str]]:
    """Return sorted list of `(filename, path_scopes, body_without_frontmatter)`."""
    if not rules_dir.is_dir():
        raise FileNotFoundError(f"Canonical rules directory missing: {rules_dir}")
    collected: list[tuple[str, list[str], str]] = []
    for path in sorted(rules_dir.glob("*.md")):
        if not path.is_file() or path.name in excluded:
            continue
        raw = path.read_text(encoding="utf-8")
        scopes, body = _parse_frontmatter(raw)
        body = _strip_html_comments(body)
        if body:
            collected.append((path.name, scopes, body))
    if not collected:
        raise ValueError(f"No non-excluded global rule files found in {rules_dir}")
    return collected


def _render_rule_sections(rules: list[tuple[str, list[str], str]]) -> str:
    always_rules = [(f, s, b) for f, s, b in rules if not s]
    scoped_rules = [(f, s, b) for f, s, b in rules if s]
    sections: list[str] = []
    for filename, _scopes, body in always_rules:
        sections.append(_demote_headings(body, filename).strip())
    if scoped_rules:
        pointer_lines = ["## Path-Scoped Rules (read on demand)", ""]
        for filename, scopes, _body in scoped_rules:
            globs = ", ".join(f"`{s}`" for s in scopes)
            pointer_lines.append(f"- `~/.claude/rules/{filename}` ({globs})")
        sections.append("\n".join(pointer_lines))
    return "\n\n".join(sections)


def _render_agy_rules_text(rules: list[tuple[str, list[str], str]]) -> str:
    excluded_list = ", ".join(f"`{n}`" for n in sorted(CLAUDE_ONLY_RULES)) or "none"
    header = (
        "<!-- GENERATED by skills/hooks/sync_global_rules.py — DO NOT EDIT BY HAND. -->\n"
        "<!-- Source of truth: ~/.claude/rules/*.md -->\n\n"
        "# Global Rules (`agy`, synced from `~/.claude/rules/`)\n\n"
        "Non-redundant global rules loaded alongside `~/.gemini/AGENTS.md` (`~/.claude/CLAUDE.md`). "
        f"Claude-only rules ({excluded_list}) are excluded.\n\n"
    )
    body = _render_rule_sections(rules)
    return header + body + "\n\n" + AGY_INTEROP_SECTION.strip() + "\n"


def render_agy_rules_md(rules: list[tuple[str, list[str], str]]) -> str:
    text = _render_agy_rules_text(rules)
    size = len(text.encode("utf-8"))
    if size > AGY_RULE_MAX_BYTES:
        raise ValueError(
            f"Generated agy rules/AGENTS.md is {size} bytes (> {AGY_RULE_MAX_BYTES}-byte agy per-file cap)"
        )
    return text


def render_agy_plugin_json(existing_path: Path | None = None) -> str:
    data: dict[str, object] = {}
    if existing_path is not None and existing_path.is_file():
        try:
            loaded = json.loads(existing_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
        except (OSError, ValueError):
            data = {}
    out: dict[str, object] = {
        "name": str(data.get("name") or "claude-rules"),
        "version": str(data.get("version") or PLUGIN_VERSION),
        "author": str(data.get("author") or "Markus (generated from ~/.claude/rules)"),
    }
    for k, v in data.items():
        if k not in out:
            out[k] = v
    return json.dumps(out, indent=2) + "\n"


def _render_codex_agents_text(claude_md_text: str, rules: list[tuple[str, list[str], str]]) -> str:
    excluded_list = ", ".join(f"`{n}`" for n in sorted(CLAUDE_ONLY_RULES)) or "none"
    header = (
        "<!-- GENERATED by skills/hooks/sync_global_rules.py — DO NOT EDIT BY HAND. -->\n"
        "<!-- Source of truth: ~/.claude/CLAUDE.md + ~/.claude/rules/*.md -->\n\n"
    )
    divider = (
        "\n\n---\n\n"
        "# Additional Global Rules (synced from `~/.claude/rules/`)\n\n"
        f"Canonical non-Claude-only rules from `~/.claude/rules/*.md` (excluded: {excluded_list}).\n\n"
    )
    stripped_claude = _strip_html_comments(claude_md_text)
    return header + stripped_claude + divider + _render_rule_sections(rules) + "\n"


def render_codex_agents_md(claude_md_text: str, rules: list[tuple[str, list[str], str]]) -> str:
    text = _render_codex_agents_text(claude_md_text, rules)
    size = len(text.encode("utf-8"))
    if size > CODEX_DOC_MAX_BYTES:
        raise ValueError(
            f"Generated ~/.codex/AGENTS.md is {size} bytes (> {CODEX_DOC_MAX_BYTES}-byte Codex cap)"
        )
    return text


def _write_regular_file_atomic(dest: Path, content: str) -> None:
    """Write `content` as a regular file, replacing any existing symlink WITHOUT following it."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.parent / f".{dest.name}.{os.getpid()}.tmp"
    try:
        tmp.write_text(content, encoding="utf-8")
        # os.replace atomically replaces a symlink itself (never writes through it to its target).
        os.replace(tmp, dest)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise


def _reconcile_file(name: str, dest: Path, desired: str, *, check: bool) -> TargetStatus:
    size = len(desired.encode("utf-8"))
    is_sym = dest.is_symlink()
    current = ""
    if not is_sym and dest.is_file():
        try:
            current = dest.read_text(encoding="utf-8")
        except OSError:
            current = ""
    if not is_sym and current == desired:
        return TargetStatus(name=name, path=dest, in_sync=True, action="in sync", size_bytes=size)
    reason = "symlink -> regular generated file" if is_sym else ("missing" if not dest.exists() else "content drifted")
    if check:
        return TargetStatus(name=name, path=dest, in_sync=False, action="WOULD UPDATE", size_bytes=size, detail=reason)
    _write_regular_file_atomic(dest, desired)
    return TargetStatus(name=name, path=dest, in_sync=True, action="updated", size_bytes=size, detail=reason)


def check_byte_caps(
    paths: SyncPaths | None = None,
    *,
    claude_md_cap: int = CLAUDE_MD_MAX_BYTES,
    global_always_cap: int = GLOBAL_ALWAYS_MAX_BYTES,
    agy_rules_cap: int = AGY_RULES_CAP_BYTES,
    codex_agents_cap: int = CODEX_AGENTS_CAP_BYTES,
) -> list[ByteCapStatus]:
    """Measure global instruction byte sizes against governance budgets."""
    p = paths if paths is not None else SyncPaths.default()
    if not p.claude_md.is_file():
        raise FileNotFoundError(f"Canonical CLAUDE.md missing: {p.claude_md}")
    claude_md_text = p.claude_md.read_text(encoding="utf-8")
    stripped_claude = _strip_html_comments(claude_md_text)
    rules = collect_canonical_rules(p.claude_rules_dir)
    always_bytes = len(stripped_claude.encode("utf-8")) + sum(
        len(b.encode("utf-8")) for _, scopes, b in rules if not scopes
    )
    agy_text = _render_agy_rules_text(rules)
    codex_text = _render_codex_agents_text(claude_md_text, rules)
    return [
        ByteCapStatus(
            name="claude:~/.claude/CLAUDE.md",
            path=p.claude_md,
            size_bytes=len(stripped_claude.encode("utf-8")),
            max_bytes=claude_md_cap,
        ),
        ByteCapStatus(
            name="claude:always-loaded",
            path=p.claude_rules_dir,
            size_bytes=always_bytes,
            max_bytes=global_always_cap,
        ),
        ByteCapStatus(
            name="agy:claude-rules/rules/AGENTS.md",
            path=p.agy_rules_md,
            size_bytes=len(agy_text.encode("utf-8")),
            max_bytes=agy_rules_cap,
        ),
        ByteCapStatus(
            name="codex:~/.codex/AGENTS.md",
            path=p.codex_agents,
            size_bytes=len(codex_text.encode("utf-8")),
            max_bytes=codex_agents_cap,
        ),
    ]


def sync_all(paths: SyncPaths | None = None, *, check: bool = False) -> list[TargetStatus]:
    p = paths if paths is not None else SyncPaths.default()
    if not p.claude_md.is_file():
        raise FileNotFoundError(f"Canonical CLAUDE.md missing: {p.claude_md}")
    claude_md_text = p.claude_md.read_text(encoding="utf-8")
    rules = collect_canonical_rules(p.claude_rules_dir)

    agy_md = render_agy_rules_md(rules)
    agy_plugin = render_agy_plugin_json(p.agy_plugin_json)
    codex_md = render_codex_agents_md(claude_md_text, rules)

    return [
        _reconcile_file("agy:claude-rules/rules/AGENTS.md", p.agy_rules_md, agy_md, check=check),
        _reconcile_file("agy:claude-rules/plugin.json", p.agy_plugin_json, agy_plugin, check=check),
        _reconcile_file("codex:~/.codex/AGENTS.md", p.codex_agents, codex_md, check=check),
    ]


def emit_agy_worker_context(
    *,
    env: dict[str, str] | None = None,
    agy_rules_md: Path | None = None,
) -> dict[str, object]:
    """Emit synced global rules on SessionStart ONLY for agy swarm workers.

    Top-level agy already injects ~/.gemini/config/plugins/claude-rules/rules/AGENTS.md
    via <user_rules>; agy swarm workers omit user plugin rules and set
    ANTIGRAVITY_ROOT_CONVERSATION_ID != ANTIGRAVITY_CONVERSATION_ID.
    """
    e = env if env is not None else dict(os.environ)
    root_cid = (e.get("ANTIGRAVITY_ROOT_CONVERSATION_ID") or "").strip()
    cid = (e.get("ANTIGRAVITY_CONVERSATION_ID") or "").strip()
    if not root_cid or root_cid == cid:
        return {}
    rules_path = agy_rules_md if agy_rules_md is not None else SyncPaths.default().agy_rules_md
    if not rules_path.is_file():
        return {}
    try:
        text = rules_path.read_text(encoding="utf-8").strip()
    except OSError:
        return {}
    if not text:
        return {}
    return {
        "hookSpecificOutput": {
            "hookEventName": "SessionStart",
            "additionalContext": text,
        }
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Sync canonical ~/.claude/rules/*.md into agy claude-rules plugin and ~/.codex/AGENTS.md."
    )
    ap.add_argument("--check", action="store_true", help="Exit 1 if any target is missing or drifted; write nothing.")
    ap.add_argument(
        "--emit-agy-worker-context",
        action="store_true",
        help="SessionStart hook helper: emit synced global rules JSON only inside agy swarm workers.",
    )
    ap.add_argument("--claude-md", type=Path, help="Override canonical CLAUDE.md path.")
    ap.add_argument("--claude-rules-dir", type=Path, help="Override canonical ~/.claude/rules directory.")
    ap.add_argument("--agy-plugin-dir", type=Path, help="Override agy claude-rules plugin directory.")
    ap.add_argument("--codex-agents", type=Path, help="Override ~/.codex/AGENTS.md output path.")
    args = ap.parse_args(argv)

    if args.emit_agy_worker_context:
        try:
            # Consume stdin gracefully so hook pipelines never SIGPIPE.
            if not sys.stdin.isatty():
                sys.stdin.read()
        except OSError:
            pass
        try:
            rules_path = (args.agy_plugin_dir / "rules" / "AGENTS.md") if args.agy_plugin_dir else None
            out = emit_agy_worker_context(agy_rules_md=rules_path)
        except Exception:  # noqa: BLE001 — fail-open SessionStart hook boundary
            out = {}
        print(json.dumps(out))
        return 0

    defaults = SyncPaths.default()
    paths = SyncPaths(
        claude_md=args.claude_md or defaults.claude_md,
        claude_rules_dir=args.claude_rules_dir or defaults.claude_rules_dir,
        agy_plugin_dir=args.agy_plugin_dir or defaults.agy_plugin_dir,
        codex_agents=args.codex_agents or defaults.codex_agents,
    )
    try:
        statuses = sync_all(paths, check=args.check)
    except ValueError as exc:
        print(f"BYTE-CAP EXCEEDED: {exc}", file=sys.stderr)
        return 1
    drifted = 0
    for st in statuses:
        suffix = f" ({st.detail})" if st.detail else ""
        print(f"  {st.name:36s} {st.action:12s} {st.size_bytes:6d} B{suffix}")
        if not st.in_sync:
            drifted += 1
    cap_statuses = check_byte_caps(paths)
    over_cap: list[ByteCapStatus] = []
    for cap in cap_statuses:
        pct = (cap.size_bytes / cap.max_bytes * 100.0) if cap.max_bytes else 100.0
        verdict = "OK" if cap.ok else f"OVER (+{cap.over_by} B)"
        print(f"  budget {cap.name:32s} {cap.size_bytes:6d} / {cap.max_bytes:6d} B ({pct:5.1f}%)  {verdict}")
        if not cap.ok:
            over_cap.append(cap)
    failed = False
    if args.check and drifted:
        print(f"DRIFT: {drifted} global-rules target(s) out of sync — run scripts/sync_global_rules.py", file=sys.stderr)
        failed = True
    if over_cap:
        summary = ", ".join(f"{c.name} {c.size_bytes} B > {c.max_bytes} B (+{c.over_by} B)" for c in over_cap)
        if args.check:
            print(f"BYTE-CAP EXCEEDED: {summary}", file=sys.stderr)
            failed = True
        else:
            print(f"WARN: BYTE-CAP EXCEEDED: {summary}", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
