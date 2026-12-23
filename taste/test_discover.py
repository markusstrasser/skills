"""Positive controls for discovery without contacting external services."""

import argparse
import io
import json
import subprocess
from urllib.error import HTTPError

import pytest

from taste import discover as d


def test_channel_and_connections(monkeypatch):
    def fake(path):
        if path == "blocks/9/connections?per=3":
            return [{"type": "Channel", "slug": "scores", "title": "Scores"}]
        assert path == "channels/scores/contents?per=3"
        return [
            {"type": "Text"},
            {"type": "Image", "image": None},
            {
                "type": "Image",
                "id": 9,
                "title": "Trace",
                "description": None,
                "image": {"src": "empty", "medium": {"src": "preview"}},
            },
        ]

    monkeypatch.setattr(d, "arena", fake)
    name = d.slug("https://www.are.na/person/scores/?foo=bar")
    assert d.connected(9, 3)[0]["slug"] == name
    (item,) = d.channel(name, 3)
    assert item["image"] == "preview"
    assert item["source"] == "https://www.are.na/block/9"


def test_lens_is_opt_in_and_isolated(monkeypatch):
    seed = "https://iiif.wellcomecollection.org/image/example.jpg"
    for unsafe in [
        "file:///foo",
        "https://images.are.na.example/a",
        seed + "?token=1",
        "https://user@images.are.na/a",
        "https://localhost/test",
    ]:
        with pytest.raises(argparse.ArgumentTypeError):
            d.public_seed(unsafe)
    commands = []
    page = {
        "rows": [
            {"source": "https://example.org/1"},
            {"source": "https://example.org/2"},
        ]
    }

    def run(args, **kwargs):
        commands.append(args)
        return subprocess.CompletedProcess(args, 0, stdout=json.dumps(page))

    monkeypatch.setattr(d.subprocess, "run", run)
    assert d.lens(seed, 1) == page["rows"][:1]
    assert [c[-1] for c in commands if c[3] == "fill"] == [seed]
    page.update(blocked=True)
    result = d.collect({"lens": (d.lens, seed, 1), "local": (list, [1])})
    assert "challenge" in result["lens"]["error"]
    assert result["local"]["rows"] == [1]
    assert commands[-1][-1] == "close"


def test_prior_boards_match_posts_and_pins():
    fresh = {"canonical_path": "source://media.twitter_media/by_post/991/img.jpg"}
    records = {
        "visual": {
            "rows": [
                {"canonical_path": "source://media.twitter_media/by_post/99/movie.mp4"},
                {"canonical_path": "source://media.pinterest/Art/pinterest_87.jpg"},
                {"source": "https://www.are.na/block/2"},
                fresh,
            ]
        }
    }
    d.exclude(
        records,
        [
            "https://x.com/example/status/99?s=12",
            "https://www.pinterest.com/pin/87/",
            "https://www.are.na/block/2",
        ],
    )
    assert records["visual"] == {"rows": [fresh], "excluded": 3}


def test_rate_limit_and_denial(monkeypatch):
    sleeps = []

    def retry(*args, **kwargs):
        if not sleeps:
            raise HTTPError(
                "", 429, "", {"Retry-After": "12"}, io.BytesIO(b"slow down")
            )
        return io.BytesIO(b'{"data":[1]}')

    monkeypatch.setattr(d, "pace", lambda: None)
    monkeypatch.setattr(d.time, "sleep", sleeps.append)
    monkeypatch.setattr(d, "urlopen", retry)
    assert d.arena("blocks/1") == [1]
    assert sleeps == [12]

    def denied(*args, **kwargs):
        raise HTTPError("", 403, "", {}, io.BytesIO(b"access denied"))

    monkeypatch.setattr(d, "urlopen", denied)
    with pytest.raises(RuntimeError, match="403.*access denied.*User-Agent"):
        d.arena("blocks/1")


def test_two_visual_queries_share_one_budget():
    def result(ids):
        return {"rows": [{"canonical_path": p} for p in ids], "excluded": 0}

    data = {"subject": result("ab"), "visual": result("acdef")}
    d.merge_visual(data, 4)
    rows = data["visual"]["rows"]
    assert [row["canonical_path"] for row in rows] == list("abcd")
    assert [row["matched_by"] for row in rows] == [
        "subject",
        "subject",
        "visual",
        "visual",
    ]
    assert "subject" not in data
    data = {"subject": result("abd"), "visual": result("cde")}
    d.merge_visual(data, 3)
    assert [row["canonical_path"] for row in data["visual"]["rows"]] == list("acb")
    for failed, good in [("subject", "visual"), ("visual", "subject")]:
        data = {failed: {"error": "unavailable", "rows": []}, good: result("abc")}
        d.merge_visual(data, 3)
        assert data[good] == result("abc")
        assert data[failed]["error"] == "unavailable"
