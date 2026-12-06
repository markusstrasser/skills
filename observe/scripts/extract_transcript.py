#!/usr/bin/env python3
"""Extract and compress Claude Code session transcripts for analysis.

Reads JSONL transcript files from ~/.claude/projects/, strips thinking blocks
and base64/binary content, outputs compressed markdown summaries suitable for
LLM analysis (~10-50KB per session instead of 5-50MB raw).

--full mode: Higher-fidelity extraction for session-analyst dispatch to Gemini.
Raises truncation limits, preserves tool call args for key tools, keeps tool
results for failures, and preserves user correction sequences verbatim.
Paper evidence: raw traces >> summaries (+15pp, Lee et al. 2026 arXiv:2603.28052).

Usage:
    python extract_transcript.py <project> [--sessions N] [--output FILE] [--full]

Examples:
    python extract_transcript.py intel                    # Last 5 sessions
    python extract_transcript.py selve --sessions 3       # Last 3 sessions
    python extract_transcript.py meta --full -o /tmp/out.md  # Full fidelity
"""

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path


TRANSCRIPT_BASE = Path.home() / ".claude" / "projects"

# Map project short names to directory prefixes
PROJECT_MAP = {
    "agent-infra": "-Users-alien-Projects-agent-infra",
    "intel": "-Users-alien-Projects-intel",
    "selve": "-Users-alien-Projects-selve",
    "meta": "-Users-alien-Projects-meta",
    "genomics": "-Users-alien-Projects-genomics",
    "phenome": "-Users-alien-Projects-phenome",
    "substrate": "-Users-alien-Projects-substrate",
    "personal": "-Users-alien-Projects-personal",
}

# Content patterns to strip
BASE64_PATTERN = re.compile(r"[A-Za-z0-9+/]{100,}={0,2}")

# Harness/CLI XML wrappers emitted as `type: "user"` entries — never human corrections.
_SYSTEM_USER_PREFIXES = (
    "<system-reminder>",
    "<local-command-caveat>",
    "<local-command-stdout>",
    "<command-name>",
    "<task-notification>",
)

# Module-level fidelity flag (set by --full)
FULL_MODE = False

# Truncation limits by mode
def _user_limit():    return 8000 if FULL_MODE else 1000
def _asst_limit():    return 4000 if FULL_MODE else 800
def _tool_cmd_limit(): return 500 if FULL_MODE else 120
def _tool_arg_limit(): return 800 if FULL_MODE else 150


def _canonical_dir_names(project: str) -> list[str]:
    return [
        f"-Users-alien-Projects-{project}",
        f"Users-alien-Projects-{project}",
    ]


def _is_canonical_project_dir(path: Path, project: str) -> bool:
    return path.name in _canonical_dir_names(project)


def _is_topic_subdir(path: Path, project: str) -> bool:
    """True when dir is Projects-{project}-<topic>, not the repo root."""
    name = path.name.lower()
    slug = project.lower()
    for prefix in ("-users-alien-projects-", "users-alien-projects-"):
        marker = prefix + slug
        if name.startswith(marker) and len(name) > len(marker) and name[len(marker)] == "-":
            return True
    return False


def resolve_project_dir(project: str) -> Path:
    """Resolve ~/.claude/projects/<dir> for a project short name."""
    mapped = PROJECT_MAP.get(project)
    if mapped:
        candidate = TRANSCRIPT_BASE / mapped
        if candidate.is_dir():
            return candidate

    for name in _canonical_dir_names(project):
        candidate = TRANSCRIPT_BASE / name
        if candidate.is_dir():
            return candidate

    direct = TRANSCRIPT_BASE / project
    if direct.is_dir():
        return direct

    matches = [
        d for d in TRANSCRIPT_BASE.iterdir()
        if d.is_dir() and project.lower() in d.name.lower()
    ]
    if not matches:
        print(f"Error: No transcript directory found for '{project}'", file=sys.stderr)
        print(f"Available: {[d.name for d in TRANSCRIPT_BASE.iterdir() if d.is_dir()]}", file=sys.stderr)
        sys.exit(1)

    canonical = [d for d in matches if _is_canonical_project_dir(d, project)]
    if canonical:
        return canonical[0]

    pool = [d for d in matches if not _is_topic_subdir(d, project)] or matches
    return min(pool, key=lambda d: len(d.name))


def find_transcripts(project: str, limit: int = 5, days: int | None = None) -> list[Path]:
    """Find the N most recent transcript files for a project."""
    project_dir = resolve_project_dir(project)

    jsonl_files = sorted(project_dir.glob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)
    if days is not None:
        cutoff = datetime.now().timestamp() - days * 86400
        jsonl_files = [p for p in jsonl_files if p.stat().st_mtime >= cutoff]
    return jsonl_files[:limit]


