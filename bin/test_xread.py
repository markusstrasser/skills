"""xread must name a post or X Article from any URL form, render articles cleanly, and separate unavailable from transport failure."""

import importlib.machinery
import importlib.util
from pathlib import Path
import urllib.error

import pytest

loader = importlib.machinery.SourceFileLoader("xread", str(Path(__file__).with_name("xread")))
spec = importlib.util.spec_from_loader("xread", loader)
xread = importlib.util.module_from_spec(spec)
loader.exec_module(xread)


def post(identifier, text, **extra):
    return {
        "id": identifier,
        "url": f"https://x.com/a/status/{identifier}",
        "text": text,
        "author": {"screen_name": "a", "name": "A"},
        **extra,
    }


@pytest.mark.parametrize(
    "target",
    [
        "123",
        "https://x.com/a/status/123",
        "https://twitter.com/a/status/123?s=20",
        "https://x.com/i/web/status/123/photo/1",
        "https://fxtwitter.com/a/statuses/123",
        "https://x.com/a/article/123",
        "https://x.com/a/article/123?s=20",
        "https://x.com/a/articles/123",
        "https://x.com/i/article/123",
        "https://x.com/i/articles/123",
        "https://x.com/i/web/article/123",
        "https://twitter.com/a/article/123#section",
    ],
)
def test_post_id_accepts_status_and_article_url_forms(target):
    assert xread.post_id(target) == "123"


@pytest.mark.parametrize(
    "bad_target",
    [
        "https://x.com/a",
        "https://x.com/a/articles",
        "https://x.com/a/article/",
        "https://x.com/i/article/not-numeric",
        "https://x.com/a/article/123abc",
        "https://x.com/a/status/",
        "",
    ],
)
def test_post_id_rejects_invalid_and_non_id_urls(bad_target):
    with pytest.raises(ValueError):
        xread.post_id(bad_target)


def test_render_keeps_media_quote_and_note():
    status = post(
        "1",
        "hello",
        media={"all": [{"type": "photo", "url": "https://pbs.twimg.com/x.jpg"}]},
        community_note={"text": "context"},
        quote=post("2", "quoted line"),
    )
    output = xread.render({"status": status, "thread": [status]})
    assert "[photo] https://pbs.twimg.com/x.jpg" in output
    assert "Community note: context" in output
    assert "> quoted line" in output
    assert "Thread of" not in output


def test_render_article_blocks_entities_and_media():
    article = {
        "id": "999",
        "title": "Deep Systems Essay",
        "subtitle": "Why boundaries beat prose",
        "cover_media": {
            "media_id": "cov1",
            "media_info": {"original_img_url": "https://pbs.twimg.com/media/cover.jpg"},
        },
        "media_entities": [
            {
                "media_id": "m1",
                "media_info": {"original_img_url": "https://pbs.twimg.com/media/fig1.png"},
            }
        ],
        "content": {
            "blocks": [
                {"type": "header-two", "text": "Part I", "entityRanges": []},
                {
                    "type": "unstyled",
                    "text": "Read the paper here for details.",
                    "entityRanges": [{"key": 0, "offset": 9, "length": 10}],
                },
                {"type": "blockquote", "text": "Trust only measurements.", "entityRanges": []},
                {"type": "unordered-list-item", "text": "First bullet", "entityRanges": []},
                {"type": "unordered-list-item", "text": "Second bullet", "entityRanges": []},
                {"type": "ordered-list-item", "text": "Step one", "entityRanges": []},
                {"type": "ordered-list-item", "text": "Step two", "entityRanges": []},
                {"type": "atomic", "text": " ", "entityRanges": [{"key": 1, "offset": 0, "length": 1}]},
                {"type": "atomic", "text": " ", "entityRanges": [{"key": 2, "offset": 0, "length": 1}]},
                {"type": "atomic", "text": " ", "entityRanges": [{"key": 3, "offset": 0, "length": 1}]},
                {"type": "atomic", "text": " ", "entityRanges": [{"key": 4, "offset": 0, "length": 1}]},
            ],
            "entityMap": [
                {"key": "0", "value": {"type": "LINK", "data": {"url": "https://example.org/paper"}}},
                {"key": "1", "value": {"type": "DIVIDER", "data": {}}},
                {
                    "key": "2",
                    "value": {
                        "type": "MEDIA",
                        "data": {"mediaItems": [{"mediaId": "m1"}], "caption": "Figure 1"},
                    },
                },
                {"key": "3", "value": {"type": "MARKDOWN", "data": {"markdown": "```python\nx = 1\n```"}}},
                {"key": "4", "value": {"type": "TWEET", "data": {"tweetId": "4242"}}},
            ],
        },
    }
    status = post("2010751592346030461", "", article=article)
    output = xread.render({"status": status, "thread": [status]})
    assert "@a (A)" in output
    assert "https://x.com/a/status/2010751592346030461" in output
    assert "Article: Deep Systems Essay" in output
    assert "Why boundaries beat prose" in output
    assert "[cover] https://pbs.twimg.com/media/cover.jpg" in output
    assert "## Part I" in output
    assert "Read the [paper here](https://example.org/paper) for details." in output
    assert "> Trust only measurements." in output
    assert "- First bullet\n- Second bullet" in output
    assert "1. Step one\n2. Step two" in output
    assert "---" in output
    assert "[media] https://pbs.twimg.com/media/fig1.png Figure 1" in output
    assert "```python\nx = 1\n```" in output
    assert "[quoted post] https://x.com/i/status/4242" in output


