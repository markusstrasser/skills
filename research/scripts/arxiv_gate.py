"""Machine-wide pacing for arXiv OAI, Atom and query clients (stdlib only).

Canonical source: frontier/src/frontier/arxiv_gate.py. The standalone citation
script and research-mcp vendor this module. Frontier tests check for drift.
"""
import fcntl
import hashlib
import json
import math
import os
import re
import time
import xml.etree.ElementTree as ET
from contextlib import contextmanager
from email.utils import parsedate_to_datetime
from pathlib import Path

ROOT = Path.home() / ".cache" / "frontier"


def retry_delay(error, default):
    response = getattr(error, "response", error)
    value = (getattr(response, "headers", None) or {}).get("Retry-After", "").strip()
    if value.isdecimal():
        return float(value) or default
    try:
        return max(0, parsedate_to_datetime(value).timestamp() - time.time()) or default
    except (TypeError, ValueError, OverflowError):
        return getattr(error, "retry_after", None) or default


@contextmanager
def slot(service, *, interactive=False):
    """Serialize from request start through body read. Back off across process restarts."""
    ROOT.mkdir(parents=True, exist_ok=True)
    with (ROOT / "arxiv-request.lock").open("a+") as gate:
        fcntl.flock(gate, fcntl.LOCK_EX | (fcntl.LOCK_NB if interactive else 0))
        gate.seek(0)
        state = json.loads(gate.read() or "0")
        if isinstance(state, (int, float)):
            state = {"next": state}  # Preserve an outstanding Retry-After from the previous gate.
        wait = max(state["next"], state.get(service, {}).get("until", 0)) - time.time()
        if wait > (3 if interactive else 60):
            raise BlockingIOError(f"arXiv {service} cooldown, {math.ceil(wait)}s left")
        if wait > 0:
            time.sleep(wait)
        delay = 3.0
        try:
            yield
        except Exception as exc:
            response = getattr(exc, "response", None)
            code = getattr(response, "status_code", None) or getattr(exc, "code", None)
            if code in (429, 503):
                # A server throttle applies to all legacy APIs on this machine.
                failures = min(6, state.get("throttles", 0) + 1)
                state["throttles"] = failures
                delay = max(delay, retry_delay(exc, 60 * 2**(failures-1)))
            elif code is None or code in (500, 502, 504):
                # A stalled endpoint need not disable the independent daily feed.
                failures = min(6, state.get(service, {}).get("failures", 0) + 1)
                state[service] = {"failures": failures, "until": time.time() + 60 * 2**(failures-1)}
            raise
        else:
            state.pop(service, None)
            state.pop("throttles", None)
        finally:
            state["next"] = time.time() + delay
            gate.seek(0)
            gate.truncate()
            gate.write(json.dumps(state))
            gate.flush()


def query(aid, fetch):
    """Both export clients use id_list. Cache only a matching, nonempty paper response."""
    directory = ROOT / "arxiv-queries"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / (hashlib.sha256(aid.encode()).hexdigest() + ".xml")
    with path.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if path.is_file() and time.time() - path.stat().st_mtime < 12 * 3600:
            return path.read_bytes()
        with slot("query"):
            raw = fetch()
        try:
            entry = ET.fromstring(raw).find("{http://www.w3.org/2005/Atom}entry")
        except ET.ParseError:
            return raw
        if entry is not None and entry.findtext("{*}title", "").strip():
            found = entry.findtext("{*}id", "").split("/abs/")[-1]
            if found == aid or re.sub(r"v\d+$", "", found) == aid:
                part = path.with_suffix(f".{os.getpid()}.tmp")
                part.write_bytes(raw)
                part.replace(path)
        return raw
