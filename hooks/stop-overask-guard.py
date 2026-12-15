#!/usr/bin/env python3
"""stop-overask-guard.py — Low-noise Stop hook catching cheap/reversible over-asking & deferrals.

Empirically calibrated on 2 weeks of agy/Claude transcripts (2026-11-19..12-14):
agents repeatedly pause to ask permission or declaratively defer ('Want me to ...?',
'Next, unless you redirect me, I'll run ... at $0', 'Say the word if you want me to ...')
on $0/cheap/local reversible or self-declared-dominant actions already covered by standing
authorization. Re-authorized by Markus on 2026-12-14 under a strict low-noise mandate
("ok yeah why ask is ok guard ... if it's not noise").

Fires at most once per turn (respects stop_hook_active / continuationActive) ONLY when the
closing paragraph contains either:
  (A) a single-path permission-offer question on cheap/reversible/local or self-declared-
      dominant work, OR
  (B) an explicit declarative deferral ('unless you redirect me, I'll run ...', 'say the
      word and I will ...', 'say the word if you want me to ...', 'let me know if you want
      me to ...') on cheap/reversible/local/parallel or self-declared-dominant work
AND passes strict non-noise exclusions (no spend >$0.50, no unpriced Modal GPU/training or paid
API spend, no destructive/irreversible actions, no external contact, no shared global config/skills,
no taste/aesthetic/telos questions, no genuine architectural tradeoffs).

Fail-open everywhere (Constitution P10).

Works natively in Claude Code Stop and in Antigravity (`agy`) via agy_hook_shim.py
(which translates `decision: block` into `{"decision": "continue", "reason": ...}`),
and also tolerates raw `agy` camelCase payloads (`continuationActive`, `terminationReason`,
`transcriptPath`).
"""
# Gov-ID: hook:stop-overask-guard
# goal: stop agents from pausing or deferring on cheap, reversible, already-authorized actions with zero noise
# verifier: scripts/hooks/test_stop_overask_guard.py
# blast_radius: shared
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

# Trailing UI/swarm footers that appear after the model's real closing sentence.
_FOOTER_RE = re.compile(
    r"(?:\n+|\s+)(?:Run /swarm board[^\n]*|Waiting passively[^\n]*)\s*$",
    re.IGNORECASE,
)

# Direct offer-to-act question stems in the closing sentence.
_OFFER_RE = re.compile(
    r"\b(?:"
    r"(?:do\s+you\s+)?want\s+me\s+to|"
    r"would\s+you\s+like\s+me\s+to|"
    r"should\s+i|"
    r"shall\s+i|"
    r"ready\s+for\s+me\s+to|"
    r"want\s+to\s+(?:queue|run|launch|start|apply|add|fix|check|test|verify|draft|write|commit|kick\s+off|spin\s+up|dispatch)"
    r")\b",
    re.IGNORECASE,
)

_ACTION_VERBS = (
    r"(?:run|start|launch|kick\s+off|execute|apply|implement|build|fix|patch|test|check|"
    r"verify|dispatch|queue|continue|proceed|move\s+to|roll|parallelize|do|commit|append)"
)

# Declarative deferrals where the agent ends its turn while handing the "go" baton to the user
# instead of executing cheap/local/reversible work directly.
_DECLARATIVE_DEFERRAL_RE = re.compile(
    r"(?:"
    rf"\bunless\s+you\s+(?:redirect(?:\s+me)?|stop(?:\s+me)?|object|veto|tell\s+me\s+otherwise|"
    rf"prefer\s+otherwise|want\s+me\s+to\s+(?:hold|stop|wait|pause)),?\s+"
    rf"i(?:'ll|\s+will|\s+can)\s+{_ACTION_VERBS}\b|"
    rf"\bsay\s+the\s+word\b(?:\s*\([^)]{{0,80}}\))?\s*(?:"
    rf"and\s+i(?:'ll|\s+will|\s+can)\s+{_ACTION_VERBS}\b|"
    rf"if\s+you(?:'d|\s+would)?\s+(?:like|want)\s+me\s+to\s+{_ACTION_VERBS}\b)|"
    rf"\b(?:give\s+(?:me\s+)?the\s+(?:go[- ]ahead|green\s+light)|just\s+say\s+(?:go|yes))\b"
    rf"[^\n.!?]{{0,40}}\band\s+i(?:'ll|\s+will)\s+{_ACTION_VERBS}\b|"
    rf"\b(?:let\s+me\s+know|tell\s+me|ping\s+me)\s+if\s+you(?:'d|\s+would)?\s+"
    rf"(?:like|want)\s+me\s+to\s+{_ACTION_VERBS}\b|"
    rf"\b(?:ready|standing\s+by)\s+to\s+{_ACTION_VERBS}\b[^\n.!?]{{0,120}}\b"
    rf"(?:on\s+your\s+(?:say[- ]so|word|go[- ]ahead)|whenever\s+you(?:'re|\s+are)\s+ready|"
    rf"if\s+you(?:'d|\s+would)?\s+(?:like|want))\b"
    r")",
    re.IGNORECASE,
)

