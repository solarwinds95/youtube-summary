"""錯誤型別層級驗證。"""


def test_all_domain_errors_share_base():
    """所有領域錯誤都繼承 YoutubeSummaryError 與 RuntimeError。"""
    from youtube_summary.errors import (
        YoutubeSummaryError,
        ChapterError,
        SummaryError,
        FetchError,
        TranscribeError,
        FrameError,
        PDFError,
        RenderError,
        LLMError,
        CLIError,
    )
    for cls in (
        ChapterError,
        SummaryError,
        FetchError,
        TranscribeError,
        FrameError,
        PDFError,
        RenderError,
        LLMError,
        CLIError,
    ):
        assert issubclass(cls, YoutubeSummaryError), f"{cls.__name__} 未繼承基底"
        assert issubclass(cls, RuntimeError), f"{cls.__name__} 未繼承 RuntimeError"


def test_single_render_error_class():
    """render_md 與 render_html 的 RenderError 必須是同一個 class。"""
    from youtube_summary.render_md import RenderError as A
    from youtube_summary.render_html import RenderError as B

    assert A is B, "render_md 與 render_html 各自定義了 RenderError"
