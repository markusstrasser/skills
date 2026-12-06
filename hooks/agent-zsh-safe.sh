#!/usr/bin/env zsh
# agent-zsh-safe.sh — zsh footgun & env-layer fixes for agent shells (Claude Code / Antigravity / Codex / Cursor).
#
# Sourced twice:
#   ~/.zshenv (phase=env) — unset nomatch, export PYTHONUNBUFFERED + GIT_CONFIG_GLOBAL before .zshrc
#   ~/.zshrc end (phase=rc) — unalias short names after .zshrc defines them
#
# Fixes (30d agentlogs): nomatch on empty globs (~214), alias t/dl vs function defs (~20),
# buffered python stdout in bg shells, and difft external diff in non-interactive git diff/show/log.

_agent_shell=0
[[ "${TERM:-}" == "dumb" ]] && _agent_shell=1
[[ "${TERM_PROGRAM:-}" == "cursor" ]] && _agent_shell=1
[[ -n "${CLAUDE_CODE:-}${CLAUDECODE:-}${CLAUDE_CODE_SESSION_ID:-}${CLAUDE_SESSION_ID:-}" ]] && _agent_shell=1
[[ -n "${ANTIGRAVITY_AGENT:-}${ANTIGRAVITY_CONVERSATION_ID:-}" ]] && _agent_shell=1
[[ -n "${CODEX_THREAD_ID:-}${CODEX_CI:-}${CODEX_SANDBOX:-}" ]] && _agent_shell=1

_phase="${AGENT_ZSH_SAFE_PHASE:-env}"

case "$_phase" in
  env)
    if (( _agent_shell )); then
      unsetopt nomatch 2>/dev/null
      export AGENT_SHELL=1
      export PYTHONUNBUFFERED=1
      [[ -z "${GIT_CONFIG_GLOBAL:-}" && -f "$HOME/.claude/agent-env.gitconfig" ]] && export GIT_CONFIG_GLOBAL="$HOME/.claude/agent-env.gitconfig"
    else
      unset AGENT_SHELL 2>/dev/null
    fi
    ;;
  rc)
    if (( _agent_shell || ${AGENT_SHELL:-0} )); then
      unalias t dl tree treed 2>/dev/null
    fi
    ;;
esac

unset _agent_shell _phase
