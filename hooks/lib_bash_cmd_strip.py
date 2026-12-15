#!/usr/bin/env python3
"""lib_bash_cmd_strip.py — THE single definition of bash-command-text preprocessing
for PreToolUse hooks that pattern-match on `tool_input.command`.

Why single-sourced (epistemic principle: a shared invariant has ONE definition):
two hooks (pretool-no-background-commit and a since-deleted regex-based
multiline-loop guard) each carried a private copy of "sanitize the command
string before matching", and the copies diverged 4 times in 3 days — every
divergence was a live false block or silent pass: 08d1b6b (heredoc body false-blocked the loop guard), de77a29 (heredoc body
false-blocked a codex-brief write in no-background-commit), 8812a43 (quoted
prose 'then' at EOL false-blocked a commit), ececa96 (pipe-masked commit passed
silently). A stripper that differs between guards means the same command is
data to one hook and code to another. Consumers IMPORT these functions; never
re-state them. test_lib_bash_cmd_strip.py pins the 4 historical edge cases and
asserts the remaining pattern-matching hook uses these exact function objects.

Semantics (shell-parser-faithful, fail-open):
- Heredoc bodies and quoted spans are DATA — opaque to the shell parser — so
  keywords/commands inside them can never be real invocations.
- Command-position anchoring is NOT here: it is matcher logic that differs by
  design per hook (no-background-commit anchors `git` to command position;
  consumers define their own command-position semantics).
"""

import re


def strip_heredocs(s: str) -> str:
    """Drop heredoc BODY lines (opener line kept, body + terminator line dropped).
    An unterminated heredoc strips to end-of-string — fail-open, matching shell
    reality (the shell would sit waiting for the terminator anyway)."""
    out, skip_until = [], None
    for ln in s.split("\n"):
        if skip_until is not None:
            if ln.strip() == skip_until:
                skip_until = None
            continue
        m = re.search(r"<<-?\s*(['\"]?)(\w+)\1", ln)
        out.append(ln)
        if m:
            skip_until = m.group(2)
    return "\n".join(out)


def strip_quoted_heredocs(s: str) -> str:
    """Drop bodies of heredocs whose delimiter is QUOTED (<<'EOF' / <<"EOF") — the shell
    performs NO expansion there, so the body is pure data. An UNQUOTED <<EOF still expands
    ($(...), backticks, $VAR) and is deliberately left in place to be scanned. Moved here from
    pretool_bash_backtick_guard (2026-09-04) when the secret-path guard needed the same rule."""
    out, skip_until = [], None
    for ln in s.split("\n"):
        if skip_until is not None:
            if ln.strip() == skip_until:
                skip_until = None
            continue
        m = re.search(r"<<-?\s*(['\"])(\w+)\1", ln)  # quoted delimiter ONLY
        out.append(ln)
        if m:
            skip_until = m.group(2)
    return "\n".join(out)


def strip_quoted(s: str) -> str:
    """Drop single/double-quoted spans (incl. their newlines). Backslash escapes are
    respected outside quotes and inside double quotes; single-quoted text is literal.
    An unterminated quote strips to end-of-string — fail-open, matching shell reality
    (the command would be a parse error anyway)."""
    out, i, n, q = [], 0, len(s), None
    while i < n:
        c = s[i]
        if q is None:
            if c == "\\" and i + 1 < n:
                out.append(c)
                out.append(s[i + 1])
                i += 2
                continue
            if c in ('"', "'"):
                q = c
            else:
                out.append(c)
        elif q == '"':
            if c == "\\" and i + 1 < n:
                i += 2
                continue
            if c == '"':
                q = None
        else:  # inside '...'
            if c == "'":
                q = None
        i += 1
    return "".join(out)


# <<[-] then a quoted delimiter ('EOF' "EOF" \EOF: literal body) or a bare one. A bare
# delimiter must start with a letter or _, so the shift in $(( x << 2 )) is not a heredoc.
_HEREDOC_OP = re.compile(
    r"<<(-?)[ \t]*(?:'([^'\n]+)'|\"([^\"\n]+)\"|\\([^\s;&|<>()]+)|([A-Za-z_][^\s;&|<>()'\"]*))"
)


