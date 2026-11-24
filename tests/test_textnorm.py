"""Tests for youtube_summary.textnorm.normalize_punct."""

from __future__ import annotations

import pytest

from youtube_summary.textnorm import normalize_punct


def test_punct_cjk_converted():
    assert normalize_punct("很好,我們") == "很好，我們"


def test_punct_ascii_untouched():
    assert normalize_punct("hello, world") == "hello, world"


def test_punct_one_side_ascii():
    assert normalize_punct("中文, and") == "中文, and"


def test_punct_number_untouched():
    assert normalize_punct("版本 1.5") == "版本 1.5"


def test_punct_all_six_types():
    text = "是的,對。嗎?不!結束;下一項:好"
    assert normalize_punct(text) == "是的，對。嗎？不！結束；下一項：好"


def test_punct_quote_boundary():
    assert normalize_punct("他說:「好」") == "他說：「好」"


def test_punct_noop_on_clean_text():
    assert normalize_punct("已經是全形，的話。") == "已經是全形，的話。"


def test_punct_empty_string():
    assert normalize_punct("") == ""
