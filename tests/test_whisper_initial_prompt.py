"""whisper 要收到 initial_prompt：繁體中文 + 影片標題裡的專有名詞。

實測 2026-12-02：ASR 把 Gemini 聽成 Germanai、馬斯克聽成 MASKER、
DeepMind 聽成 DiMai。摘要模型照抄這些錯字，讀者看到的是錯的人名與公司名。

whisper 有 initial_prompt 參數可以引導，但目前的 `_MLX_ASR_SCRIPT`
只傳了 language="zh"，連繁中提示都沒有。

守的突變：
  - 沒傳 initial_prompt → test_script_passes_initial_prompt 紅
  - 提示不含繁中指示 → test_prompt_asks_for_traditional_chinese 紅
  - 提示不含專有名詞 → test_prompt_includes_vocabulary 紅
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import youtube_summary.transcribe as tr  # noqa: E402


def test_script_passes_initial_prompt():
    """_MLX_ASR_SCRIPT 必須把 initial_prompt 傳給 mlx_whisper。"""
    assert "initial_prompt" in tr._MLX_ASR_SCRIPT, (
        "whisper 腳本沒有傳 initial_prompt")


def test_prompt_asks_for_traditional_chinese():
    """預設提示要要求繁體中文輸出。"""
    p = tr._build_initial_prompt([])
    assert "繁體中文" in p


def test_prompt_includes_vocabulary():
    """傳入的專有名詞要出現在提示裡。"""
    p = tr._build_initial_prompt(["Gemini", "DeepMind", "馬斯克"])
    for w in ("Gemini", "DeepMind", "馬斯克"):
        assert w in p, f"專有名詞沒進提示：{w}"


def test_empty_vocabulary_still_valid():
    """沒有專有名詞時，提示仍然要是合法的繁中指示。"""
    p = tr._build_initial_prompt([])
    assert p.strip()
    assert "專有名詞" not in p, "空清單不該留下「專有名詞：」這種空標籤"


def test_extract_vocabulary_from_title():
    """從影片標題抽英文專有名詞，當成 whisper 提示。"""
    vocab = tr.extract_vocabulary("谷歌做對了什麼？Gemini殺回AI榜首，Google股價卻還在半山腰")
    assert "Gemini" in vocab, f"沒抽到 Gemini：{vocab}"
    assert "Google" in vocab, f"沒抽到 Google：{vocab}"


def test_extract_vocabulary_skips_short_words():
    """AI 這種兩碼縮寫不進提示 —— 太短會讓 whisper 亂猜。"""
    vocab = tr.extract_vocabulary("AI 與 Gemini 的比較")
    assert "AI" not in vocab
    assert "Gemini" in vocab


def test_extract_vocabulary_empty_title():
    assert tr.extract_vocabulary("") == []
