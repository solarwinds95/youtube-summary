"""local_guard 與 llm 對同一個端點必須給同一個答案。

守的突變：
  N1  拿掉 _normalize_host_for_allowlist → ::ffff:192.168.88.3 兩邊不一致
  N2  正規化只處理小寫、不處理方括號 → [::1] 兩邊不一致

為什麼需要：llm.assert_local 早就做了 IPv4-mapped 正規化（llm.py:51-52），
local_guard 沒有。所以 `[::ffff:192.168.88.3]` 被 llm 放行、被 guard 拒絕。
同一個位址不該有兩種答案——尤其這是 GDPR 端點白名單，兩邊分歧意味著
「哪一個說了算」取決於呼叫路徑。
"""
import pytest

from youtube_summary.llm import LLMError, assert_local
from youtube_summary.local_guard import check_local_only

OUT = "/Volumes/Mini_4TB/ai_workspace"


def _llm_verdict(url: str) -> str:
    try:
        assert_local(url)
        return "allow"
    except LLMError:
        return "deny"


def _guard_verdict(url: str) -> str:
    cfg = {"providers": [{"baseUrl": url}], "model": {"fallbacks": []}}
    return "deny" if check_local_only(cfg, OUT) else "allow"


@pytest.mark.parametrize(
    "url,expected",
    [
        ("http://[::ffff:192.168.88.3]:1234/v1", "allow"),
        ("http://[::ffff:127.0.0.1]:1234/v1", "allow"),
        ("http://[::ffff:8.8.8.8]:1234/v1", "deny"),
        ("http://[::ffff:10.9.9.9]:1234/v1", "deny"),
        ("http://192.168.88.3:1234/v1", "allow"),
        ("http://[::1]:1234/v1", "allow"),
        ("http://localhost:1234/v1", "allow"),
        ("http://10.9.9.9:1234/v1", "deny"),
    ],
)
def test_both_verdicts_agree(url, expected):
    """守 N1/N2：同一個端點，llm 與 guard 的判決必須一致且正確。"""
    llm = _llm_verdict(url)
    guard = _guard_verdict(url)
    assert llm == guard, f"llm={llm} guard={guard} 對 {url} 不一致"
    assert llm == expected, f"{url} 應為 {expected}，實際 {llm}"