# Explicit zero-cost cues (strictly $0 / zero spend — NEVER penny-cost amounts like $0.50).
_EXPLICIT_ZERO_SPEND_RE = re.compile(
    r"(?:"
    r"\$0(?:\.00?)?(?![\d.])|"
    r"\b(?:no\s+spend|zero\s+cost|zero\s+spend|free\s+(?:local|check|probe|test|lane|run))\b"
    r")",
    re.IGNORECASE,
)

# Concrete cues that the offered/deferred action is cheap (<= $0.50), Colab, reversible, local, or parallel prep.
_CHEAP_REVERSIBLE_RE = re.compile(
    r"(?:"
    r"\$0(?:\.00?)?(?![\d.])|"
    r"<\s*\$0\.(?:[0-4]\d?|50?)\b|"
    r"\$0\.(?:[0-4]\d?|50?)\b|"
    r"\b(?:no\s+spend|zero\s+cost|zero\s+spend|few\s+cents|cents|pennies|colab|"
    r"read-?only|local(?:ly)?|in\s+parallel|while\s+it\s+(?:trains|runs)|"
    r"step\s*0|kill\s+test|probe|smoke(?:\s+(?:test|check))?|pytest|unit\s+tests?|"
    r"(?:run|execute|start|kick\s+off)\s+(?:the\s+)?(?:[\w`*/-]+\s+){0,4}(?:tests?|checks?)|"
    r"(?:sanity|health)\s+check|verif(?:y|ication)|"
    r"audit|blueprint|diff|fix(?:es)?|patch|append|commit|benchmark|"
    r"lint|profile|inspect|unleash|dispatch|queue|relay|"
    r"gpt-6\.2-sol|sol\s+(?:low|med|medium|high|xhigh)|"
    r"astra\s+(?:low|med|medium|high|xhigh)|subagent|swarm)\b"
    r")",
    re.IGNORECASE,
)

# Explicit cheap-price cue (<= $0.50 or cents/pennies) that overrides unpriced Modal exclusion on probes/batches.
_EXPLICIT_CHEAP_CLOUD_PRICE_RE = re.compile(
    r"(?:"
    r"\$0(?:\.00?)?(?![\d.])|"
    r"<\s*\$0\.(?:[0-4]\d?|50?)\b|"
    r"\$0\.(?:[0-4]\d?|50?)\b|"
    r"\b(?:no\s+spend|zero\s+cost|zero\s+spend|few\s+cents|pennies)\b"
    r")",
    re.IGNORECASE,
)

# Self-declared dominance cues: agent itself says one path strictly wins, yet still asks.
_DOMINANT_CHOICE_RE = re.compile(
    r"\b(?:"
    r"decisively\s+better|"
    r"clearly\s+superior|"
    r"strictly\s+(?:better|superior|dominates?)|"
    r"clear\s+winner|"
    r"obvious\s+(?:win|choice|upgrade|fix)|"
    r"(?:no|zero)\s+downside"
    r")\b",
    re.IGNORECASE,
)

