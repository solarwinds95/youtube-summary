"""check_existing：逐格式回報既有產出，不是只看 md。

檔名規則與 renderer 一致：md、pdf 帶 slug（<vid>-<slug>.ext），html 不帶（<vid>.html）。
"""

from youtube_summary.cli import check_existing

VID = "abc123"
FORMATS = ["md", "pdf", "html"]


def test_all_three_present_nothing_missing(tmp_path):
    (tmp_path / f"{VID}-slug.md").write_text("x", encoding="utf-8")
    (tmp_path / f"{VID}-slug.pdf").write_bytes(b"%PDF")
    (tmp_path / f"{VID}.html").write_text("x", encoding="utf-8")
    found, missing = check_existing(tmp_path, VID, FORMATS)
    assert found == {
        "md": tmp_path / f"{VID}-slug.md",
        "pdf": tmp_path / f"{VID}-slug.pdf",
        "html": tmp_path / f"{VID}.html",
    }
    assert missing == []


def test_only_md_present_reports_pdf_and_html_missing(tmp_path):
    (tmp_path / f"{VID}-slug.md").write_text("x", encoding="utf-8")
    found, missing = check_existing(tmp_path, VID, FORMATS)
    assert found == {"md": tmp_path / f"{VID}-slug.md"}
    assert missing == ["pdf", "html"]


def test_nothing_present_keeps_requested_order(tmp_path):
    found, missing = check_existing(tmp_path, VID, ["html", "pdf", "md"])
    assert found == {}
    assert missing == ["html", "pdf", "md"], "缺的格式應保持請求的順序"


def test_missing_dir_means_everything_missing(tmp_path):
    found, missing = check_existing(tmp_path / "does-not-exist", VID, FORMATS)
    assert found == {}
    assert missing == FORMATS
