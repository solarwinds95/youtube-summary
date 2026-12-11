"""歸因核心：從 Gateway 事件中辨識本次呼叫者。

這是給 CI 用的決策層模組。RealGateway 是唯一會呼叫 openclaw 的
地方；attribute_caller、run_info、verify_agent_run 都是純函式，
收注入的 gateway 物件，不直接碰外部服務。
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import time


class AttributionError(Exception):
    """歸因失敗（fail-closed）。呼叫者應將其視為拒絕。"""


SUBAGENT_RE = re.compile(r"agent:[^:]+:subagent:")


class RealGateway:
    """唯一會呼叫 openclaw 的地方。正式 CLI 只使用此類別。"""

    def tool_actions_since(self, after_ms: int, limit: int = 500) -> dict:
        proc = subprocess.run(
            [
                "openclaw", "audit",
                "--kind", "tool_action",
                "--after", str(after_ms),
                "--limit", str(limit),
                "--json",
            ],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            raise AttributionError(
                f"openclaw audit 失敗（fail-closed）：{proc.stderr[:200]}"
            )
        return json.loads(proc.stdout)

    def run_events(self, run_id: str, limit: int = 50) -> dict:
        proc = subprocess.run(
            ["openclaw", "audit", "--run", run_id, "--json",
             "--limit", str(limit)],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            raise AttributionError(
                f"openclaw audit 失敗（fail-closed）：{proc.stderr[:200]}"
            )
        return json.loads(proc.stdout)

    def agent_run(self, run_id: str, limit: int = 50) -> dict:
        proc = subprocess.run(
            ["openclaw", "audit", "--run", run_id, "--kind",
             "agent_run", "--json", "--limit", str(limit)],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            raise AttributionError(
                f"openclaw audit 失敗（fail-closed）：{proc.stderr[:200]}"
            )
        return json.loads(proc.stdout)


def _fail(msg: str) -> None:
    print(msg, file=sys.stderr)
    raise AttributionError(msg)


def attribute_caller(gw, t0_ms: int, window_ms: int = 2000,
                     retries: int = 4, sleep: float = 0.5):
    """歸因本次呼叫者。

    規則：
      - 單一活躍對 → 回 (sessionKey, runId)
      - 0 筆 → 重試 retries 次後 fail-closed
      - 超過 1 對 → fail（不能猜）
      - nextCursor 存在 → fail（超出單頁）
      - 非 subagent sessionKey → fail
      - 已 finished 的不算活躍；視窗外也不算

    守規則：單一活躍對 / 0 筆重試後 fail-closed /
      超過1對失敗 / nextCursor 失敗 / 非 subagent sessionKey 失敗 /
      已 finished 不算活躍 / 視窗外不算
    """
    for attempt in range(1, retries + 1):
        result = gw.tool_actions_since(t0_ms - window_ms, limit=500)
        if result.get("nextCursor"):
            _fail(
                "視窗內紀錄超過 500 筆，無法保證單一來源（fail-closed）"
            )
        events = result.get("events", [])
        done = {
            e.get("toolCallId")
            for e in events
            if e.get("action") == "tool.action.finished"
        }
        live = [
            e for e in events
            if e.get("action") == "tool.action.started"
            and e.get("occurredAt", 0) <= t0_ms
            and e.get("toolCallId") not in done
        ]
        pairs = sorted(
            {(e.get("sessionKey", ""), e.get("runId", "")) for e in live}
        )
        if not pairs:
            if attempt < retries:
                time.sleep(sleep)
                continue
            _fail(
                f"視窗內 {retries} 次查詢後仍無進行中的 tool.action（fail-closed）\n"
                f"無法歸因本次呼叫者"
            )
        if len(pairs) != 1:
            _fail(
                f"視窗內有 {len(pairs)} 組進行中的呼叫來源，"
                f"無法歸因（fail-closed）：{pairs}"
            )
        s, r = pairs[0]
        if not SUBAGENT_RE.match(s):
            _fail(f"本次呼叫者不是 subagent session（{s}）")
        return s, r
    _fail("無法歸因本次呼叫者")


def run_info(gw, run_id: str) -> str:
    """取得 run 的 sessionKey，要求存在且為 subagent。

    守規則：run 不存在於 Gateway 記錄 → fail；
      run 對應多個 sessionKey → fail；非 subagent sessionKey → fail
    """
    result = gw.run_events(run_id, limit=50)
    events = result.get("events", [])
    keys = sorted(
        {e["sessionKey"] for e in events
         if e.get("runId") == run_id and e.get("sessionKey")}
    )
    if not keys:
        _fail(f"run {run_id} 不存在於 Gateway 記錄")
    if len(keys) != 1:
        _fail(
            f"run {run_id} 對應多個 sessionKey（fail-closed）：{keys}"
        )
    key = keys[0]
    if not SUBAGENT_RE.match(key):
        _fail(
            f"run {run_id} 不是 subagent run（sessionKey={key}）"
        )
    return key


def verify_agent_run(gw, run_id: str, role: str) -> None:
    """驗證 run 已成功結束且為 subagent。

    守規則：run 必須有 agent.run.finished 與 status=succeeded，
      且 sessionKey 為 subagent；否則 fail
    """
    result = gw.agent_run(run_id, limit=50)
    events = result.get("events", [])
    mine = [
        e for e in events
        if e.get("runId") == run_id
        and SUBAGENT_RE.match(e.get("sessionKey", ""))
    ]
    ok = any(
        e.get("action") == "agent.run.finished"
        and e.get("status") == "succeeded"
        for e in mine
    )
    if not ok:
        _fail(
            f"{role}={run_id} 不是 Gateway 記錄中已成功結束的 subagent run"
        )