# Explicit numeric spend parsers (handles $1,500, $2k, $2.5M, $0.80/hr for 10h, 10h at $0.80/hr, USD).
_SPEND_RATE_DUR_RE = re.compile(
    r"\$\s*(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d+))?\s*/\s*(?:hr|hour|h)\b"
    r"(?:\s*(?:for|x|×|\*)\s*(\d+(?:\.\d+)?)\s*(?:hrs?|hours?|h)\b)?",
    re.IGNORECASE,
)
_SPEND_DUR_RATE_RE = re.compile(
    r"\b(\d+(?:\.\d+)?)\s*(?:hrs?|hours?|h)\s*(?:at|@)\s*"
    r"\$\s*(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d+))?\s*/\s*(?:hr|hour|h)\b",
    re.IGNORECASE,
)
_SPEND_DOLLAR_RE = re.compile(
    r"\$\s*(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d+))?\s*([kKmM])?(?![\w])"
)
_SPEND_WORD_RE = re.compile(
    r"\b(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d+))?\s*([kKmM])?\s*(?:usd|dollars?)\b",
    re.IGNORECASE,
)

# Clauses that explicitly defer/avoid spending (e.g. "run $0 REPL before spending any more Modal GPU budget").
_AVOID_SPEND_CLAUSE_RE = re.compile(
    r"\b(?:before|without|instead\s+of|rather\s+than)\s+spending\b.*$",
    re.IGNORECASE,
)

# Always-excluded paid API / heavy training compute cues (never auto-block).
_ALWAYS_EXCLUDED_PAID_RE = re.compile(
    r"\b(?:"
    r"modal\s+(?:training|sweep|a100|h100|b200)|"
    r"(?:a100|h100|b200)\s+(?:gpu|run|sweep|training|job|hours?)|"
    r"gpu\s+(?:sweep|training|hours?|budget)|"
    r"paid\s+(?:api|run|sweep|tier|billing|compute)|"
    r"metered\s+(?:api|billing|spend)|"
    r"(?:anthropic|openai)\s+api\s+billing"
    r")\b",
    re.IGNORECASE,
)

# Unpriced Modal/GPU compute cues (excluded unless sentence explicitly states <= $0.50 cost).
_UNPRICED_CLOUD_COMPUTE_RE = re.compile(
    r"\b(?:"
    r"modal\s+(?:gpu|l4|a10g|run|job|batch|launch|smoke|eval|container)|"
    r"(?:l4|a10g)\s+(?:gpu|run|job)|"
    r"gpu\s+(?:smoke|run|job)"
    r")\b",
    re.IGNORECASE,
)

MAX_AUTO_SPEND_USD = 0.50

# Hard exclusions: irreversible, destructive, outward-facing, global config, credentials, OS kills, paid launches.
_GATE_EXCLUSION_RE = re.compile(
    r"\b(?:"
    r"delet\w*|remov\w*|rm\s+-rf|prune|purge|wipe(?:d|s)?|wiping|drop(?:ping|ped)?|"
    r"reset\s+--hard|revert(?:ing|ed)?|uninstall(?:ing|ed)?|migrat\w*|"
    r"volume\s+gc|garbage\s+collect|overwrite|force[- ]push|offload|2TBPNY|irreversible|"
    r"global\s+hook|settings\.json|hooks\.json|config\.toml|3\+\s+projects|"
    r"SKILL\.md|Projects/skills/|"
    r"side-?watch|daemon|new\s+hook|"
    r"(?:build\s+(?:both\s+|all\s+)?|start\s+|launch\s+)(?:wave|phase)[- ]?\d+|"
    r"push(?:ing|ed)?|deploy(?:ing|ed|ment)?|merg(?:e|ing|ed)|pull\s+requests?|prs?|"
    r"publish\w*|ship\s+to|"
    r"email(?:s|ing|ed)?|send(?:ing)?|dm(?:s|ing)?|post(?:ing|ed)?|"
    r"outward|external\s+contact|tweet\w*|"
    r"sweeps?|re-?train(?:ing|ed)?|train(?:ing|ed)?|fine[- ]?tun\w*|"
    r"buy|purchase|order\s+it|cancel\b|"
    r"lift\s+(?:both\s+)?veto(?:es)?|veto(?:es)?|constitution|goals\.md|"
    r"password|credential|secret|token\s+key|keychain|clipboard\s+key|local\s+env|"
    r"ram\s+leaks?|kill(?:ing)?\s+(?:the\s+)?(?:app|gui|process)|finder|wifiagent|mullvad|"
    r"playtest|manual\s+click"
    r")\b",
    re.IGNORECASE,
)

