"""工單 01：視覺模型參數化的單元測試。"""

import io
import json

import pytest


@pytest.fixture
def clear_cache():
    """清 vision_model 的 lru_cache。

    不要 autouse：實作未完成時 frames.vision_model 不存在，
    autouse 會讓全部測試 AttributeError，包括本來該綠的。
    """
    from youtube_summary import frames
    frames.vision_model.cache_clear()
    yield
    frames.vision_model.cache_clear()


def test_env_overrides(monkeypatch, clear_cache):
    from youtube_summary import frames

    monkeypatch.setenv("YT_VISION_MODEL", "my-model")
    assert frames.vision_model() == "my-model"


def test_follows_openclaw_config(monkeypatch, clear_cache):
    from youtube_summary import frames

    monkeypatch.delenv("YT_VISION_MODEL", raising=False)
    seen = {}

    def fake_run(argv, *a, **k):
        seen["argv"] = list(argv)
        return type("R", (), {
            "returncode": 0,
            "stdout": "ultra-local/gemma-4-26b-a4b-it-qat\n",
        })()

    monkeypatch.setattr(frames.subprocess, "run", fake_run)
    assert frames.vision_model() == "gemma-4-26b-a4b-it-qat"
    assert seen["argv"] == ["openclaw", "config", "get", "agents.defaults.imageModel"]


def test_openclaw_missing(monkeypatch, clear_cache):
    from youtube_summary import frames

    monkeypatch.delenv("YT_VISION_MODEL", raising=False)

    def raise_fnf(*a, **k):
        raise FileNotFoundError()

    monkeypatch.setattr(frames.subprocess, "run", raise_fnf)
    with pytest.raises(frames.FrameError) as ei:
        frames.vision_model()
    assert "YT_VISION_MODEL" in str(ei.value)


def test_openclaw_timeout(monkeypatch, clear_cache):
    import subprocess

    from youtube_summary import frames

    monkeypatch.delenv("YT_VISION_MODEL", raising=False)

    def raise_timeout(*a, **k):
        raise subprocess.TimeoutExpired("openclaw", 10)

    monkeypatch.setattr(frames.subprocess, "run", raise_timeout)
    with pytest.raises(frames.FrameError) as ei:
        frames.vision_model()
    assert "YT_VISION_MODEL" in str(ei.value)


def test_cache_avoids_repeated_subprocess(monkeypatch, clear_cache):
    from youtube_summary import frames

    monkeypatch.delenv("YT_VISION_MODEL", raising=False)
    calls = []

    def counting(*a, **k):
        calls.append(1)
        return type("R", (), {"returncode": 0, "stdout": "p/m\n"})()

    monkeypatch.setattr(frames.subprocess, "run", counting)
    frames.vision_model()
    frames.vision_model()
    assert len(calls) == 1, f"應該只 spawn 一次，實際 {len(calls)} 次"


def test_token_budget_defaults(monkeypatch):
    from youtube_summary import frames

    monkeypatch.delenv("YT_VISION_MAX_TOKENS", raising=False)
    monkeypatch.delenv("YT_VISION_FRAMES_PER_CHAPTER", raising=False)
    assert frames.vision_max_tokens() == 4000
    assert frames.frames_per_chapter() == 3


def test_token_budget_env(monkeypatch):
    from youtube_summary import frames

    monkeypatch.setenv("YT_VISION_MAX_TOKENS", "8000")
    monkeypatch.setenv("YT_VISION_FRAMES_PER_CHAPTER", "5")
    assert frames.vision_max_tokens() == 8000
    assert frames.frames_per_chapter() == 5


# ── _default_vision_call ──────────────────────────────────────


def _patch_urlopen(monkeypatch, *, body=None, exc=None, capture=None):
    """攔 urllib.request.urlopen，回傳假的 chat completion。"""
    import urllib.request

    class _Resp(io.BytesIO):
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake(req, *a, **k):
        if capture is not None:
            capture["url"] = req.full_url
            capture["payload"] = json.loads(req.data.decode("utf-8"))
            capture["timeout"] = k.get("timeout")
        if exc is not None:
            raise exc
        payload = body if body is not None else {
            "choices": [{"message": {"content": "描述文字"}}]
        }
        return _Resp(json.dumps(payload).encode("utf-8"))

    monkeypatch.setattr(urllib.request, "urlopen", fake)


def test_payload_sends_configured_model_and_max_tokens(
        monkeypatch, tmp_path, clear_cache):
    from youtube_summary import frames

    monkeypatch.setenv("YT_VISION_MODEL", "my-vision-model")
    monkeypatch.setenv("YT_VISION_MAX_TOKENS", "1234")
    img = tmp_path / "f.jpg"
    img.write_bytes(b"\xff\xd8\xff\xd9")

    cap = {}
    _patch_urlopen(monkeypatch, capture=cap)
    out = frames._default_vision_call(img)

    assert out == "描述文字"
    assert cap["payload"]["model"] == "my-vision-model", (
        f"payload.model 應為 my-vision-model，實際 {cap['payload'].get('model')}"
    )
    assert cap["payload"]["max_tokens"] == 1234, (
        f"payload.max_tokens 應為 1234，實際 {cap['payload'].get('max_tokens')}"
    )


def test_timeout_is_not_hardcoded_60(monkeypatch, tmp_path, clear_cache):
    from youtube_summary import frames, llm

    monkeypatch.setenv("YT_VISION_MODEL", "m")
    img = tmp_path / "f.jpg"
    img.write_bytes(b"\xff\xd8\xff\xd9")
    cap = {}
    _patch_urlopen(monkeypatch, capture=cap)
    frames._default_vision_call(img)

    assert cap["timeout"] == llm.DEFAULT_TIMEOUT, (
        f"timeout 應為 {llm.DEFAULT_TIMEOUT}，實際 {cap['timeout']}"
    )


def _models_resp(ids):
    class _R(io.BytesIO):
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    return _R(json.dumps({"data": [{"id": i} for i in ids]}).encode())


@pytest.mark.parametrize("exc,expected", [
    (__import__("urllib.error", fromlist=["x"]).HTTPError(
        "u", 500, "err", {}, None), "HTTP 500"),
    (__import__("urllib.error", fromlist=["x"]).URLError(
        ConnectionRefusedError()), "無法連線"),
    (TimeoutError(), "逾時"),
    (__import__("http.client", fromlist=["x"]).RemoteDisconnected("cut"),
     "連線中斷"),
    (__import__("http.client", fromlist=["x"]).BadStatusLine("x"),
     "連線中斷"),
])
def test_errors_are_wrapped_as_frame_error(
        monkeypatch, tmp_path, exc, expected, clear_cache):
    from youtube_summary import frames

    monkeypatch.setenv("YT_VISION_MODEL", "mymodel")
    img = tmp_path / "f.jpg"
    img.write_bytes(b"\xff\xd8\xff\xd9")
    _patch_urlopen(monkeypatch, exc=exc)

    with pytest.raises(frames.FrameError) as ei:
        frames._default_vision_call(img)
    msg = str(ei.value)
    assert expected in msg, f"訊息缺 {expected!r}：{msg}"
    assert "mymodel" in msg, f"訊息缺模型名：{msg}"
    assert "修法" in msg, f"訊息缺修法：{msg}"
