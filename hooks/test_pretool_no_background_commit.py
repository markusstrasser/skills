"""Behavior tests for pretool_no_background_commit.py (the classifier pretool-bash-dispatch.py imports).

Covers the 2026-07-04 false-positive class: 'git commit' as heredoc/prose DATA
(a codex brief saying "Do NOT git commit") must not block, while real background
commits — including chained and after-heredoc — must. Also covers the 2026-12-02
path-substring class: `commit` inside a path or argument is not the subcommand.
Run: uv run python3 -m pytest hooks/test_pretool_no_background_commit.py
"""

import json
import os
import subprocess
import sys

import pytest

CLASSIFIER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pretool_no_background_commit.py")

CASES = [
    # (name, command, run_in_background, expect_block)
    ("real bg commit", "git add x && git commit -m 'y'", True, True),
    ("real bg commit chained", "make build && git commit -m done", True, True),
    (
        "heredoc mention (2026-07-04 false positive)",
        "cat > brief.md <<'EOF'\nDo NOT git commit anything.\nEOF\ncodex exec --full-auto 'x'",
        True,
        False,
    ),
    ("prose mention in echo", "echo 'never git commit here' > note.txt", True, False),
    ("fg commit (no bg)", "git commit -m ok", False, False),
    ("bg commit after heredoc", "cat > b.md <<'EOF'\nhello\nEOF\ngit commit -m real", True, True),
    ("pipe mask fg", "git commit -m x 2>&1 | tail -2", False, True),
    ("dry run bg", "git commit --dry-run", True, False),
    ("dry run named in the message, piped", 'git commit -m "Add --dry-run flag" -- a.txt | tail -1', False, True),
    ("dry run named in the message, bg", "git commit -m 'Add --dry-run flag' -- a.txt", True, True),
    ("dry run of another command", "make --dry-run; git commit -m x | tail", False, True),
    ("dry run first, real commit after", "git commit --dry-run; git commit -m x | tail", False, True),
    ("dry run on the line before", "git commit --dry-run\ngit commit -m x | tail", False, True),
    ("dry run piped", "git commit -m 'x; y' --dry-run 2>&1 | tail", False, False),
    ("dry run on a continued line", "git commit -m x \\\n  --dry-run | tail", False, False),
    ("dry run after cd with -C", 'cd /r && git -C "a b" commit --dry-run | head', False, False),
    # The PIPE rule was anchored to a LEADING `git`, so every one of these ran
    # unblocked — and `cd <repo>; git commit ... | tail` is the DOMINANT form for
    # any agent using absolute paths, not the rare one the code comment assumed.
    # Observed live 2026-08-18 (genomics): a 342-file commit was reported landed
    # on tail's rc=0 while the gate had actually rejected it.
    ("pipe mask after cd;", "cd /r; git commit -m x 2>&1 | tail -2", False, True),
    ("pipe mask after &&", "cd /r && git commit -m x | head -5", False, True),
    ("pipe mask after newline", "cd /r\ngit commit -F m.txt 2>&1 | tail -25", False, True),
    # Command-position anchoring must not re-open the prose/data false positive.
    ("pipe pattern quoted in echo", "echo 'git commit -m x | tail' > n.txt", False, False),
    ("pipe pattern in heredoc", "cat > b.md <<'EOF'\ngit commit -m x | tail\nEOF\n", False, False),
    # `commit` as a substring of a later word is not the subcommand (arena 2026-12-02:
    # a lane worktree named codex-seatbot-commit blocked every `git -C <it> log | head`).
    ("path holds -commit, piped", "git -C .claude/worktrees/codex-seatbot-commit log --oneline | head", False, False),
    ("path holds -commit, bg", "git -C .claude/worktrees/codex-seatbot-commit status", True, False),
    ("grep=commit arg", "git log --grep=commit | head", False, False),
    ("commit.md pathspec", "git show HEAD -- docs/commit.md | head", False, False),
    ("commit-graph subcommand", "git commit-graph verify | head", False, False),
    ("commit on next line is not git's", "git status\ncommit -m x | head", False, False),
    # The subcommand after globals must still block.
    ("-C path then commit", "git -C /r commit -m x | head", False, True),
    ("-C commit-named path then commit", "git -C x-commit commit -m y | head", False, True),
    ("quoted -C path then commit", 'git -C "a b" commit -m y | tail', False, True),
    ("-c config then commit", "git -c k=v commit -m y | tail", False, True),
    ("--no-pager then commit", "git --no-pager commit -m y | tail", False, True),
    ("redirect before commit", "git 2>/dev/null commit -m y | tail", False, True),
    ("-C path then commit bg", "git -C /r commit -m y", True, True),
    ("subshell commit bg", "out=$(git -C /r commit -m y)", True, True),
    ("-C $( ) path with space then commit", "git -C $(git rev-parse --show-toplevel) commit -m x | tail", False, True),
    ("--git-dir/--work-tree space values", "git --git-dir /r/.git --work-tree /r commit -m x | tail", False, True),
    ("backslash-escaped space in -C path", "git -C a\\ b commit -m x | tail", False, True),
    ("line continuation before commit", "git \\\ncommit -m x | tail", False, True),
    ("--git-dir= path holding -commit, piped", "git --git-dir=/r/x-commit/.git log | head", False, False),
]



@pytest.mark.parametrize(("name", "cmd", "bg", "expect"), CASES, ids=[c[0] for c in CASES])
def test_masked_commit_classification(name, cmd, bg, expect):
    payload = json.dumps({"tool_input": {"command": cmd, "run_in_background": bg}})
    r = subprocess.run([sys.executable, CLASSIFIER], input=payload, capture_output=True, text=True)
    assert r.returncode == 0, (name, r.stderr)
    assert (r.stdout.strip() in ("BG", "PIPE")) == expect, (name, r.stdout)