def strip_thinking(content_blocks: list) -> list:
    """Remove thinking blocks from content."""
    return [b for b in content_blocks if not (isinstance(b, dict) and b.get("type") == "thinking")]


def truncate_large_content(text: str, max_chars: int = 500) -> str:
    """Truncate text that's too long, likely base64 or verbose output."""
    if len(text) <= max_chars:
        return text
    # Strip base64 blobs
    text = BASE64_PATTERN.sub("[BASE64_CONTENT_STRIPPED]", text)
    if len(text) <= max_chars:
        return text
    return text[:max_chars] + f"\n... [truncated, {len(text)} chars total]"


def extract_tool_summary(content_block: dict) -> str:
    """Summarize a tool_use block. In --full mode, preserves more args."""
    name = content_block.get("name", "unknown_tool")
    inp = content_block.get("input", {})

    if name in ("Read", "Glob", "Grep"):
        path = inp.get("file_path") or inp.get("path") or inp.get("pattern", "")
        extra = ""
        if FULL_MODE and name == "Grep":
            extra = f", pattern={inp.get('pattern', '')}"
        return f"`{name}({path}{extra})`"
    elif name in ("Write", "Edit"):
        path = inp.get("file_path", "")
        if FULL_MODE:
            # In full mode, include old/new strings for Edit (diagnostic for corrections)
            if name == "Edit":
                old = inp.get("old_string", "")[:200]
                new = inp.get("new_string", "")[:200]
                return f"`Edit({path})`\n  old: `{old}`\n  new: `{new}`"
            elif name == "Write":
                content = inp.get("content", "")
                preview = content[:300] if content else ""
                return f"`Write({path})` [{len(content)} chars]\n  preview: `{preview}`"
        return f"`{name}({path})`"
    elif name == "Bash":
        cmd = inp.get("command", "")
        limit = _tool_cmd_limit()
        if len(cmd) > limit:
            cmd = cmd[:limit] + "..."
        return f"`Bash: {cmd}`"
    elif name == "Agent":
        desc = inp.get("description", "")
        if FULL_MODE:
            prompt = inp.get("prompt", "")[:300]
            return f"`Agent({desc})`\n  prompt: `{prompt}`"
        return f"`Agent({desc})`"
    elif name == "WebSearch":
        query = inp.get("query", "")
        return f"`WebSearch({query})`"
    elif name == "WebFetch":
        url = inp.get("url", "")
        return f"`WebFetch({url[:80]})`"
    else:
        # MCP tools, etc
        summary = json.dumps(inp, default=str)
        limit = _tool_arg_limit()
        if len(summary) > limit:
            summary = summary[:limit] + "..."
        return f"`{name}({summary})`"


def extract_tool_result(obj: dict) -> str | None:
    """Extract tool result text from a user message containing tool_result blocks.
    In --full mode, preserves error results for diagnostic value."""
    if not FULL_MODE:
        return None
    content = obj.get("message", {}).get("content", [])
    if not isinstance(content, list):
        return None
    results = []
    for block in content:
        if not isinstance(block, dict) or block.get("type") != "tool_result":
            continue
        is_error = block.get("is_error", False)
        result_content = block.get("content", "")
        if isinstance(result_content, list):
            texts = [b.get("text", "") for b in result_content if isinstance(b, dict) and b.get("type") == "text"]
            result_content = "\n".join(texts)
        if is_error and result_content:
            results.append(f"[TOOL ERROR] {truncate_large_content(result_content, 2000)}")
        elif result_content and len(result_content) > 50:
            # In full mode, keep substantial results (truncated)
            results.append(f"[TOOL RESULT] {truncate_large_content(result_content, 1000)}")
    return "\n".join(results) if results else None


def _is_repl_mirror_assistant(content) -> bool:
    """True for Claude Code Mode synthetic inner-call mirrors (`tool_use.id` starts with `repl_`)."""
    if not isinstance(content, list):
        return False
    has_repl_tool = False
    for block in content:
        if not isinstance(block, dict):
            continue
        btype = block.get("type")
        if btype == "thinking":
            continue
        if btype == "text" and block.get("text", "").strip():
            return False
        if btype == "tool_use":
            if not str(block.get("id", "")).startswith("repl_"):
                return False
            has_repl_tool = True
    return has_repl_tool


def _is_repl_mirror_user(content) -> bool:
    """True for Claude Code Mode synthetic inner-call tool_result mirrors (`tool_use_id` starts with `repl_`)."""
    if not isinstance(content, list):
        return False
    has_repl_result = False
    for block in content:
        if not isinstance(block, dict):
            continue
        btype = block.get("type")
        if btype == "text" and block.get("text", "").strip():
            return False
        if btype == "tool_result":
            if not str(block.get("tool_use_id", "")).startswith("repl_"):
                return False
            has_repl_result = True
    return has_repl_result