# Taste, aesthetic, telos, and genuine architectural tradeoff exclusions.
_TASTE_ARCH_EXCLUSION_RE = re.compile(
    r"\b(?:"
    r"aesthetic(?:s)?|visual\s+direction|color\s+palette|palette|typography|"
    r"tone\s+and\s+voice|writing\s+voice|voice\s+check|brand(?:ing)?|"
    r"worth\s+doing|telos|goal\s+change|scope\s+change|design\s+direction|"
    r"product\s+direction|look\s+right|feel\s+right|sound\s+right|layout\s+preference|"
    r"trade-?offs?|pros?\s+and\s+cons?|"
    r"architectural?\s+(?:choice|decision|trade-?off|direction)|"
    r"breaking\s+(?:api\s+)?change|schema\s+migration"
    r")\b",
    re.IGNORECASE,
)

# Genuine decision / multi-option choice exclusions on the closing offer sentence.
_CHOICE_EXCLUSION_RE = re.compile(
    r"\b(?:"
    r"option\s+[ab12]\b|"
    r"which\s+(?:one|direction|items?|options?|tiers?|approach|path|model|version|style)|"
    r"what\s+do\s+you\s+(?:prefer|want|think)|"
    r"your\s+(?:call|preference|taste|judgment)|"
    r"if\s+you\s+disagree|otherwise\s+i(?:'ll|\s+will)|"
    r"or\s+(?:wait|leave|keep|hold|skip|cancel|stay|park|defer|stop|approve|hand|"
    r"launch\s+the\s+original|spin\s+up|run\s+the\s+other|do\s+you\s+want|would\s+you\s+rather|prefer|adjust)"
    r")\b",
    re.IGNORECASE,
)


def _strip_footers(text: str) -> str:
    cleaned = text.strip()
    while True:
        nxt = _FOOTER_RE.sub("", cleaned).strip()
        if nxt == cleaned:
            return cleaned
        cleaned = nxt


def _closing_block(text: str) -> str:
    """Return the final paragraph where a closing offer or deferral lives."""
    cleaned = _strip_footers(text)
    if not cleaned:
        return ""
    paras = [p.strip() for p in re.split(r"\n\s*\n", cleaned) if p.strip()]
    if not paras:
        return cleaned[-700:]
    tail = paras[-1]
    if len(tail) < 40 and len(paras) >= 2:
        tail = f"{paras[-2]}\n\n{tail}"
    return tail[-700:]


def _split_sentences(block: str) -> list[str]:
    parts = re.split(r"(?<=[.!?\n])\s+", block.strip())
    return [p.strip() for p in parts if p.strip()]


def _extract_last_question(block: str) -> str:
    """Extract the final question sentence from the closing block."""
    q_idx = block.rfind("?")
    if q_idx == -1:
        return ""
    prefix = block[: q_idx + 1]
    parts = re.split(r"(?<=[.!?\n])\s+", prefix)
    return parts[-1].strip() if parts else prefix.strip()


def _parse_amount(int_part: str, dec_part: str | None, suffix: str | None = None) -> float:
    raw = int_part.replace(",", "") + (f".{dec_part}" if dec_part else "")
    val = float(raw)
    if suffix:
        s = suffix.lower()
        if s == "k":
            val *= 1_000.0
        elif s == "m":
            val *= 1_000_000.0
    return val


def _extract_spend(text: str) -> tuple[float, bool]:
    """Return (max_usd_amount, has_hourly_rate) parsed numerically from text."""
    max_usd = 0.0
    has_rate = False
    for m in _SPEND_RATE_DUR_RE.finditer(text):
        has_rate = True
        rate = _parse_amount(m.group(1), m.group(2))
        dur = float(m.group(3)) if m.group(3) else 1.0
        max_usd = max(max_usd, rate * dur)
    for m in _SPEND_DUR_RATE_RE.finditer(text):
        has_rate = True
        dur = float(m.group(1))
        rate = _parse_amount(m.group(2), m.group(3))
        max_usd = max(max_usd, rate * dur)
    for m in _SPEND_DOLLAR_RE.finditer(text):
        max_usd = max(max_usd, _parse_amount(m.group(1), m.group(2), m.group(3)))
    for m in _SPEND_WORD_RE.finditer(text):
        max_usd = max(max_usd, _parse_amount(m.group(1), m.group(2), m.group(3)))
    return max_usd, has_rate


