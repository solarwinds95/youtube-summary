"""工單 02：環境檢查的單元測試。

所有測試都 mock 掉 urllib.request.urlopen，不會打真端點。
驗證方式：YT_LLM_BASE_URL=http://127.0.0.1:1 pytest 必須全綠。
"""

import io
import json
import urllib.error
import urllib.request

import pytest


class _FakeResp(io.BytesIO):
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


@pytest.fixture
def clear_cache():
    """清 vision_model 的 lru_cache。不要 autouse。"""
    from youtube_summary import frames
    frames.vision_model.cache_clear()
    yield
    frames.vision_model.cache_clear()


def _fake_urlopen(monkeypatch, *, models=None, chat_content="描述", exc=None):
    """依 URL 分派假回應。verify 會打兩個端點，不能共用一個回應。"""

    def fake(req, *a, **k):
        if exc is not None:
            raise exc
        url = req.full_url if hasattr(req, "full_url") else str(req)
        body = (
            {"data": [{"id": m} for m in (models or [])]}
            if url.endswith("/v1/models")
            else {"choices": [{"message": {"content": chat_content}}]}
        )
        return _FakeResp(json.dumps(body).encode("utf-8"))

    monkeypatch.setattr(urllib.request, "urlopen", fake)


def _models_resp(ids):
    return _FakeResp(json.dumps({"data": [{"id": i} for i in ids]}).encode())


# ── verify_vision_env ──────────────────────────────────────


def test_model_not_in_list(monkeypatch, clear_cache):
    from youtube_summary import frames

    monkeypatch.setenv("YT_VISION_MODEL", "wanted")
    _fake_urlopen(monkeypatch, models=["other"])
    with pytest.raises(frames.FrameError) as ei:
        frames.verify_vision_env()
    msg = str(ei.value)
    assert "wanted" in msg
    assert "不在 /v1/models" in msg
    assert "修法" in msg


@pytest.mark.parametrize("content", ["", None, "   \n\t "])
def test_empty_description(monkeypatch, clear_cache, content):
    """空描述：空字串、None、純空白都要走同一條路。

    `content: None` 是 OpenAI 相容端點的正常回應（模型沒回內容），
    必須和空字串一樣被當成「回傳空描述」，不能被型別檢查當成格式錯誤——
    否則使用者拿不到 YT_VISION_MAX_TOKENS 的提示。

    變異保護：把 content 的 isinstance 檢查改成「None 也視為非字串」，
    None 這個案例就會拿到「不是字串」而不是「回傳空描述」。
    """
    from youtube_summary import frames

    monkeypatch.setenv("YT_VISION_MODEL", "probe-model")
    _fake_urlopen(monkeypatch, models=["probe-model"], chat_content=content)
    with pytest.raises(frames.FrameError) as ei:
        frames.verify_vision_env()
    msg = str(ei.value)
    assert "YT_VISION_MAX_TOKENS" in msg, f"應走空描述路徑：{msg}"
    assert "不是字串" not in msg, f"None/空白不該被當成格式錯誤：{msg}"
    assert "修法" in msg
    assert "probe-model" in msg, f"訊息缺完整模型名：{msg}"


def test_both_pass(monkeypatch, clear_cache):
    from youtube_summary import frames

    monkeypatch.setenv("YT_VISION_MODEL", "m")
    _fake_urlopen(monkeypatch, models=["m"], chat_content="有東西")
    result = frames.verify_vision_env()
    assert result is None or result is True