def test_render_article_falls_back_to_preview_text_when_blocks_empty():
    status = post(
        "55",
        "",
        article={
            "title": "Partial Article",
            "preview_text": "Opening teaser paragraph.",
            "content": {"blocks": [], "entityMap": []},
        },
    )
    output = xread.render({"status": status, "thread": [status]})
    assert "Article: Partial Article" in output
    assert "Opening teaser paragraph." in output


def test_render_article_supports_dict_entity_map_and_quoted_article():
    quoted = post(
        "77",
        "",
        article={
            "title": "Quoted Essay",
            "content": {
                "blocks": [{"type": "unstyled", "text": "See link", "entityRanges": [{"key": 0, "offset": 4, "length": 4}]}],
                "entityMap": {"0": {"type": "LINK", "data": {"url": "https://example.com"}}},
            },
        },
    )
    outer = post("78", "Worth reading", quote=quoted)
    output = xread.render({"status": outer, "thread": [outer]})
    assert "Worth reading" in output
    assert "> Article: Quoted Essay" in output
    assert "> See [link](https://example.com)" in output


def test_render_ignores_empty_or_non_dict_article_field():
    status = post("90", "plain post", article={})
    output = xread.render({"status": status, "thread": [status]})
    assert "Article:" not in output
    assert "plain post" in output


def test_render_marks_requested_post_in_thread():
    first, second = post("1", "one"), post("2", "two")
    output = xread.render({"status": second, "thread": [first, second]})
    assert "Thread of 2 posts" in output
    assert "--- 2/2 (requested)" in output


def test_missing_status_is_unavailable():
    with pytest.raises(xread.Unavailable):
        xread.render({"code": 404})


def raiser(exc):
    def urlopen(*_args, **_kwargs):
        raise exc

    return urlopen


def test_exit_codes_separate_gone_from_transport(monkeypatch, capsys):
    monkeypatch.setattr(xread.time, "sleep", lambda _seconds: None)
    gone = urllib.error.HTTPError("u", 404, "gone", {}, None)
    monkeypatch.setattr(xread.urllib.request, "urlopen", raiser(gone))
    assert xread.main(["1"]) == 1
    assert "ask for pasted text" in capsys.readouterr().err

    monkeypatch.setattr(xread.urllib.request, "urlopen", raiser(urllib.error.URLError("dns")))
    assert xread.main(["1"]) == 2
    assert "says nothing about the post" in capsys.readouterr().err

    assert xread.main(["https://x.com/user/articles"]) == 2
    assert "no post id" in capsys.readouterr().err
