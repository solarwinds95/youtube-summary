import pytest

from youtube_summary.errors import CLIError
from youtube_summary.langs import (
    OUTPUT_LANGS,
    map_track_lang,
    needs_translation,
    normalize_source_lang,
    parse_out_langs,
    resolve_explicit_source,
    validate_out_langs,
)


def test_normalize_zh_variants_collapse_to_zh():
    """守 MUTATE: zh_not_collapsed。所有 zh-* 都要變 zh。"""
    for raw in ("zh", "zh-TW", "zh-Hant", "zh-Hans", "ZH", "zh_CN"):
        assert normalize_source_lang(raw) == "zh", raw
    # 收緊後：zhuang/zhx 不誤中
    with pytest.raises(CLIError):
        normalize_source_lang("zhuang")
    with pytest.raises(CLIError):
        normalize_source_lang("zhx")


def test_normalize_en_de_fr_nl_exact_and_subtag():
    """守 MUTATE: subtag_not_stripped。en-US/de-DE 要能認。"""
    assert normalize_source_lang("en") == "en"
    assert normalize_source_lang("en-US") == "en"
    assert normalize_source_lang("de-DE") == "de"
    assert normalize_source_lang("fr-FR") == "fr"
    assert normalize_source_lang("nl-NL") == "nl"
    assert normalize_source_lang("en_US") == "en"
    assert normalize_source_lang(" en ") == "en"


def test_normalize_ja_ko_supported():
    """守 MUTATE: ja_not_zh。ja 不能靜默退回 zh（spec §3.4）。"""
    # 注意：ja 在 SOURCE_LANGS 裡，所以這個測試驗的是「ja 會被正確識別為 ja」
    # （早期設計誤以為 ja 要拋錯；本工單已改為支援）
    assert normalize_source_lang("ja") == "ja"
    assert normalize_source_lang("ko") == "ko"


def test_normalize_english_word_not_matched():
    """守 MUTATE: english_word_matched。'english' 不能誤中 en。"""
    with pytest.raises(CLIError):
        normalize_source_lang("english")
    with pytest.raises(CLIError):
        normalize_source_lang("entertainment")


def test_normalize_none_defaults_zh():
    """守 MUTATE: none_not_zh。不給語言時預設 zh。"""
    assert normalize_source_lang(None) == "zh"
    assert normalize_source_lang("") == "zh"


def test_parse_out_langs_preserves_order():
    """守 MUTATE: order_lost。順序必須與輸入一致。"""
    assert parse_out_langs("zh-TW,en,de") == ["zh-TW", "en", "de"]
    assert parse_out_langs("en,zh-TW") == ["en", "zh-TW"]


def test_parse_out_langs_strips_whitespace_and_empties():
    """守 MUTATE: whitespace_kept。空白與空項要清。"""
    assert parse_out_langs(" zh-TW , en ") == ["zh-TW", "en"]
    assert parse_out_langs("zh-TW,,en") == ["zh-TW", "en"]
    assert parse_out_langs("  ") == []


def test_validate_rejects_empty_list():
    """守 MUTATE: empty_allowed。空清單要拋錯。"""
    with pytest.raises(CLIError, match="不能為空"):
        validate_out_langs([])


def test_validate_rejects_unknown_code():
    """守 MUTATE: unknown_allowed。xx 要拋錯。"""
    with pytest.raises(CLIError, match="不支援的輸出語言"):
        validate_out_langs(["xx"])


def test_validate_rejects_duplicate():
    """守 MUTATE: duplicate_allowed。重複要拋錯。"""
    with pytest.raises(CLIError, match="重複"):
        validate_out_langs(["zh-TW", "zh-TW"])


def test_validate_rejects_lowercase_zh_tw():
    """守 MUTATE: lowercase_accepted。zh-tw 大小寫不對要拋錯（不自動改寫）。"""
    with pytest.raises(CLIError, match="不支援的輸出語言"):
        validate_out_langs(["zh-tw"])


def test_needs_translation_zh_to_zh_tw_false():
    """守 MUTATE: zh_tw_translated。中文來源→zh-TW 不翻。"""
    assert needs_translation("zh", "zh-TW") is False
    assert needs_translation("zh", "en") is True


def test_needs_translation_zh_to_zh_cn_true():
    """守 MUTATE: zh_cn_not_translated。中文來源→zh-CN 要翻。"""
    assert needs_translation("zh", "zh-CN") is True


def test_needs_translation_foreign_source_except_zh_tw():
    """外語來源：非 zh-TW 目標都要翻；zh-TW 永不翻（見 parametrized 測試）。"""
    assert needs_translation("en", "zh-TW") is False
    assert needs_translation("en", "en") is True
    assert needs_translation("de", "de") is True

def test_validate_accepts_all_output_langs():
    """守 MUTATE: ko_removed / zh_cn_removed。

    8 個 OUTPUT_LANGS 全部要被接受。缺一個就紅。
    """
    for lang in OUTPUT_LANGS:
        validate_out_langs([lang])       # 不拋錯即通過
    assert "ko" in OUTPUT_LANGS
    assert "zh-CN" in OUTPUT_LANGS


def test_parse_out_langs_preserves_duplicates():
    """守 MUTATE: duplicates_deduped。

    parse 不去重（重複由 validate 擋）。
    """
    assert parse_out_langs("zh-TW,zh-TW") == ["zh-TW", "zh-TW"]


def test_map_track_lang_known_languages():
    """守 MUTATE: map_known_returns_other。

    7 種已知語言（含變體）都要正確映射。
    """
    assert map_track_lang("zh-TW") == "zh"
    assert map_track_lang("zh-Hant") == "zh"
    assert map_track_lang("en") == "en"
    assert map_track_lang("de-DE") == "de"
    assert map_track_lang("ja") == "ja"
    assert map_track_lang("ko") == "ko"


def test_map_track_lang_unknown_returns_other():
    """守 MUTATE: map_unknown_raises。

    未知軌語言 → "other"，不拋錯（寬鬆）。
    """
    assert map_track_lang("es") == "other"
    assert map_track_lang("xx") == "other"
    assert map_track_lang(None) == "other"
    assert map_track_lang("") == "other"


def test_resolve_explicit_source_prefers_source_lang():
    """守 MUTATE: lang_wins_over_source_lang。

    --source-lang 優先於 --lang。
    """
    assert resolve_explicit_source("ko", "en") == "ko"
    assert resolve_explicit_source("en", "ko") == "en"
    assert resolve_explicit_source("ja", None) == "ja"
    assert resolve_explicit_source(None, "de") == "de"


def test_resolve_explicit_source_none_is_auto():
    """守 MUTATE: none_not_auto。

    兩者都沒給 → None（自動模式）。
    """
    assert resolve_explicit_source(None, None) is None


def test_normalize_rejects_lookalike_prefix():
    """守 MUTATE: zh_lookalike_matched。

    zhuang/zhx 不能誤中 zh（使用者裁定：務必精確）。
    """
    with pytest.raises(CLIError):
        normalize_source_lang("zhuang")
    with pytest.raises(CLIError):
        normalize_source_lang("zhx")
    with pytest.raises(CLIError):
        normalize_source_lang("english")

@pytest.mark.parametrize("src", ["zh", "en", "ja", "ko", "de", "fr", "nl"])
def test_needs_translation_zh_tw_never_target(src):
    """zh-TW 永遠不是翻譯目標，不論來源語言。

    守的突變：needs_translation 第一行 `if target == "zh-TW": return False`
    被移除（或改成 return True）→ 本測試必紅。
    """
    assert needs_translation(src, "zh-TW") is False