@pytest.mark.parametrize("exc,expected", [
    (urllib.error.HTTPError("u", 500, "err", {}, None), "HTTP"),
    (urllib.error.URLError(ConnectionRefusedError()), "無法連線"),
    (TimeoutError(), "逾時"),
    (json.JSONDecodeError("x", "", 0), "不是合法 JSON"),
    # ⚠️ RemoteDisconnected 同時是 OSError 子類，只靠它測不出 HTTPException。
    # BadStatusLine 不是 OSError 子類，才是 HTTPException 那一半的真正守門員。
    (__import__("http.client", fromlist=["x"]).RemoteDisconnected("cut"),
     "連線中斷"),
    (__import__("http.client", fromlist=["x"]).BadStatusLine("x"),
     "連線中斷"),
    (__import__("http.client", fromlist=["x"]).IncompleteRead(b"", 5),
     "連線中斷"),
])
def test_errors_mention_model_and_fix(
        monkeypatch, exc, expected, clear_cache):
    from youtube_summary import frames

    monkeypatch.setenv("YT_VISION_MODEL", "mymodel")
    _fake_urlopen(monkeypatch, exc=exc)
    with pytest.raises(frames.FrameError) as ei:
        frames.verify_vision_env()
    msg = str(ei.value)
    assert expected in msg, f"訊息缺 {expected}：{msg}"
    assert "mymodel" in msg, f"訊息缺模型名：{msg}"
    assert "修法" in msg, f"訊息缺修法：{msg}"


# ── 以下四個：必須 mock urlopen，否則會打真端點 ────────────


def test_probe_error_not_rewritten(monkeypatch, clear_cache):
    """探測時的 HTTPError 必須原樣上拋，不能被改寫成 token 預算不足。

    變異保護：刪掉 `if "回傳空描述" not in str(e): raise` 這行，
    這裡會拿到「token 預算」而不是「HTTP 500」。
    """
    from youtube_summary import frames

    monkeypatch.setenv("YT_VISION_MODEL", "probe-model")

    def fake(req, *a, **k):
        url = req.full_url if hasattr(req, "full_url") else str(req)
        if url.endswith("/v1/models"):
            return _models_resp(["probe-model"])
        raise urllib.error.HTTPError(url, 500, "boom", {}, None)

    monkeypatch.setattr(urllib.request, "urlopen", fake)

    with pytest.raises(frames.FrameError) as ei:
        frames.verify_vision_env()
    msg = str(ei.value)
    assert "HTTP 500" in msg, f"原始原因被蓋掉：{msg}"
    assert "token 預算" not in msg, f"不該改寫：{msg}"


def test_injected_probe_empty_raises(monkeypatch, clear_cache):
    """注入的 probe 回空字串時要拋錯。"""
    from youtube_summary import frames

    monkeypatch.setenv("YT_VISION_MODEL", "probe-model")
    _fake_urlopen(monkeypatch, models=["probe-model"])
    with pytest.raises(frames.FrameError) as ei:
        frames.verify_vision_env(probe=lambda: "")
    assert "空" in str(ei.value), str(ei.value)


def test_injected_probe_whitespace_raises(monkeypatch, clear_cache):
    """只有空白字元也算空。"""
    from youtube_summary import frames

    monkeypatch.setenv("YT_VISION_MODEL", "probe-model")
    _fake_urlopen(monkeypatch, models=["probe-model"])
    with pytest.raises(frames.FrameError):
        frames.verify_vision_env(probe=lambda: "   \n\t  ")


def test_injected_probe_success_does_not_raise(monkeypatch, clear_cache):
    """probe 回正常字串時不拋錯。"""
    from youtube_summary import frames

    monkeypatch.setenv("YT_VISION_MODEL", "probe-model")
    _fake_urlopen(monkeypatch, models=["probe-model"])
    frames.verify_vision_env(probe=lambda: "一張圖的描述")


def test_probe_message_contains_full_model_name(monkeypatch, clear_cache):
    """錯誤訊息要含完整模型名，不能用短名誤中。"""
    from youtube_summary import frames

    monkeypatch.setenv("YT_VISION_MODEL", "probe-model")
    _fake_urlopen(monkeypatch, models=["probe-model"])
    with pytest.raises(frames.FrameError) as ei:
        frames.verify_vision_env(probe=lambda: "")
    assert "probe-model" in str(ei.value), f"訊息缺完整模型名：{ei.value}"


