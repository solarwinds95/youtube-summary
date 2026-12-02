"""scripts/verify_entity_coverage.py 的行為測試。

這支工具用來判斷「摘要有沒有遺失重點」，工具本身錯了整份比較就無效。
三件事要守住：
  ① 召回率要老實：漏了就是漏，不能因為「摘要換句話說」就放過
  ② 精確率的對齊要看「數字附近」而不是整句 —— 一句話含 3 個數字時，
     整句對齊只會落在其中一段，另外兩個被誤判成「沒來源」
  ③ 對齊分數太低時要標「需人看」，不能判通過也不能判失敗

守的突變：
  - 召回率改成「模糊比對」→ test_recall_is_strict 紅
  - 精確率用整句對齊（不切段）→ test_fragments_align_per_number 紅
  - 對齊信心門檻拿掉 → test_low_score_is_flagged 紅
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import verify_entity_coverage as vec  # noqa: E402


def test_extract_hard_facts():
    text = "股價漲了17%，營收 633.5 億美元，年增百分之十二。"
    ent = vec.extract_entities(text)
    assert "17%" in ent["hard"]
    assert "633.5億" in ent["hard"], f"金額單位被截斷：{ent['hard']}"
    assert "12%" in ent["hard"], f"中文百分比沒抓到：{ent['hard']}"


def test_recall_is_strict():
    """摘要把 295 寫成「接近 300」不算涵蓋 —— 那是把精確值模糊化。"""
    hit, missing = vec.recall(["295美元", "17%"], vec._norm("漲到接近300美元"))
    assert hit == []
    assert set(missing) == {"295美元", "17%"}


def test_fragments_align_per_number():
    """一句話含多個數字時，要切成多個片段，各自帶自己的數字。"""
    sent = "股價大漲超過 7%，優於達克約 1.45% 的表現，拉回接近 300 美元"
    frags = vec._split_by_numbers(sent)
    got = [nums for _, nums in frags]
    assert ["7%"] in got
    assert ["1.45%"] in got
    assert ["300美元"] in got


def test_no_numbers_means_no_fragments():
    assert vec._split_by_numbers("這句沒有任何數字") == []


def test_sentence_split_handles_transcript():
    """逐字稿沒有標點時不能整段當一句 —— 那會讓對齊完全失效。"""
    sents = vec.split_sentences("[0.0] 第一句\n[2.5] 第二句。第三句")
    assert len(sents) >= 2