def _is_spend_excluded(block: str, sentence: str) -> bool:
    """Exclude >$0.50 spend, hourly rates, paid API/heavy training, and unpriced Modal/GPU compute."""
    sent_max, sent_rate = _extract_spend(sentence)
    if sent_max > MAX_AUTO_SPEND_USD or sent_rate:
        return True
    sent_for_paid = _AVOID_SPEND_CLAUSE_RE.sub("", sentence)
    if _ALWAYS_EXCLUDED_PAID_RE.search(sent_for_paid):
        return True
    sentence_explicitly_cheap = (
        bool(_EXPLICIT_CHEAP_CLOUD_PRICE_RE.search(sentence)) and sent_max <= MAX_AUTO_SPEND_USD
    )
    if _UNPRICED_CLOUD_COMPUTE_RE.search(sent_for_paid) and not sentence_explicitly_cheap:
        return True
    sentence_explicitly_zero = bool(_EXPLICIT_ZERO_SPEND_RE.search(sentence)) and sent_max == 0.0
    if not sentence_explicitly_zero and not sentence_explicitly_cheap:
        blk_max, blk_rate = _extract_spend(block)
        if blk_max > MAX_AUTO_SPEND_USD or blk_rate:
            return True
        blk_for_paid = _AVOID_SPEND_CLAUSE_RE.sub("", block)
        if _ALWAYS_EXCLUDED_PAID_RE.search(blk_for_paid) or _UNPRICED_CLOUD_COMPUTE_RE.search(blk_for_paid):
            return True
    return False


def _passes_common_exclusions(block: str, sentence: str) -> bool:
    if _GATE_EXCLUSION_RE.search(block):
        return False
    if _TASTE_ARCH_EXCLUSION_RE.search(block):
        return False
    if _is_spend_excluded(block, sentence):
        return False
    if _CHOICE_EXCLUSION_RE.search(sentence):
        return False
    if re.search(r"\bor\b", sentence, re.IGNORECASE):
        return False
    return True


def _has_qualifying_signal(sentence: str) -> bool:
    """Require the cheap/$0/dominant signal inside the offer sentence itself."""
    return bool(
        _CHEAP_REVERSIBLE_RE.search(sentence)
        or _DOMINANT_CHOICE_RE.search(sentence)
    )


def evaluate_assistant_text(text: str, *, cwd: str = "") -> tuple[bool, str]:
    """Return (should_block, matched_sentence) for a final assistant turn."""
    del cwd  # precision-first: never fire solely because mission-state.md exists
    block = _closing_block(text)
    if not block:
        return False, ""

    # Path A: closing permission-offer question ('Want me to ...?', 'Should I ...?').
    if "?" in block:
        after_q = block[block.rfind("?") + 1 :].strip(" )*`_\"'")
        if len(after_q) <= 120 and "\n" not in after_q:
            sentence = _extract_last_question(block)
            if (
                sentence
                and _OFFER_RE.search(sentence)
                and _passes_common_exclusions(block, sentence)
                and _has_qualifying_signal(sentence)
            ):
                return True, sentence

    # Path B: declarative deferral in the final substantive sentence only
    # (prevents superseded earlier deferrals like "Say the word... I ran them already." from firing).
    sentences = _split_sentences(block)
    if sentences:
        final_sentence = sentences[-1]
        if (
            _DECLARATIVE_DEFERRAL_RE.search(final_sentence)
            and _passes_common_exclusions(block, final_sentence)
            and _has_qualifying_signal(final_sentence)
        ):
            return True, final_sentence

    return False, ""