def test_models_response_not_a_dict(monkeypatch, clear_cache):
    """`/v1/models` 回合法 JSON 但不是物件時，要包成 FrameError 不是 AttributeError。"""
    from youtube_summary import frames

    monkeypatch.setenv("YT_VISION_MODEL", "m")

    class _R(io.BytesIO):
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake(req, *a, **k):
        return _R(json.dumps([1, 2, 3]).encode())

    monkeypatch.setattr(urllib.request, "urlopen", fake)
    with pytest.raises(frames.FrameError) as ei:
        frames.verify_vision_env()
    assert "不是物件" in str(ei.value), str(ei.value)


def test_models_data_not_a_list(monkeypatch, clear_cache):
    """`data` 欄位不是清單時也要包成 FrameError。"""
    from youtube_summary import frames

    monkeypatch.setenv("YT_VISION_MODEL", "m")

    class _R(io.BytesIO):
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake(req, *a, **k):
        return _R(json.dumps({"data": "not-a-list"}).encode())

    monkeypatch.setattr(urllib.request, "urlopen", fake)
    with pytest.raises(frames.FrameError) as ei:
        frames.vision_model.cache_clear()
        frames.verify_vision_env()
    assert "不是清單" in str(ei.value), str(ei.value)


def test_non_local_endpoint_never_sends_request(monkeypatch, clear_cache):
    """非本地端點必須在送出 GET 之前就被擋下。

    變異保護：拿掉 llm.assert_local(url) 這行，urlopen_calls 會有一個元素。
    """
    import urllib.request

    from youtube_summary import frames

    monkeypatch.setenv("YT_VISION_MODEL", "probe-model")
    monkeypatch.setenv("YT_LLM_BASE_URL", "http://203.0.113.7:8080")

    calls = []

    def fake(req, *a, **k):
        calls.append(req.full_url if hasattr(req, "full_url") else str(req))
        raise AssertionError("不該送出請求")

    monkeypatch.setattr(urllib.request, "urlopen", fake)

    with pytest.raises(frames.FrameError) as ei:
        frames.verify_vision_env()
    assert calls == [], f"守衛失效，已送出：{calls}"
    msg = str(ei.value)
    assert "不是本地" in msg, msg
    assert "probe-model" in msg, msg
    assert "修法" in msg, msg


def test_non_utf8_response_wrapped(monkeypatch, clear_cache):
    """非 UTF-8 的 /v1/models 回應要包成 FrameError，不能是裸 UnicodeDecodeError。

    變異保護：把 except 改回只有 json.JSONDecodeError，這裡會看到
    UnicodeDecodeError 而不是 FrameError。
    """
    from youtube_summary import frames

    # 用長模型名：short "m" 會被訊息裡的 "/v1/models" 誤中，斷言恆真。
    monkeypatch.setenv("YT_VISION_MODEL", "probe-model")

    class _R(io.BytesIO):
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake(req, *a, **k):
        return _R(b"\xff\xfe\xff")

    monkeypatch.setattr(urllib.request, "urlopen", fake)
    with pytest.raises(frames.FrameError) as ei:
        frames.verify_vision_env()
    msg = str(ei.value)
    assert "不是合法 JSON" in msg, msg
    assert "probe-model" in msg, f"訊息缺完整模型名：{msg}"


def test_probe_path_non_utf8_wrapped(monkeypatch, clear_cache):
    """探測 POST 回非 UTF-8 時，也要是 FrameError 而不是裸 UnicodeDecodeError。

    /v1/models 正常，chat/completions 回亂碼。
    變異保護：把 _default_vision_call 的 except 改回只有 JSONDecodeError，
    這裡會看到 UnicodeDecodeError。
    """
    from youtube_summary import frames

    monkeypatch.setenv("YT_VISION_MODEL", "probe-model")

    class _R(io.BytesIO):
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake(req, *a, **k):
        url = req.full_url if hasattr(req, "full_url") else str(req)
        if url.endswith("/v1/models"):
            return _R(json.dumps({"data": [{"id": "probe-model"}]}).encode())
        return _R(b"\xff\xfe\xff")

    monkeypatch.setattr(urllib.request, "urlopen", fake)
    with pytest.raises(frames.FrameError) as ei:
        frames.verify_vision_env()
    msg = str(ei.value)
    assert "probe-model" in msg, f"訊息缺完整模型名：{msg}"
    assert "不是合法 JSON" in msg, msg


