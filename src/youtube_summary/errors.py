"""Shared exception hierarchy for the youtube-summary pipeline.

All domain errors inherit from YoutubeSummaryError, so a caller can catch
the whole pipeline with one clause. RuntimeError as the base keeps
compatibility with code that already catches it.
"""


class YoutubeSummaryError(RuntimeError):
    """Base for every domain error raised by this package."""


class ConfigError(YoutubeSummaryError):
    """Configuration is not compliant (local_guard)."""


class FetchError(YoutubeSummaryError):
    """Fetching metadata, subtitles, audio or video failed."""

    def __init__(self, kind: str, message: str) -> None:
        super().__init__(message)
        self.kind = kind


class TranscribeError(YoutubeSummaryError):
    """Transcription failed."""


class ChapterError(YoutubeSummaryError):
    """Chapter splitting failed."""


class SummaryError(YoutubeSummaryError):
    """Summary generation failed."""


class FrameError(YoutubeSummaryError):
    """Frame extraction or description failed."""


class RenderError(YoutubeSummaryError):
    """Rendering to Markdown, PDF or HTML failed."""


class PDFError(RenderError):
    """PDF rendering failed (subclass of RenderError)."""


class LLMError(YoutubeSummaryError):
    """LLM call failed or was refused by the compliance guard."""


class CLIError(YoutubeSummaryError):
    """Command-line layer error."""

    def __init__(self, message: str, kind: str = "cli") -> None:
        super().__init__(message)
        self.kind = kind