def live_mask(s: str) -> str:
    """Blank every character the shell reads as literal data; keep what it parses as code.

    Returns `s` with literal text replaced by spaces (newlines kept), so an offset in the
    result is the same offset in `s`: match on the mask, slice the original. Literal:
    single-quoted and $'...' spans, backslash escapes, comments, and quoted-delimiter
    heredoc bodies. Live: command text, double-quoted text and unquoted heredoc bodies,
    where $( ... ) and backticks expand. $( ... ) restarts quoting even inside double
    quotes, which is what keeps the body of `git commit -m "$(cat <<'EOF' ...)"` literal;
    quote characters inside an unquoted heredoc body are plain text. Fail-open: an
    unterminated quote or heredoc blanks to the end. Unlike strip_quoted, this keeps
    double-quoted text, because a guard on what EXECUTES must still see "$(cmd)".
    """
    n = len(s)
    out = list(s)

    def blank(a: int, b: int) -> None:
        for k in range(a, min(b, n)):
            if out[k] != "\n":
                out[k] = " "

    # Frames: ["cmd", paren_depth, opened_by_dollar_paren] | ["dq"] |
    #         ["hd", delimiter, strip_tabs, literal_body]
    stack: list = [["cmd", 0, False]]
    pending: list = []  # heredocs whose body starts after the next newline token
    i = 0
    while i < n:
        top, c = stack[-1], s[i]
        if top[0] == "hd":
            if s[i - 1] == "\n":  # a body line starts: terminator, literal, or live text
                end = s.find("\n", i)
                end = n if end < 0 else end
                line = s[i:end]
                if (line.lstrip("\t") if top[2] else line) == top[1]:
                    stack.pop()
                    i = end + 1
                    continue
                if top[3]:
                    blank(i, end)
                    i = end + 1
                    continue
            if c == "\\":
                blank(i, i + 2)
                i += 2
            elif s.startswith("$(", i):
                stack.append(["cmd", 0, True])
                i += 2
            else:
                i += 1
            continue
        if c == "\\":
            blank(i, i + 2)
            i += 2
            continue
        if top[0] == "dq":
            if s.startswith("$(", i):
                stack.append(["cmd", 0, True])
                i += 2
                continue
            if c == '"':
                stack.pop()
            i += 1
            continue
        if c == "'" or s.startswith("$'", i):
            j = i + (2 if c == "$" else 1)
            while j < n and s[j] != "'":
                j += 2 if c == "$" and s[j] == "\\" else 1
            blank(i, j + 1)
            i = j + 1
        elif c == '"':
            stack.append(["dq"])
            i += 1
        elif s.startswith("$(", i):
            stack.append(["cmd", 0, True])
            i += 2
        elif c == "(":
            top[1] += 1
            i += 1
        elif c == ")":
            if top[1]:
                top[1] -= 1
            elif top[2]:
                stack.pop()
            i += 1
        elif c == "#" and (i == 0 or s[i - 1] in " \t\n;&|()"):
            end = s.find("\n", i)
            end = n if end < 0 else end
            blank(i, end)
            i = end
        elif s.startswith("<<<", i):
            i += 3
        elif c == "<" and (m := _HEREDOC_OP.match(s, i)):
            delim = m.group(2) or m.group(3) or m.group(4) or m.group(5)
            pending.append((delim, m.group(1) == "-", m.group(5) is None))
            i = m.end()
        elif c == "\n" and pending:
            stack.extend(["hd", d, tabs, lit] for d, tabs, lit in reversed(pending))
            pending = []
            i += 1
        else:
            i += 1
    return "".join(out)