def process_transcript(path: Path) -> dict:
    """Process a single JSONL transcript into structured data."""
    messages = []
    session_id = path.stem
    total_input_tokens = 0
    total_output_tokens = 0
    model = None
    start_time = None
    end_time = None
    last_role = None  # Track for correction detection
    repl_mirrors_collapsed = 0
    pending_repl_calls = 0
    pending_repl_errors = 0
    pending_repl_tools: dict[str, int] = {}

    def _flush_repl_mirrors() -> None:
        nonlocal pending_repl_calls, pending_repl_errors, pending_repl_tools
        if pending_repl_calls == 0 and pending_repl_errors == 0:
            return
        counts = ", ".join(
            f"{name}×{cnt}"
            for name, cnt in sorted(pending_repl_tools.items(), key=lambda kv: (-kv[1], kv[0]))
        )
        detail = counts or f"{pending_repl_calls} calls"
        err_note = f", {pending_repl_errors} errors" if pending_repl_errors else ""
        messages.append({
            "role": "repl_mirror",
            "text": f"[collapsed {pending_repl_calls} synthetic repl_* mirror call(s): {detail}{err_note}]",
        })
        pending_repl_calls = 0
        pending_repl_errors = 0
        pending_repl_tools = {}

    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue

            msg_type = obj.get("type")
            timestamp = obj.get("timestamp")

            if timestamp:
                if start_time is None:
                    start_time = timestamp
                end_time = timestamp

            if msg_type == "user":
                content = obj.get("message", {}).get("content", "")
                if _is_repl_mirror_user(content):
                    for block in content:
                        if isinstance(block, dict) and block.get("type") == "tool_result" and block.get("is_error"):
                            pending_repl_errors += 1
                    continue

                _flush_repl_mirrors()
                ulimit = _user_limit()
                human_text_parts: list[str] = []
                if isinstance(content, str):
                    text = truncate_large_content(content, ulimit)
                    human_text_parts.append(content)
                elif isinstance(content, list):
                    parts = []
                    for block in content:
                        if isinstance(block, dict) and block.get("type") == "text":
                            raw_block_text = block.get("text", "")
                            human_text_parts.append(raw_block_text)
                            parts.append(truncate_large_content(raw_block_text, ulimit))
                        elif isinstance(block, dict) and block.get("type") == "tool_result":
                            parts.append("[tool_result]")
                    text = "\n".join(parts)
                else:
                    raw_str = str(content)
                    text = raw_str[:500]
                    human_text_parts.append(raw_str)

                entry = {"role": "user", "text": text}

                # Compute likely_correction ONLY from real human text blocks — never
                # from `[tool_result]`-only turns or harness/CLI wrapper messages.
                human_stripped = "\n".join(p.strip() for p in human_text_parts if p.strip()).strip()
                is_human_turn = (
                    bool(human_stripped)
                    and not obj.get("isMeta")
                    and not human_stripped.startswith(_SYSTEM_USER_PREFIXES)
                )
                if FULL_MODE and last_role == "assistant" and is_human_turn and len(human_stripped) < 500:
                    entry["likely_correction"] = True

                # In full mode, extract tool error results
                tool_result = extract_tool_result(obj)
                if tool_result:
                    entry["tool_results"] = tool_result

                messages.append(entry)
                if is_human_turn:
                    last_role = "user"

            elif msg_type == "assistant":
                msg = obj.get("message", {})
                content = msg.get("content", [])
                usage = msg.get("usage", {})

                if _is_repl_mirror_assistant(content):
                    for block in content:
                        if isinstance(block, dict) and block.get("type") == "tool_use":
                            tname = block.get("name", "unknown")
                            pending_repl_tools[tname] = pending_repl_tools.get(tname, 0) + 1
                            pending_repl_calls += 1
                            repl_mirrors_collapsed += 1
                    continue

                _flush_repl_mirrors()
                if not model:
                    cand_model = msg.get("model")
                    if cand_model and cand_model != "<synthetic>":
                        model = cand_model

                total_input_tokens += usage.get("input_tokens", 0)
                total_input_tokens += usage.get("cache_read_input_tokens", 0)
                total_input_tokens += usage.get("cache_creation_input_tokens", 0)
                total_output_tokens += usage.get("output_tokens", 0)

                # Process content blocks (strip thinking)
                filtered = strip_thinking(content) if isinstance(content, list) else []
                parts = []
                tools_used = []

                for block in filtered:
                    if not isinstance(block, dict):
                        continue
                    if block.get("type") == "text":
                        text = block.get("text", "")
                        if text.strip():
                            parts.append(truncate_large_content(text, _asst_limit()))
                    elif block.get("type") == "tool_use":
                        tools_used.append(extract_tool_summary(block))

                entry = {"role": "assistant", "text": "\n".join(parts)}
                if tools_used:
                    entry["tools"] = tools_used
                messages.append(entry)
                last_role = "assistant"

    _flush_repl_mirrors()

    return {
        "session_id": session_id,
        "model": model,
        "start_time": start_time,
        "end_time": end_time,
        "total_input_tokens": total_input_tokens,
        "total_output_tokens": total_output_tokens,
        "message_count": len(messages),
        "repl_mirrors_collapsed": repl_mirrors_collapsed,
        "messages": messages,
    }


