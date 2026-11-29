# ⚠️ 頂層只放 pytest。`frames` 是新實作才會有的符號，
# 放頂層的話實作未完成時整檔 ImportError，collection 中斷。
# 每個測試自己 import。

import pytest


@pytest.fixture
def clear_cache():
    """清 vision_model 的 lru_cache。

    ⚠️ 不要 autouse：實作未完成時 frames.vision_model 不存在，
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
    monkeypatch.setattr(frames.subprocess, "run", lambda *a, **k: type(
        "R", (), {"returncode": 0, "stdout": "ultra-local/gemma-4-26b-a4b-it-qat\n"})())
    assert frames.vision_model() == "gemma-4-26b-a4b-it-qat"   # provider 前綴去掉


def test_openclaw_missing(monkeypatch, clear_cache):
    from youtube_summary import frames

    monkeypatch.delenv("YT_VISION_MODEL", raising=False)
    def raise_fnf(*a, **k):
        raise FileNotFoundError()
    monkeypatch.setattr(frames.subprocess, "run", raise_fnf)
    with pytest.raises(frames.FrameError) as ei:
        frames.vision_model()
    assert "YT_VISION_MODEL" in str(ei.value)   # 訊息含修法


def test_openclaw_timeout(monkeypatch, clear_cache):
    from youtube_summary import frames

    monkeypatch.delenv("YT_VISION_MODEL", raising=False)
    def raise_timeout(*a, **k):
        raise __import__("subprocess").TimeoutExpired("openclaw", 10)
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


def _patch_urlopen(monkeypatch, *, body=None, exc=None, capture=None):
    """攔 urllib.request.urlopen，回傳假的 chat completion。"""
    import io
    import json as _json

    class _Resp(io.BytesIO):
        status = 200
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False

    def fake(req, *a, **k):
        if capture is not None:
            capture["url"] = req.full_url
            capture["payload"] = _json.loads(req.data.decode("utf-8"))
            capture["timeout"] = k.get("timeout")
        if exc is not None:
            raise exc
        payload = body if body is not None else {
            "choices": [{"message": {"content": "描述文字"}}]
        }
        return _Resp(_json.dumps(payload).encode("utf-8"))

    import urllib.request
    monkeypatch.setattr(urllib.request, "urlopen", fake)


def test_payload_sends_configured_model_and_max_tokens(
        monkeypatch, tmp_path, clear_cache):
    """payload 的 model 與 max_tokens 必須來自 vision_model()/vision_max_tokens()。

    變異保護：改成 llm.model() 或固定 500 都會讓這裡紅。
    """
    monkeypatch.setenv("YT_VISION_MODEL", "my-vision-model")
    monkeypatch.setenv("YT_VISION_MAX_TOKENS", "4000")
    monkeypatch.delenv("YT_VISION_FRAMES_PER_CHAPTER", raising=False)
    img = tmp_path / "f.jpg"
    img.write_bytes(b"\xff\xd8\xff\xd9")

    from youtube_summary import frames

    cap = {}
    _patch_urlopen(monkeypatch, capture=cap)
    out = frames._default_vision_call(img)

    assert out == "描述文字"
    assert cap["payload"]["model"] == "my-vision-model", (
        f"payload.model 應為 my-vision-model，實際 {cap['payload'].get('model')}"
    )
    assert cap["payload"]["max_tokens"] == 4000, (
        f"payload.max_tokens 應為 4000，實際 {cap['payload'].get('max_tokens')}"
    )


def test_timeout_is_not_hardcoded_60(monkeypatch, tmp_path, clear_cache):
    """timeout 必須是 llm.DEFAULT_TIMEOUT（180），不是寫死的 60。"""
    monkeypatch.setenv("YT_VISION_MODEL", "m")
    from youtube_summary import frames

    img = tmp_path / "f.jpg"
    img.write_bytes(b"\xff\xd8\xff\xd9")
    cap = {}
    _patch_urlopen(monkeypatch, capture=cap)
    frames._default_vision_call(img)

    from youtube_summary import llm
    assert cap["timeout"] == llm.DEFAULT_TIMEOUT, (
        f"timeout 應為 {llm.DEFAULT_TIMEOUT}，實際 {cap['timeout']}"
    )


@pytest.mark.parametrize("exc,expected", [
    (__import__("urllib.error", fromlist=["x"]).HTTPError("u", 500, "err", {}, None),
     "HTTP 500"),
    (__import__("urllib.error", fromlist=["x"]).URLError(
        ConnectionRefusedError()), "無法連線"),
    (TimeoutError(), "逾時"),
    (__import__("http.client", fromlist=["x"]).RemoteDisconnected("cut"),
     "連線中斷"),
])
def test_errors_are_wrapped_as_frame_error(monkeypatch, tmp_path, exc,
                                           expected, clear_cache):
    """四種底層錯誤都要包成 FrameError，且訊息含模型名與修法。

    變異保護：把 `except (OSError, HTTPException)` 移到 URLError 前面，
    URLError 的訊息會變成「連線中斷」而不是「無法連線」，這裡就紅。
    """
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
