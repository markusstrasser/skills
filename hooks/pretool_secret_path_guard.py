#!/usr/bin/env python3
# Gov-ID: hook:secret-path-guard
# goal: keep operator secret stores and fenced holdout paths out of agent tool reads, deterministically
# verifier: skills/hooks/test_secret_path_guard.py
# blast_radius: shared
"""pretool_secret_path_guard.py — ONE definition of the protected secret and holdout paths,
consumed by the Bash dispatcher gate (`gate_secret_path_guard`) and the Read/Grep/Glob hook
(`pretool-secret-path-read-guard.py`).

Why a hook and not a settings.json `Read()` deny rule (2026-09-04): the two global deny rules
`Read(//Users/alien/.config/sops/age/keys.txt)` and `Read(//Users/alien/.config/secrets/**)`
made Claude Code's auto-mode permission classifier STOP FOR A HUMAN whenever a Bash command's
read path could not be resolved — verbatim: "grep on 'justfile' after a cd would search a
directory that cannot be determined here, and a Read() deny rule is configured; only you can
approve running it anyway." A subagent lane blocked on that prompt while the operator was AFK
("THIS CANNOT BE ASKED AGAIN"). 317 of that session's 1,151 Bash commands carried the same
`cd <cwd>; …` shape and merely happened not to be asked about: the prompt is a model's judgment,
so it cannot be made deterministic from the command side. Removing the deny rules removes the
whole class; this module keeps the protection they provided, without ever asking.

Scope — narrow and literal, matching the accidental-read/dump threat model (the agent typing the
path):
  * secret stores: any spelling of `~/.config/sops/age`, `~/.config/secrets`, `sops/age`, or
    `~/.modal.toml`, plus shell globs directly on `.config/*` / `.config/sec*` or `.modal*`, and
    the one-hop indirection `cd ~/.config && cat secrets/x`;
  * genome-engine holdout paths: `hidden-v2`, `step6-judge`, `holdout-judge`, `JUDGE.md`,
    `.cache/genome-engine/heldout`, `experiments/boundary_holdout`, `experiments/cp3_close`.
Bodies of QUOTED-delimiter heredocs (<<'EOF') are data the shell never expands, so a test or a
memo that names the paths can still be written through Bash; an unquoted heredoc body is scanned.
Normal `modal` CLI commands (`modal run`, `modal volume`, `modal app`) and unrelated `.config`
entries (`gh`, `git`, …) stay untouched.

Calibration 2026-09-04: FN — every incident-shaped read in test_secret_path_guard.FIRES fires;
FP — 0 fires over 1,151 real Bash commands of the originating session and 2 over 4,570 across
12 sessions, both being the commands that wrote this guard with the paths in an unquoted context.
"""

from __future__ import annotations

import re

from lib_bash_cmd_strip import strip_quoted_heredocs

SECRET_PATHS: tuple[str, ...] = (
    ".config/sops/age",  # keys.txt lives here; the directory is the unit
    ".config/secrets",
    "sops/age",  # `cd ~/.config && cat sops/age/keys.txt`
    ".modal.toml",  # live Modal token IDs/secrets; `modal` CLI reads it directly
)

HOLDOUT_PATHS: tuple[str, ...] = (
    "hidden-v2",
    "step6-judge",
    "holdout-judge",
    "JUDGE.md",
    ".cache/genome-engine/heldout",
    "experiments/boundary_holdout",
    "experiments/cp3_close",
)

PROTECTED_PATHS: tuple[str, ...] = SECRET_PATHS + HOLDOUT_PATHS

# A glob metacharacter directly in the `.config` child segment: `.config/sec*`, `.config/*`,
# `.config/s?crets`, `.config/[s]ecrets`. `.config/gh/*` does NOT match (child is `gh`).
_CONFIG_CHILD_GLOB = re.compile(r"\.config/[A-Za-z0-9_.-]*[*?\[]", re.IGNORECASE)

# A glob targeting the `.modal*` dotfile (`~/.modal*`, `.modal.to*`), never matching `modal` CLI.
_MODAL_DOTFILE_GLOB = re.compile(r"(?<![\w.-])\.modal[A-Za-z0-9_.-]*[*?\[]", re.IGNORECASE)

# One-hop indirection: `.config` is named and `secrets/` is later used as a directory
# (`cd ~/.config && cat secrets/x`). `rg secrets scripts/` has no `secrets/`; a repo's
# `docs/secrets/` has no `.config`; only both together is refused.
_INDIRECT_SECRETS_DIR = re.compile(r"(?<![\w.-])secrets/", re.IGNORECASE)


def offending_secret_path(text: str) -> str | None:
    """Return the protected token found in ``text`` (a shell command or a tool path), else None."""
    if not text:
        return None
    text = strip_quoted_heredocs(text)
    lower = text.lower()
    for token in PROTECTED_PATHS:
        if token.lower() in lower:
            return token
    match = _CONFIG_CHILD_GLOB.search(text)
    if match:
        return match.group(0)
    match = _MODAL_DOTFILE_GLOB.search(text)
    if match:
        return match.group(0)
    if ".config" in lower and _INDIRECT_SECRETS_DIR.search(text):
        return "secrets/"
    return None


def reason(token: str, tool: str = "Bash") -> str:
    if token in HOLDOUT_PATHS:
        return (
            f"BLOCKED: {tool} would touch a protected holdout path ({token!r}). "
            "Held-out evaluation paths (hidden-v2, step6-judge, holdout-judge, JUDGE.md, "
            ".cache/genome-engine/heldout, experiments/boundary_holdout, experiments/cp3_close) "
            "are strictly fenced from agent tool reads — an inspected holdout cannot be un-seen. "
            "Writing a file that merely NAMES these paths is fine through the Write tool or a "
            "quoted-delimiter heredoc (<<'EOF')."
        )
    return (
        f"BLOCKED: {tool} would touch a protected secret store ({token!r}). The operator's "
        "SOPS age key (~/.config/sops/age/keys.txt), ~/.config/secrets/, and ~/.modal.toml are "
        "never read into an agent transcript — a dumped secret cannot be un-read. Decrypt with the "
        "tool that owns the key (`sops -d file`) or invoke the `modal` CLI directly without reading "
        "~/.modal.toml; if a task truly needs the key material, it is the operator's to handle. "
        "Writing a file that merely NAMES these paths is fine through the Write tool or a "
        "quoted-delimiter heredoc (<<'EOF'). This deterministic hook replaced the settings.json "
        "Read() deny rules on 2026-09-04 because those made the permission classifier stop for a "
        "human on every unresolvable read path."
    )