def format_markdown(sessions: list[dict], project: str) -> str:
    """Format processed sessions as compressed markdown for LLM analysis."""
    lines = []
    lines.append(f"# Session Transcripts: {project}")
    lines.append(f"Extracted: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}")
    lines.append(f"Sessions: {len(sessions)}")
    if FULL_MODE:
        lines.append("Mode: FULL FIDELITY (--full)")
    lines.append("")

    # UUID manifest — anchoring block for downstream LLM analysis.
    # Gemini 3.1 Pro fabricates session IDs without this (2 confirmed incidents).
    # The "Source" column distinguishes Claude Code from Codex when both transcript
    # sources are concatenated into the same Gemini dispatch.
    lines.append("## VALID SESSION IDS (Claude Code) — Use ONLY these. Never fabricate IDs.")
    lines.append("| Prefix | Full UUID | Source |")
    lines.append("|--------|-----------|--------|")
    for sess in sessions:
        lines.append(f"| {sess['session_id'][:8]} | {sess['session_id']} | claude-code |")
    lines.append("")

    for sess in sessions:
        lines.append(f"## Session {sess['session_id'][:8]}...")
        lines.append(f"- Model: {sess['model']}")
        lines.append(f"- Time: {sess.get('start_time', '?')} → {sess.get('end_time', '?')}")
        lines.append(f"- Tokens: {sess['total_input_tokens']:,} in / {sess['total_output_tokens']:,} out")
        lines.append(f"- Messages: {sess['message_count']}")
        if sess.get("repl_mirrors_collapsed"):
            lines.append(f"- REPL mirrors collapsed: {sess['repl_mirrors_collapsed']}")
        lines.append("")

        for msg in sess["messages"]:
            role = msg["role"].upper()
            text = msg.get("text", "").strip()
            tools = msg.get("tools", [])
            tool_results = msg.get("tool_results", "")
            is_correction = msg.get("likely_correction", False)

            prefix = f"**{role}"
            if is_correction:
                prefix += " [CORRECTION]"
            prefix += ":**"

            if text:
                lines.append(f"{prefix} {text}")
            if tools:
                lines.append(f"**TOOLS:** {' → '.join(tools)}")
            if tool_results:
                lines.append(tool_results)
            if text or tools:
                lines.append("")

        lines.append("---")
        lines.append("")

    return "\n".join(lines)


def main():
    global FULL_MODE
    parser = argparse.ArgumentParser(description="Extract Claude Code session transcripts")
    parser.add_argument("project", help="Project name (intel, selve, meta) or directory prefix")
    parser.add_argument("--sessions", "-n", type=int, default=5, help="Number of recent sessions (default: 5)")
    parser.add_argument("--days", type=int, help="Only sessions modified within N days (then cap at --sessions)")
    parser.add_argument("--output", "-o", help="Output file (default: stdout)")
    parser.add_argument("--full", action="store_true",
                        help="Full fidelity mode: higher truncation limits, preserve tool args and corrections")
    args = parser.parse_args()

    FULL_MODE = args.full

    transcripts = find_transcripts(args.project, args.sessions, args.days)
    if not transcripts:
        print(f"No transcripts found for '{args.project}'", file=sys.stderr)
        if args.output:
            Path(args.output).write_text("")
        return

    mode_label = " (FULL)" if FULL_MODE else ""
    print(f"Processing {len(transcripts)} transcripts for '{args.project}'{mode_label}...", file=sys.stderr)

    sessions = []
    for t in transcripts:
        size_mb = t.stat().st_size / (1024 * 1024)
        print(f"  {t.name[:12]}... ({size_mb:.1f} MB)", file=sys.stderr)
        sessions.append(process_transcript(t))

    markdown = format_markdown(sessions, args.project)

    if args.output:
        Path(args.output).write_text(markdown)
        print(f"Written to {args.output} ({len(markdown):,} chars)", file=sys.stderr)
    else:
        print(markdown)


if __name__ == "__main__":
    main()
