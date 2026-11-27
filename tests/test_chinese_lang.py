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
    """summarize 不該再有自己的一份。"""
    import youtube_summary.summarize as s

    assert not hasattr(s, "_is_chinese_lang"), "summarize 仍有私有 _is_chinese_lang"
    assert hasattr(s, "is_chinese_lang"), "summarize 沒有 import 共用版"


def test_same_helper_object_everywhere():
    """渲染層與摘要層用的是同一個函式物件，不是各自同名。"""
    import youtube_summary.render_common as rc
    import youtube_summary.render_md as rm
    import youtube_summary.summarize as sm

    assert sm.is_chinese_lang is rc.is_chinese_lang
    assert rm.is_chinese_chapter is rc.is_chinese_chapter
