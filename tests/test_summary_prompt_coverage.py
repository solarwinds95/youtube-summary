"""摘要 prompt 不能把內容上限寫死。

實測：14 分鐘影片、19 個硬事實，Nemotron 只保留 9 個（47%），Gemma 4 個（21%）。
主因是 prompt 寫「2–4 句中文摘要」—— 一句話塞不進 4 個數字，模型只能取捨。
Haiku 審查時也指出這條與「實體全收」直接矛盾。

守的突變：
  - prompt 又寫回「2–4 句」→ test_prompt_has_no_sentence_cap 紅
  - prompt 沒要求保留所有數字 → test_prompt_demands_all_numbers 紅
"""
import youtube_summary.summarize as sm


def _chapter():
    return {
        "index": 0, "title": "測試", "start": 0.0, "end": 60.0,
        "text": "股價漲17%。營收633.5億。",
        "text_timed": "[00:00:00] 股價漲17%。[00:00:30] 營收633.5億。",
    }


def test_prompt_has_no_sentence_cap():
    """不能出現「2–4 句」這種句數上限。"""
    prompt = sm._build_chapter_prompt(_chapter(), "zh-TW")
    for bad in ("2–4 句", "2-4 句", "兩到四句", "2~4 句"):
        assert bad not in prompt, f"prompt 仍有句數上限：{bad}"


def test_prompt_demands_all_numbers():
    """要明確要求：逐字稿出現的每個數字都要保留，不可改寫或模糊化。"""
    prompt = sm._build_chapter_prompt(_chapter(), "zh-TW")
    assert "每一個" in prompt or "所有" in prompt, "prompt 沒要求保留所有數字"
    assert "不可" in prompt or "不得" in prompt, "prompt 沒寫「不可改寫」"


def test_prompt_keeps_timed_transcript():
    """時間戳仍要餵進去（截圖功能需要），只是不再壓縮摘要。"""
    prompt = sm._build_chapter_prompt(_chapter(), "zh-TW")
    assert "[00:00:00]" in prompt


def test_prompt_still_forbids_meta_commentary():
    """放寬長度不等於允許模型說明自己做了什麼。"""
    prompt = sm._build_chapter_prompt(_chapter(), "zh-TW")
    assert "不要說明你做了什麼" in prompt
