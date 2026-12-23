"""Fetch a bounded set of association leads. Only explicit public seeds leave this host."""

import argparse
import fcntl
import hashlib
import json
import os
import random
import re
import subprocess
import tempfile
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from itertools import zip_longest
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

PERSONAL = Path.home() / "Projects/personal/justfile"
STORIES = Path(__file__).with_name("myths.jsonl").resolve()
INDEX = Path.home() / ".cache" / "taste" / "myths"


def myths(brief, count):
    """Retrieve the event first. Its editorial scene never enters the query vector."""
    root = INDEX / hashlib.sha256(STORIES.read_bytes()).hexdigest()
    root.mkdir(parents=True, exist_ok=True)

    def emb(*args):
        result = subprocess.run(
            ["emb", *map(str, args)],
            cwd=STORIES.parent,
            check=False,
            env={**os.environ, "HF_HUB_OFFLINE": "1", "UV_OFFLINE": "1"},
            capture_output=True,
            text=True,
            timeout=150,
        )
        if result.returncode:
            raise RuntimeError(result.stderr[-450:] or result.stdout[-450:])
        return result.stdout

    with (root / "build.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if not (root / "current.json").is_file():
            emb("embed", STORIES, "-o", root)
    rows = json.loads(emb("search", root, "-k", count, "--json", "--", brief))
    if not rows or any(
        not r["metadata"]["scene"] or not r["metadata"]["url"] for r in rows
    ):
        raise ValueError("Missing story or scene in the local myth index")
    return rows


def follow_stories(data, limit):
    """Leave distinct story routes inspectable even if two of them find the same image."""
    routes = {
        "via/" + r["id"]: (local, "media-search", r["metadata"]["scene"], limit)
        for r in data["myths"]["rows"]
    }
    if routes:
        data.update(collect(routes))


def local(kind, query, limit):
    args = ["--json"] if kind == "taste" else ["--sources", "twitter,pinterest"]
    result = subprocess.run(
        ["just", "-f", str(PERSONAL), kind, query, "-k", str(limit), *args],
        env={**os.environ, "HF_HUB_OFFLINE": "1", "UV_OFFLINE": "1", "UV_NO_SYNC": "1"},
        capture_output=True,
        text=True,
        check=False,
        timeout=150,
    )
    if result.returncode:
        raise RuntimeError(result.stderr[-500:])
    if kind == "taste":
        return [
            r
            for r in json.loads(result.stdout)
            if r["source"] in {"twitter", "pinterest"}
        ]
    rows = []
    for line in result.stdout.splitlines():
        score, source, path = line.split(maxsplit=2)
        if source not in {"[twitter]", "[pinterest]"} or not path.startswith(
            "source://"
        ):
            raise ValueError("Unexpected media search record")
        rows.append(
            {"similarity": float(score), "source": source[1:-1], "canonical_path": path}
        )
    return rows


def slug(value):
    parts = urlsplit(value)
    if parts.scheme and (
        parts.scheme != "https" or parts.netloc not in {"www.are.na", "are.na"}
    ):
        raise argparse.ArgumentTypeError("Use an Are.na channel URL or slug")
    name = parts.path.rstrip("/").split("/")[-1] if parts.scheme else value
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", name):
        raise argparse.ArgumentTypeError("Invalid channel slug")
    return name


def public_seed(value):
    u = urlsplit(value)
    if (
        u.scheme != "https"
        or u.netloc
        not in {"iiif.wellcomecollection.org", "upload.wikimedia.org", "images.are.na"}
        or u.query
        or u.fragment
        or not u.path.strip("/")
    ):
        raise argparse.ArgumentTypeError(
            "Supply a public Wellcome, Wikimedia or Are.na image URL without query parameters"
        )
    return value


def pace():
    path = Path(tempfile.gettempdir()) / f"taste-{os.getuid()}-api.are.na.lock"
    with path.open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        lock.seek(0)
        elapsed = time.monotonic() - float(lock.read() or 0)
        if 0 <= elapsed < 1:
            time.sleep(1 - elapsed)
        lock.seek(0)
        lock.truncate()
        lock.write(str(time.monotonic()))


def arena(path):
    request = Request(
        "https://api.are.na/v3/" + path, headers={"User-Agent": "taste/1.0"}
    )
    for attempt in range(3):
        pace()
        delay = 2**attempt + random.random()
        try:
            with urlopen(request, timeout=18) as response:
                return json.load(response)["data"]
        except HTTPError as exc:
            reason = exc.read(500).decode(errors="replace")
            if (exc.code != 429 and exc.code < 500) or attempt == 2:
                hint = " Check the User-Agent and access." if exc.code == 403 else ""
                raise RuntimeError(f"Are.na HTTP {exc.code} {reason}{hint}") from exc
            after = exc.headers.get("Retry-After")
            if after:
                seconds = (
                    float(after)
                    if after.isdigit()
                    else (
                        parsedate_to_datetime(after) - datetime.now(UTC)
                    ).total_seconds()
                )
                if seconds > 60:
                    raise RuntimeError(
                        f"Are.na requests a later retry in {seconds:.0f}s"
                    ) from exc
                delay = max(delay, seconds)
        except (URLError, TimeoutError):
            if attempt == 2:
                raise
        time.sleep(delay)


def channel(name, limit):
    rows = arena(f"channels/{name}/contents?per={limit}")
    return [
        {
            "title": b.get("title"),
            "description": ((b.get("description") or {}).get("plain") or "")[:300],
            "image": b["image"]["medium"]["src"],
            "source": f"https://www.are.na/block/{b['id']}",
            "origin": (b.get("source") or {}).get("url"),
        }
        for b in rows
        if b["type"] == "Image"
        and ((b.get("image") or {}).get("medium") or {}).get("src")
    ]


def connected(block, limit):
    return [
        {"title": c["title"], "slug": c["slug"]}
        for c in arena(f"blocks/{block}/connections?per={limit}")
        if c["type"] == "Channel"
    ]


# Only public result-page links are leads. Never persist Google's session URL or HTML.
LENS = r"""(() => {
 if (/unusual traffic|not a robot|before you continue to google/i.test(document.body.innerText)
     || location.pathname.startsWith('/sorry')) return {blocked:true};
 const rows = new Map();
 for (const a of document.querySelectorAll('a[href^="https://"]')) {
   const u = new URL(a.href), img = a.querySelector('img');
   if (!img || img.getBoundingClientRect().width < 60 || /(^|\.)(google\.[a-z.]+|googleusercontent\.com|gstatic\.com)$/.test(u.hostname)) continue;
   rows.set(a.href, {source:a.href,title:(img.alt || a.innerText).slice(0,180)});
 }
 return {rows:[...rows.values()]};
})()"""


def lens(seed, limit):
    session = "taste-" + uuid.uuid4().hex[:12]

    def browser(*args):
        return subprocess.run(
            ["agent-browser", "--session", session, *args],
            capture_output=True,
            text=True,
            check=True,
            timeout=35,
        ).stdout

    try:
        browser("open", "https://images.google.com/")
        browser("find", "role", "button", "click", "--name", "Search by image")
        field = 'input[placeholder="Paste image link"]'
        browser("wait", field)
        browser("fill", field, public_seed(seed))
        browser("press", "Enter")
        browser("wait", "4300")
        page = json.loads(browser("eval", LENS))
        if page.get("blocked"):
            raise RuntimeError("Lens challenge or consent required")
        return page["rows"][:limit]
    finally:
        browser("close")


def collect(jobs):
    results = {}
    with ThreadPoolExecutor(max_workers=5) as pool:
        active = {name: pool.submit(fn, *args) for name, (fn, *args) in jobs.items()}
        for name, task in active.items():
            try:
                rows = task.result()
                if not rows:
                    raise ValueError("No usable leads in this window")
                results[name] = {"rows": rows}
            except (
                RuntimeError,
                OSError,
                subprocess.SubprocessError,
                ValueError,
                LookupError,
                TypeError,
                AttributeError,
            ) as exc:
                results[name] = {"rows": [], "error": str(exc)[:500]}
    return results


def identity(value):
    """Collapse reposted links to a single source post, pin or block."""
    u = urlsplit(value)
    host = u.hostname or ""
    if host in {"x.com", "twitter.com", "www.x.com", "www.twitter.com"}:
        match = re.search(r"/status/(\d+)", u.path)
        if match:
            return "x/" + match[1]
    if host in {"www.pinterest.com", "pinterest.com"}:
        match = re.search(r"/pin/(\d+)", u.path)
        if match:
            return "pin/" + match[1]
    if host in {"media.pinterest", "media.twitter_media"} and u.scheme == "source":
        match = re.search(r"/by_post/(\d+)/|/pinterest_(\d+)\.", u.path)
        if match:
            return ("x/" + match[1]) if match[1] else ("pin/" + match[2])
    return value.rstrip("/")


def exclude(data, seen):
    keys = {identity(url) for url in seen}
    for result in data.values():
        rows = result["rows"]
        kept = [
            r
            for r in rows
            if identity(r.get("canonical_path") or r.get("source") or "") not in keys
        ]
        result.update(rows=kept, excluded=len(rows) - len(kept))


def merge_visual(results, limit):
    """Combine two CLIP rankings within one budget. Keep partial failures explicit."""
    names = ("subject", "visual")
    if any("error" in results[name] for name in names):
        return
    rows, seen = [], set()
    for pair in zip_longest(*(results[name]["rows"] for name in names)):
        for origin, item in zip(names, pair, strict=True):
            if item and item["canonical_path"] not in seen:
                seen.add(item["canonical_path"])
                rows.append({**item, "matched_by": origin})
    subject = results.pop("subject")
    visual = results["visual"]
    visual["rows"] = rows[:limit]
    visual["excluded"] += subject["excluded"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("brief", help="Local description search")
    parser.add_argument(
        "--myths",
        type=int,
        choices=range(1, 4),
        help="Search this many sourced stories and run one local visual search per story",
    )
    parser.add_argument("--visual", help="Concrete local CLIP query, defaults to brief")
    parser.add_argument(
        "--subject", help="Additional short subject or motif for local CLIP"
    )
    parser.add_argument("--channel", action="append", type=slug, default=[])
    parser.add_argument(
        "--connections", type=int, help="Are.na block ID for related channels"
    )
    parser.add_argument(
        "--lens", type=public_seed, help="Explicit public reference sent to Google"
    )
    parser.add_argument(
        "--limit",
        type=int,
        required=True,
        help="1–80 records per source or channel page",
    )
    parser.add_argument(
        "--seen", type=Path, help="Prior JSON array of public source URLs"
    )
    parser.add_argument("--output", type=Path, required=True, help="Private local JSON")
    args = parser.parse_args()
    k = args.limit
    if not 1 <= k <= 80:
        parser.error("--limit must be in 1..80")
    if args.output.exists():
        parser.error("Choose a fresh --output path")
    seen = json.loads(args.seen.read_text()) if args.seen else []
    if not isinstance(seen, list) or not all(
        isinstance(x, str) and x.startswith("https://") for x in seen
    ):
        parser.error("--seen expects a JSON array of https:// source URLs")
    jobs = {
        "descriptions": (local, "taste", args.brief, k),
        "visual": (local, "media-search", args.visual or args.brief, k),
    }
    if args.subject and args.subject != (args.visual or args.brief):
        jobs["subject"] = (local, "media-search", args.subject, k)
    if args.myths:
        jobs["myths"] = (myths, args.brief, args.myths)
    for name in args.channel:
        jobs[f"channel/{name}"] = (channel, name, k)
    if args.connections:
        jobs[f"connections/{args.connections}"] = (connected, args.connections, k)
    if args.lens:
        jobs["lens"] = (lens, args.lens, k)
    data = collect(jobs)
    if args.myths:
        follow_stories(data, k)
    exclude(data, seen)
    if "subject" in data:
        merge_visual(data, k)
    with args.output.open("x") as out:
        json.dump(data, out, indent=2, ensure_ascii=False)
    for key, result in data.items():
        status = (
            "[DEGRADED] " + result["error"]
            if "error" in result
            else str(len(result["rows"]))
        )
        print(key, status)
    print("Saved", args.output)
    return int(any("error" in result for result in data.values()))


if __name__ == "__main__":
    raise SystemExit(main())
