"""階段輸出：讓 CLI 與未來的 UI 都能看到「現在做到哪裡」。

設計原則（2026-12-04）：
- 輸出到 stderr，不污染 stdout 的成果路徑
- 格式固定：`[3/6] 切分章節...（8 段，每段 20 分鐘）`
- 有 `YT_PROGRESS=0` 環境變數時完全靜音（測試與程式化呼叫用）
- 不做百分比估算 —— 抓不到真實總量的就不要編

未來接 UI 時，把 emit() 的實作換成事件推送即可，呼叫端不用改。
"""

from __future__ import annotations

import os
import sys
import time

_enabled = os.environ.get("YT_PROGRESS", "1") != "0"
_start = time.monotonic()
_step = 0
_total = 0


def start(total_steps: int) -> None:
    """設定總階段數並重置計時。"""
    global _step, _total, _start
    _step = 0
    _total = total_steps
    _start = time.monotonic()


def emit(message: str) -> None:
    """印出一個階段。自動遞增編號，附上累計秒數。"""
    global _step
    if not _enabled:
        return
    _step += 1
    prefix = f"[{_step}/{_total}]" if _total else f"[{_step}]"
    elapsed = time.monotonic() - _start
    print(f"{prefix} {message}（{elapsed:.0f}s）", file=sys.stderr, flush=True)


def note(message: str) -> None:
    """不佔編號的補充訊息（例如「第 3/8 章完成」）。"""
    if not _enabled:
        return
    elapsed = time.monotonic() - _start
    print(f"    {message}（{elapsed:.0f}s）", file=sys.stderr, flush=True)


def done(message: str = "完成") -> None:
    """全部結束。"""
    if not _enabled:
        return
    elapsed = time.monotonic() - _start
    print(f"✔ {message}（總計 {elapsed:.0f}s）", file=sys.stderr, flush=True)
