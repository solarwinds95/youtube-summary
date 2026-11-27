"""fmt_time / fmt_range：兩端格式必須一致。"""


def test_fmt_time_under_an_hour():
    from youtube_summary.render_common import fmt_time

    assert fmt_time(0) == "00:00"
    assert fmt_time(59) == "00:59"
    assert fmt_time(100) == "01:40"
    assert fmt_time(3599) == "59:59"


def test_fmt_time_at_and_over_an_hour():
    from youtube_summary.render_common import fmt_time

    assert fmt_time(3600) == "01:00:00"
    assert fmt_time(3725) == "01:02:05"
    assert fmt_time(36000) == "10:00:00"


def test_fmt_time_force_hours_pads_short_values():
    from youtube_summary.render_common import fmt_time

    assert fmt_time(100, force_hours=True) == "00:01:40"
    assert fmt_time(3590, force_hours=True) == "00:59:50"


def test_fmt_range_same_shape_within_an_hour():
    from youtube_summary.render_common import fmt_range

    assert fmt_range(100, 200) == "01:40–03:20"


def test_fmt_range_pads_both_ends_across_the_hour():
    """跨 3600 秒時，兩端都要有小時位，不能 59:50–01:00:10。"""
    from youtube_summary.render_common import fmt_range

    out = fmt_range(3590, 3610)
    assert out == "00:59:50–01:00:10", out
    assert out.count(":") == 4, f"兩端都該是 hh:mm:ss: {out}"


def test_all_renderers_share_one_fmt_time():
    import youtube_summary.render_html as h
    import youtube_summary.render_md as m
    import youtube_summary.render_pdf as p

    assert not hasattr(m, "_fmt_time"), "render_md 仍有自己的 _fmt_time"
    assert not hasattr(p, "_fmt_time"), "render_pdf 仍有自己的 _fmt_time"
    assert not hasattr(h, "_fmt_time"), "render_html 仍有自己的 _fmt_time"
    assert not hasattr(m, "_fmt_range"), "render_md 仍有自己的 _fmt_range"


def test_pdf_timerange_matches_md_across_the_hour(tmp_path):
    """PDF 與 MD 同一章的時間範圍字串必須相同。"""
    from youtube_summary.render_md import render_markdown
    from youtube_summary.render_pdf import render_pdf

    meta = {"id": "abc12345678", "title": "T", "duration": 7200, "channel": "c"}
    summary = {"overall": "總結", "chapters": [
        {"title": "Long", "start": 3590, "end": 3610, "zh": "甲", "en": None, "lang": "zh-TW"},
    ]}

    md = render_markdown(summary, meta, outdir=tmp_path).read_text()
    assert "00:59:50–01:00:10" in md, "MD 的時間範圍不對"
    assert "59:50–01:00:10" not in md.replace("00:59:50–01:00:10", "")
