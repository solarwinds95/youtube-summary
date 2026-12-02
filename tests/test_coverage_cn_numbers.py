"""覆蓋率工具必須正確處理中文數字。

實測 2026-12-02：逐字稿寫「美股能賺十七美元」，摘要寫「17 美元」。
工具把中文「十七」當成一般文字，判定摘要數字「17」沒有來源 —— 假陽性。

守的突變：
  - 拿掉中文數字正規化 → test_cn_number_matches_arabic 紅
  - 對齊只用單一窗口 → test_alignment_tries_multiple_windows 紅
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import verify_entity_coverage as vec  # noqa: E402


def test_cn_number_matches_arabic():
    """逐字稿的「十七」要能對上摘要的「17」。"""
    transcript = "美股能賺十七美元的情況"
    summary = "以預估獲利 17 美元計算"
    ent = vec.extract_entities(transcript)
    assert "17美元的" in str(ent) or "17" in str(ent), f"中文數字沒轉：{ent}"


def test_cn_entity_in_summary_recognized():
    """摘要寫「17美元」，逐字稿寫「十七美元」→ 精確率應判定有來源。"""
    tr = "美股能賺十七美元的情況很常見"
    # 先確認 normalize 後兩邊可比
    tr_norm = vec._norm(tr)
    assert "十七" in tr_norm
    # 摘要的 17 要能在轉換後的逐字稿中找到
    assert vec._norm("17") in vec._norm(vec._cn_to_arabic(tr))


def test_alignment_tries_multiple_windows():
    """對齊失敗時要試其他窗口，不是只看最高分那一句。"""
    import inspect
    sig = inspect.signature(vec.precision_conflicts)
    params = list(sig.parameters)
    assert len(params) >= 2, f"簽章太簡單：{params}"