def _stub_urlopen(monkeypatch, responses):
    """responses: {url_suffix: bytes} —— 依 URL 後綴回固定位元組。"""
    import urllib.request

    class _R(io.BytesIO):
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake(req, *a, **k):
        url = req.full_url if hasattr(req, "full_url") else str(req)
        for suffix, body in responses.items():
            if url.endswith(suffix):
                return _R(body)
        raise AssertionError(f"未預期的 URL：{url}")

    monkeypatch.setattr(urllib.request, "urlopen", fake)


def test_non_string_model_id_does_not_typeerror(monkeypatch, clear_cache):
    """`id` 不是字串時不能讓 ', '.join() 拋 TypeError。

    變異保護：把 model_ids 改回 `m.get("id", "")`，這裡會看到 TypeError。
    """
    from youtube_summary import frames

    monkeypatch.setenv("YT_VISION_MODEL", "wanted")
    _stub_urlopen(monkeypatch, {
        "/v1/models": json.dumps({"data": [{"id": 1}, {"id": None}]}).encode(),
    })
    with pytest.raises(frames.FrameError) as ei:
        frames.verify_vision_env()
    assert "wanted" in str(ei.value)


@pytest.mark.parametrize("body,label", [
    ([], "list"),
    ({"choices": [1]}, "int"),
    ({"choices": [{"message": "x"}]}, "str"),
    ({"choices": [{"message": {"content": 123}}]}, "int"),
    ({"choices": []}, "empty"),
])
def test_malformed_response_is_frame_error(
        monkeypatch, clear_cache, body, label):
    """結構錯誤但合法的 JSON，必須是 FrameError 不是 AttributeError。

    變異保護：拿掉 _default_vision_call 裡的型別檢查，會看到裸 AttributeError。
    """
    from youtube_summary import frames

    monkeypatch.setenv("YT_VISION_MODEL", "probe-model")
    _stub_urlopen(monkeypatch, {
        "/v1/models": json.dumps({"data": [{"id": "probe-model"}]}).encode(),
        "/chat/completions": json.dumps(body).encode(),
    })
    with pytest.raises(frames.FrameError) as ei:
        frames.verify_vision_env()
    assert ei.value is not None


# ── should_check_vision ────────────────────────────────────


@pytest.mark.parametrize("opts,missing,expected", [
    ({"format": ["md"], "no_frames": False}, ["md"], False),
    ({"format": ["md", "pdf"], "no_frames": False}, ["pdf"], True),
    ({"format": ["md", "html"], "no_frames": False}, ["html"], True),
    ({"format": ["md", "pdf"], "no_frames": True}, ["pdf"], False),
    ({"format": ["md", "pdf"], "no_frames": False}, ["md"], False),
    ({"format": ["md", "pdf"], "no_frames": False}, [], False),
    ({"format": ["md", "pdf"], "no_frames": False,
      "no_describe": True}, ["pdf"], True),
])
def test_should_check_vision(opts, missing, expected):
    from youtube_summary.cli import should_check_vision

    assert should_check_vision(opts, missing) is expected


def test_should_check_vision_requires_missing():
    """missing 是必填參數，沒有預設值。"""
    import inspect

    from youtube_summary.cli import should_check_vision

    params = inspect.signature(should_check_vision).parameters
    assert "missing" in params
    assert params["missing"].default is inspect.Parameter.empty, (
        "missing 不可以有預設值——有預設值就等於允許呼叫端跳過判斷"
    )
