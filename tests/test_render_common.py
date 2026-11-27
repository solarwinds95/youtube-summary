"""render_common 的行為驗証。"""


def test_slugify_empty_returns_fallback():
    from youtube_summary.render_common import slugify

    assert slugify("") == "untitled"
    assert slugify("   ") == "untitled"
    assert slugify(None) == "untitled"


def test_slugify_normal_cases():
    from youtube_summary.render_common import slugify

    assert slugify("Hello World") == "Hello-World"
    assert slugify("a b  c") == "a-b-c"
    assert slugify("中文標題") == "中文標題"


def test_slugify_caps_at_50():
    from youtube_summary.render_common import slugify

    assert len(slugify("x" * 200)) <= 50


def test_slugify_strips_leading_trailing_dashes():
    from youtube_summary.render_common import slugify

    assert not slugify("---abc---").startswith("-")
    assert not slugify("---abc---").endswith("-")


def test_all_renderers_share_one_slugify():
    """三個 render 不該再有自己的 _slugify。"""
    import youtube_summary.render_md as m
    import youtube_summary.render_pdf as p

    assert not hasattr(m, "_slugify"), "render_md 仍有自己的 _slugify"
    assert not hasattr(p, "_slugify"), "render_pdf 仍有自己的 _slugify"


def test_all_renderers_share_one_is_chinese():
    import youtube_summary.render_html as h
    import youtube_summary.render_md as m

    assert not hasattr(m, "_is_chinese"), "render_md 仍有自己的 _is_chinese"
    assert not hasattr(h, "_is_chinese"), "render_html 仍有自己的 _is_chinese"


def test_is_chinese_chapter():
    from youtube_summary.render_common import is_chinese_chapter

    assert is_chinese_chapter({"lang": "zh-TW"})
    assert is_chinese_chapter({"lang": "zh"})
    assert not is_chinese_chapter({"lang": "en"})
    assert not is_chinese_chapter({})
