#!/usr/bin/env python3
"""Test lib_bash_cmd_strip — the single-sourced bash-command-text preprocessing.

Pins the 4 historical divergence edge cases (each was a live false block or
silent pass while the two hooks carried private stripper copies):
  08d1b6b  heredoc body with 'do\\n'/'then\\n' payload false-blocked loop-guard
  de77a29  heredoc body saying "Do NOT git commit" false-blocked a brief write
  8812a43  quoted prose 'then' at end-of-line false-blocked a commit
  ececa96  real leading `git commit | tail` must SURVIVE stripping (pipe-mask
           detection depends on the stripper not over-eating command text)

Also asserts the remaining pattern-matching consumer uses the lib's exact
function object. The former loop regex was retired: zsh now parses candidate
control structures directly.

Run: python3 <thisfile>
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import lib_bash_cmd_strip as lib  # noqa: E402
import pretool_no_background_commit as no_bg_commit  # noqa: E402

CHECKS = []


def check(label, ok):
    CHECKS.append((label, ok))
    print(f"  {'✓' if ok else '✗'} {label}")


def main():
    # 08d1b6b: heredoc body is data — 'do\n'/'then\n' inside it must vanish
    edn = "uv run python3 - <<'EOF'\n:task (do\nthen more edn\nEOF\necho ok"
    stripped = lib.strip_heredocs(edn)
    check("08d1b6b heredoc body do/then stripped",
          not re.search(r"\b(do|then)\s*\n", stripped) and "echo ok" in stripped)

    # de77a29: 'git commit' as heredoc prose must vanish; commands around it stay
    brief = ("cat > brief.md <<'EOF'\nDo NOT git commit anything.\nEOF\n"
             "codex exec --full-auto 'x'")
    stripped = lib.strip_heredocs(brief)
    check("de77a29 heredoc 'git commit' prose stripped",
          "git commit" not in stripped and "codex exec" in stripped)

    # de77a29 companion: a REAL commit after the heredoc must survive stripping
    after = "cat > b.md <<'EOF'\nhello\nEOF\ngit commit -m real"
    check("de77a29 real commit after heredoc survives",
          "git commit -m real" in lib.strip_heredocs(after))

    # 8812a43: quoted span with prose 'then' at EOL vanishes, incl. its newline
    msg = 'git commit -m "goal-confirmation, then\nconfirmed-class fallback"'
    stripped = lib.strip_quoted(msg)
    check("8812a43 quoted 'then' at EOL stripped",
          not re.search(r"\b(do|then)\s*\n", stripped) and stripped.startswith("git commit -m "))
    check("8812a43 escaped dquote inside dquotes",
          not re.search(r"\b(do|then)\s*\n",
                        lib.strip_quoted('echo "escaped \\" quote, then\nstill quoted"')))

    # ececa96: strippers must not over-eat — a leading pipe-masked commit stays matchable
    masked = "git commit -m x 2>&1 | tail -2"
    check("ececa96 pipe-masked commit survives strip_heredocs",
          lib.strip_heredocs(masked) == masked)

    # Single-source guard: pattern-matching consumers use THESE function objects.
    check("no-background-commit imports lib stripper",
          no_bg_commit.strip_heredocs is lib.strip_heredocs)

    # live_mask (2026-09-22): the cat-guard read "$(cat ...)" written as data three times
    # in one session. Offsets are preserved; only text the shell expands survives.
    cm = "git commit -m \"$(cat <<'EOF'\nIt read $(cat nope.txt).\nEOF\n)\" && echo '$(x)' # $(y)"
    mk = lib.live_mask(cm)
    check("live_mask preserves offsets", len(mk) == len(cm))
    check("live_mask blanks a quoted heredoc inside \"$( )\", single quotes, comments",
          "nope" not in mk and "$(x)" not in mk and "$(y)" not in mk
          and mk.startswith("git commit -m \"$(cat <<'EOF'"))
    check("live_mask blanks escaped \\$(",
          "$(" not in lib.live_mask('git commit -m "the \\$(cat ...) guard"'))
    check("live_mask keeps double-quoted and unquoted-heredoc substitutions",
          "$(cat a)" in lib.live_mask('echo "$(cat a)"')
          and "$(cat b)" in lib.live_mask("cat <<EOF\nit's $(cat b)\nEOF\necho ok"))

    # shell_scan (B6/B8/B12): single left-to-right mask + segments respecting escapes, comments, heredocs
    esc = r"printf '%s\n' label\;python3"
    m_esc, segs_esc = lib.shell_scan(esc)
    check("shell_scan masks escaped semicolon and keeps 1 segment",
          len(segs_esc) == 1 and m_esc[esc.index("\\")] and m_esc[esc.index(";")])

    cont = "ssh host \\\n  python3 /srv/x.py"
    m_cont, segs_cont = lib.shell_scan(cont)
    check("shell_scan masks backslash-newline continuation and keeps 1 segment",
          len(segs_cont) == 1 and m_cont[cont.index("\\")] and m_cont[cont.index("\n")])

    cmt = "# don't clobber\ngit commit -m 'Fix runner\npython3 -m foo now works'"
    _, segs_cmt = lib.shell_scan(cmt)
    check("shell_scan comment apostrophe does not invert quote parity",
          len(segs_cmt) == 1 and cmt[segs_cmt[0][0]:segs_cmt[0][1]].startswith("git commit -m 'Fix runner"))

    hd = "cat <<'EOF'\ndon't\npython3 inside\nEOF\npython3 outside.py"
    m_hd, segs_hd = lib.shell_scan(hd)
    check("shell_scan heredoc apostrophe does not mask trailing command",
          len(segs_hd) == 2
          and hd[segs_hd[0][0]:segs_hd[0][1]] == "cat <<'EOF'"
          and hd[segs_hd[1][0]:segs_hd[1][1]] == "python3 outside.py"
          and m_hd[hd.index("python3 inside")]
          and not m_hd[hd.index("python3 outside.py")])

    dq_hd = "git commit -m \"$(cat <<'EOF'\nShe said \"don't\"\ngit stash pop\nEOF\n)\""
    _, segs_dq_hd = lib.shell_scan(dq_hd)
    check("shell_scan quoted $(cat <<'EOF'...) with inner quotes stays 1 segment",
          len(segs_dq_hd) == 1)

    fails = sum(1 for _, ok in CHECKS if not ok)
    print(f"{len(CHECKS) - fails}/{len(CHECKS)} passed")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
