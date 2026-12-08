"""is_chinese_lang 與 is_chinese_chapter 必須一致。"""

import pytest


@pytest.mark.parametrize("lang", ["zh", "zh-TW", "zh-CN", "zh-Hans", "zh-Hant", "ZH-TW", "Zh"])
def test_chinese_variants_are_chinese(lang):
    from youtube_summary.render_common import is_chinese_lang

    assert is_chinese_lang(lang) is True


@pytest.mark.parametrize("lang", ["en", "en-US", "ja", "ko", "", None])
def test_non_chinese_is_not_chinese(lang):
    from youtube_summary.render_common import is_chinese_lang

    assert is_chinese_lang(lang) is False


def test_chapter_helper_agrees_with_string_helper():
    """兩層包裝不能給出不同答案。"""
    from youtube_summary.render_common import is_chinese_chapter, is_chinese_lang

    for lang in ("zh-TW", "zh", "zh-Hant", "en", "", None):
        chapter = {"lang": lang} if lang is not None else {}
        assert is_chinese_chapter(chapter) is is_chinese_lang(lang or ""), lang


def test_missing_lang_key_is_not_chinese():
    from youtube_summary.render_common import is_chinese_chapter

    assert is_chinese_chapter({}) is False
    assert is_chinese_chapter({"lang": None}) is False


def test_summarize_uses_the_shared_helper():
    """summarize 不再使用 is_chinese_lang（工單 04 移除英文路徑後已無呼叫端）。"""
    import youtube_summary.summarize as s

    assert not hasattr(s, "_is_chinese_lang"), "summarize 仍有私有 _is_chinese_lang"
    assert not hasattr(s, "is_chinese_lang"), \
        "summarize 已無使用者，不該再 import is_chinese_lang"


def test_same_helper_object_everywhere():
    """is_chinese_chapter 仍定義在 render_common，但 renderer 不再 import 它。

    工單 04 移除 summarize 的 is_chinese_lang 依賴，工單 05 移除 renderer 的
    is_chinese_chapter 閘門。定義本身保留（其他模組可能還用），但已無呼叫端。
    """
    import youtube_summary.render_common as rc
    import youtube_summary.render_md as rm
    import youtube_summary.render_html as rh
    import youtube_summary.render_pdf as rp

    assert hasattr(rc, "is_chinese_chapter"), "render_common 必須保留定義"
    for mod in (rm, rh, rp):
        assert not hasattr(mod, "is_chinese_chapter"), \
            f"{mod.__name__} 不該再 import is_chinese_chapter（閘門已移除）"