def shell_scan(cmd: str) -> tuple[list[bool], list[tuple[int, int]]]:
    """Single left-to-right shell scanner returning ``(mask, segments)``.

    - ``mask[i]`` is True at offsets inside single/double/``$'...'`` quotes,
      unquoted backslash escapes (both ``\\`` and the escaped character,
      including ``\\<newline>`` line continuations), unquoted ``#`` comments
      (up to but not including ``\\n``), backtick spans, and heredoc bodies +
      terminator lines.
    - ``segments`` lists ``(start, end)`` spans of top-level command segments
      separated by unmasked ``&&``, ``||``, ``|&``, ``;``, ``|``, standalone
      ``&``, or ``\\n``, with unquoted ``#`` comments and heredoc
      body+terminator spans excluded.
    """
    n = len(cmd)
    mask = [False] * n
    segments: list[tuple[int, int]] = []
    # Frames: ["cmd", paren_depth, opened_by_dollar_paren] | ["dq"] | ["hd", delim, strip_tabs]
    stack: list = [["cmd", 0, False]]
    pending: list[tuple[str, bool]] = []
    seg_start: int | None = None
    i = 0

    def in_dq() -> bool:
        return any(f[0] == "dq" for f in stack)

    def flush_seg(end_idx: int) -> None:
        nonlocal seg_start
        if seg_start is not None and end_idx > seg_start:
            segments.append((seg_start, end_idx))
        seg_start = None

    def mark(a: int, b: int) -> None:
        for k in range(a, min(b, n)):
            mask[k] = True

    while i < n:
        top = stack[-1]
        ch = cmd[i]

        if top[0] == "hd":
            line_end = cmd.find("\n", i)
            line_end = n if line_end < 0 else line_end
            line = cmd[i:line_end]
            mark(i, line_end)
            if line_end < n:
                mask[line_end] = True
            if (line.lstrip("\t") if top[2] else line) == top[1]:
                stack.pop()
            i = line_end + 1 if line_end < n else n
            continue

        if top[0] == "dq":
            mask[i] = True
            if ch == "\\" and i + 1 < n:
                mask[i + 1] = True
                i += 2
                continue
            if cmd.startswith("$(", i):
                mask[i + 1] = True
                stack.append(["cmd", 0, True])
                i += 2
                continue
            if ch == '"':
                stack.pop()
            i += 1
            continue

        dq_active = in_dq()

        if ch == "\\":
            if not dq_active and seg_start is None:
                seg_start = i
            mark(i, i + 2)
            i += 2 if i + 1 < n else 1
            continue

        if ch == "'" or cmd.startswith("$'", i):
            if not dq_active and seg_start is None:
                seg_start = i
            is_ansi = ch == "$"
            j = i + (2 if is_ansi else 1)
            while j < n and cmd[j] != "'":
                j += 2 if is_ansi and cmd[j] == "\\" and j + 1 < n else 1
            end_q = j + 1 if j < n else n
            mark(i, end_q)
            i = end_q
            continue

        if ch == '"':
            if not dq_active and seg_start is None:
                seg_start = i
            mask[i] = True
            stack.append(["dq"])
            i += 1
            continue

        if ch == "`":
            if not dq_active and seg_start is None:
                seg_start = i
            j = i + 1
            while j < n and cmd[j] != "`":
                j += 2 if cmd[j] == "\\" and j + 1 < n else 1
            end_bt = j + 1 if j < n else n
            mark(i, end_bt)
            i = end_bt
            continue

        if cmd.startswith("$(", i):
            if dq_active:
                mark(i, i + 2)
            elif seg_start is None:
                seg_start = i
            stack.append(["cmd", 0, True])
            i += 2
            continue

        if ch == "(":
            if dq_active:
                mask[i] = True
            elif seg_start is None:
                seg_start = i
            top[1] += 1
            i += 1
            continue

        if ch == ")":
            if dq_active:
                mask[i] = True
            elif seg_start is None:
                seg_start = i
            if top[1] > 0:
                top[1] -= 1
            elif top[2]:
                stack.pop()
            i += 1
            continue

        if ch == "#" and (i == 0 or cmd[i - 1] in " \t\r\n;&|()"):
            if not dq_active:
                flush_seg(i)
            line_end = cmd.find("\n", i)
            line_end = n if line_end < 0 else line_end
            mark(i, line_end)
            i = line_end
            continue

        if cmd.startswith("<<<", i):
            if dq_active:
                mark(i, i + 3)
            elif seg_start is None:
                seg_start = i
            i += 3
            continue

        if ch == "<" and (m := _HEREDOC_OP.match(cmd, i)):
            delim = m.group(2) or m.group(3) or m.group(4) or m.group(5)
            pending.append((delim, m.group(1) == "-"))
            if dq_active:
                mark(i, m.end())
            elif seg_start is None:
                seg_start = i
            i = m.end()
            continue

        if dq_active:
            mask[i] = True
            if ch == "\n" and pending:
                for delim, strip_tabs in reversed(pending):
                    stack.append(["hd", delim, strip_tabs])
                pending.clear()
            i += 1
            continue

        sep_len = 0
        if ch == "\n" or ch == ";":
            sep_len = 1
        elif ch == "|":
            sep_len = 2 if cmd[i : i + 2] in ("||", "|&") else 1
        elif ch == "&":
            if cmd[i : i + 2] == "&&":
                sep_len = 2
            else:
                prev_ch = cmd[i - 1] if i > 0 else ""
                next_ch = cmd[i + 1] if i + 1 < n else ""
                if prev_ch not in "<>" and next_ch != ">":
                    sep_len = 1

        if sep_len:
            flush_seg(i)
            i += sep_len
            if ch == "\n" and pending:
                heredocs = list(pending)
                pending.clear()
                for h_idx, (delim, strip_tabs) in enumerate(heredocs):
                    while i < n:
                        line_end = cmd.find("\n", i)
                        line_end = n if line_end < 0 else line_end
                        line = cmd[i:line_end]
                        mark(i, line_end)
                        if (line.lstrip("\t") if strip_tabs else line) == delim:
                            if line_end < n:
                                if h_idx + 1 < len(heredocs):
                                    mask[line_end] = True
                                i = line_end + 1
                            else:
                                i = n
                            break
                        if line_end < n:
                            mask[line_end] = True
                            i = line_end + 1
                        else:
                            i = n
            continue

        if seg_start is None and ch not in " \t\r":
            seg_start = i
        i += 1

    flush_seg(n)
    return mask, segments

