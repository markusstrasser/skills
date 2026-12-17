"""Cross-process pacing and provider cooldowns (stdlib only).

Canonical source: frontier/src/frontier/request_gate.py. The standalone citation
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

# Local floors in seconds between starts, shared even across separate scan caches.
INTERVALS = {
    "api.semanticscholar.org": 1.1,
    "api.alphaxiv.org": 0.5,
    "api.openalex.org": 0.25,
    "eutils.ncbi.nlm.nih.gov": 0.4,
    "www.ebi.ac.uk": 0.5,
    "api.crossref.org": 0.5,
    "api.datacite.org": 0.5,
    "api.github.com": 0.25,
    "github.com": 0.2,
    "api2.openreview.net": 0.5,
    "api.scite.ai": 0.5,
    "datasets-server.huggingface.co": 0.5,
    "dblp.org": 1.0,
    "doi.org": 0.25,
    "kexue.fm": 0.5,
    "arctic-shift.photon-reddit.com": 3.0,
    "www.lesswrong.com": 1.0,
    "api.kaggle.com": 0.5,
    "api.biorxiv.org": 0.4,
    "api.osf.io": 0.5,
    "huggingface.co": 0.25,
    "hn.algolia.com": 0.25,
    "zenodo.org": 1.0,
    "crates.io": 1.0,
    "pypi.org": 0.2,
}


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
def provider(host, *, interval=None):
    """A slow provider cannot block unrelated APIs. Never persist URLs or credentials."""
    if host not in INTERVALS:
        yield
        return
    directory = ROOT / "provider-limits"
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / (host + ".lock")).open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        lock.seek(0)
        state = json.loads(lock.read() or "{}")
        gap = INTERVALS[host] if interval is None else interval
        wait = max(state.get("start", -gap) + gap, state.get("until", 0)) - time.time()
        if wait > 5:
            raise BlockingIOError(f"{host} cooldown after {state.get('reason', 'request')}, {math.ceil(wait)}s left")
        if wait > 0:
            time.sleep(wait)
        start = time.time()
        result = {"start": start, "requests": state.get("requests", 0) + 1}
        if "last_failure" in state:
            result["last_failure"] = state["last_failure"]
        try:
            yield
        except Exception as exc:
            response = getattr(exc, "response", exc)
            code = getattr(response, "status_code", None) or getattr(exc, "code", None)
            headers = getattr(response, "headers", None) or {}
            reset = 0
            github = host == "api.github.com"
            if github and headers.get("x-ratelimit-remaining") == "0":
                when = headers.get("x-ratelimit-reset", "")
                if when.isdecimal():
                    reset = int(when) - time.time() + 2
            if host == "api.openalex.org" and code == 429:
                seconds = headers.get("x-ratelimit-reset", "")
                if seconds.isdecimal():
                    reset = int(seconds)
            if host == "arctic-shift.photon-reddit.com" and code in (422, 429):
                seconds = headers.get("x-ratelimit-reset", "")
                if seconds.isdecimal():
                    reset = int(seconds) + 1
            throttle = (code == 429 or (code == 422 and host == "arctic-shift.photon-reddit.com")
                        or (github and code == 403 and (reset or headers.get("Retry-After"))))
            if throttle or code in (500, 502, 503, 504) or code is None:
                failures = min(6, state.get("failures", 0) + 1)
                delay = 60 * 2 ** (failures - 1) if throttle else (2, 30, 60, 120, 240, 480)[failures - 1]
                delay = max(reset, retry_delay(exc, delay))
                result.update(until=time.time() + delay, reason=code or "transport error", failures=failures)
                result["last_failure"] = {"at": time.time(), "reason": result["reason"]}
            raise
        finally:
            lock.seek(0)
            lock.truncate()
            lock.write(json.dumps(result))
            lock.flush()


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
        state["requests"] = state.get("requests", 0) + 1
        try:
            yield
        except Exception as exc:
            response = getattr(exc, "response", None)
            code = getattr(response, "status_code", None) or getattr(exc, "code", None)
            state["last_failure"] = {"at": time.time(), "reason": code or f"{service} transport error"}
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