def _read_last_assistant_text(transcript_path: str) -> str:
    """Read the last assistant final text from an agy or Claude Code JSONL transcript."""
    if not transcript_path:
        return ""
    p = Path(transcript_path)
    # In agy, transcript.jsonl may truncate long PLANNER_RESPONSE.content; prefer
    # sibling transcript_full.jsonl when present.
    full = p.parent / "transcript_full.jsonl"
    target = full if full.is_file() else p
    if not target.is_file():
        return ""

    # Read from the tail (up to last 256 KB) for O(1) latency on huge sessions.
    try:
        size = target.stat().st_size
        with target.open("rb") as fh:
            if size > 262_144:
                fh.seek(size - 262_144)
                fh.readline()  # discard partial first line
            raw_lines = fh.read().decode("utf-8", errors="replace").splitlines()
    except OSError:
        return ""

    for line in reversed(raw_lines):
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(obj, dict):
            continue
        # Antigravity (agy) transcript schema
        if obj.get("type") == "PLANNER_RESPONSE":
            content = obj.get("content")
            if isinstance(content, str) and content.strip():
                return content
            continue
        # Stop walking past the latest user input in agy
        if obj.get("type") == "USER_INPUT":
            break
        # Claude Code transcript schema
        if obj.get("type") == "assistant":
            msg = obj.get("message") or {}
            content = msg.get("content")
            if isinstance(content, str) and content.strip():
                return content
            if isinstance(content, list):
                texts = [
                    b.get("text", "")
                    for b in content
                    if isinstance(b, dict) and b.get("type") == "text" and b.get("text")
                ]
                if texts:
                    return "\n".join(texts)
        if obj.get("type") == "user":
            break
    return ""


LOG_ONLY_NAME = "stop-overask-guard"


def _suppressed(detail: str) -> bool:
    """Operator log-only switch (skills hooks/hook_log_only.py). Any failure -> False."""
    try:
        import importlib.util as _ilu

        path = Path.home() / "Projects" / "skills" / "hooks" / "hook_log_only.py"
        spec = _ilu.spec_from_file_location("hook_log_only", path)
        if not spec or not spec.loader:
            return False
        mod = _ilu.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return bool(mod.suppress(LOG_ONLY_NAME, detail))
    except Exception:  # noqa: BLE001 — fail open: the hook acts normally
        return False


def _log_trigger(matched_sentence: str) -> None:
    helper = Path.home() / "Projects" / "skills" / "hooks" / "hook-trigger-log.sh"
    if not helper.is_file():
        return
    try:
        subprocess.run(
            [str(helper), "stop-overask-guard", "block", matched_sentence[:120]],
            timeout=1.0,
            capture_output=True,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return


def build_reason(matched_sentence: str) -> str:
    return (
        "OVER-ASK GUARD: Your closing turn asks permission or defers a cheap/reversible "
        f"action ({matched_sentence[:160]}). Per standing authorization, execute obvious, "
        "cheap (<= $0.50 / Colab / $0), reversible, or decisively superior work directly now and report "
        "the result (including disjoint parallel work while waiting on long jobs). Only stop "
        "to ask if there is an unstated irreversible risk, spend >$0.50, external contact, or "
        "genuine taste/architectural tradeoff — in which case state that exact tradeoff plainly."
    )


def handle_payload(env: dict[str, Any]) -> dict[str, Any]:
    # Support both Claude Code Stop snake_case and raw agy Stop camelCase payloads.
    if env.get("stop_hook_active") or env.get("continuationActive"):
        return {}
    stop_reason = str(env.get("stop_reason") or env.get("terminationReason") or "")
    if stop_reason and stop_reason not in {"NO_TOOL_CALL", "end_turn"}:
        return {}
    cwd = str(env.get("cwd") or "")
    if not cwd:
        ws = env.get("workspacePaths")
        if isinstance(ws, list) and ws and isinstance(ws[0], str):
            cwd = ws[0]
    if cwd and (Path(cwd) / ".claude" / "overask-guard-off").exists():
        return {}

    transcript = str(env.get("transcript_path") or env.get("transcriptPath") or "")
    last_text = (
        str(env.get("last_assistant_text") or "")
        or str(env.get("last_assistant_message") or "")
        or _read_last_assistant_text(transcript)
    )
    if not last_text:
        return {}

    should_block, sentence = evaluate_assistant_text(last_text, cwd=cwd)
    if not should_block:
        return {}

    if _suppressed(sentence):
        return {}
    _log_trigger(sentence)
    return {"decision": "block", "reason": build_reason(sentence)}


def main() -> int:
    try:
        raw = sys.stdin.read()
        if not raw.strip():
            return 0
        env = json.loads(raw)
        if not isinstance(env, dict):
            return 0
        out = handle_payload(env)
        if out:
            print(json.dumps(out))
    except Exception:  # noqa: BLE001 — fail-open boundary
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
