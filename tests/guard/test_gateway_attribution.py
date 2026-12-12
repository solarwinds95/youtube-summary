"""S1 歸因核心測試。

這是給 CI 用的決策層測試，不呼叫真 Gateway。所有測試都用
FixtureGateway 注入合成事件，驗證 attribute_caller、run_info、
verify_agent_run 的規則表。
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

import pytest

from gateway_attribution import (
    AttributionError,
    attribute_caller,
    run_info,
    verify_agent_run,
)


class FixtureGateway:
    """測試用的 gateway 替身，不呼叫 openclaw。"""

    def __init__(self, tool_actions=None, runs=None):
        self.tool_actions_data = tool_actions or {"events": []}
        self.runs_data = runs or {}

    def tool_actions_since(self, after_ms: int, limit: int = 500) -> dict:
        return self.tool_actions_data

    def run_events(self, run_id: str, limit: int = 50) -> dict:
        return self.runs_data.get(run_id, {"events": []})

    def agent_run(self, run_id: str, limit: int = 50) -> dict:
        return self.runs_data.get(run_id, {"events": []})


def _event(action: str, session_key: str, run_id: str,
           occurred_at: int = 0, tool_call_id: str = "tc-1",
           **extra) -> dict:
    e = {
        "action": action,
        "sessionKey": session_key,
        "runId": run_id,
        "occurredAt": occurred_at,
        "toolCallId": tool_call_id,
    }
    e.update(extra)
    return e


def _started(session_key: str, run_id: str, occurred_at: int = 0,
             tool_call_id: str = "tc-1") -> dict:
    return _event("tool.action.started", session_key, run_id,
                  occurred_at, tool_call_id)


def _finished(tool_call_id: str = "tc-1") -> dict:
    return _event("tool.action.finished", "", "", 0, tool_call_id)


# ---- attribute_caller ----

def test_single_active_pair_passes():
    """守規則：單一活躍對 → 回 (sessionKey, runId)。"""
    gw = FixtureGateway(
        tool_actions={
            "events": [
                _started("agent:main:subagent:xyz", "run-1",
                         occurred_at=100, tool_call_id="tc-1")
            ]
        }
    )
    session_key, run_id = attribute_caller(gw, t0_ms=1000)
    assert session_key == "agent:main:subagent:xyz"
    assert run_id == "run-1"


def test_zero_events_retries_then_fails():
    """守規則：0 筆 → 重試 retries 次後 fail-closed。"""
    gw = FixtureGateway(tool_actions={"events": []})
    with pytest.raises(AttributionError) as excinfo:
        attribute_caller(gw, t0_ms=1000, retries=2, sleep=0)
    msg = str(excinfo.value)
    assert "視窗內 2 次查詢後仍無進行中的 tool.action（fail-closed）" in msg
    assert "無法歸因本次呼叫者" in msg


def test_multiple_pairs_fails():
    """守規則：超過 1 對 → fail（不能猜）。"""
    gw = FixtureGateway(
        tool_actions={
            "events": [
                _started("agent:main:subagent:a", "run-1",
                         occurred_at=100, tool_call_id="tc-1"),
                _started("agent:main:subagent:b", "run-2",
                         occurred_at=100, tool_call_id="tc-2"),
            ]
        }
    )
    with pytest.raises(AttributionError) as excinfo:
        attribute_caller(gw, t0_ms=1000)
    assert "視窗內有 2 組進行中的呼叫來源" in str(excinfo.value)


def test_next_cursor_fails():
    """守規則：nextCursor 存在 → fail（超出單頁）。"""
    gw = FixtureGateway(
        tool_actions={"events": [], "nextCursor": "abc"}
    )
    with pytest.raises(AttributionError) as excinfo:
        attribute_caller(gw, t0_ms=1000)
    assert "視窗內紀錄超過 500 筆" in str(excinfo.value)


def test_non_subagent_session_fails():
    """守規則：非 subagent sessionKey → fail。"""
    gw = FixtureGateway(
        tool_actions={
            "events": [
                _started("agent:main:dashboard", "run-1",
                         occurred_at=100, tool_call_id="tc-1")
            ]
        }
    )
    with pytest.raises(AttributionError) as excinfo:
        attribute_caller(gw, t0_ms=1000)
    assert "本次呼叫者不是 subagent session（agent:main:dashboard）" in str(
        excinfo.value
    )


def test_finished_not_active():
    """守規則：已 finished 的不算活躍。"""
    gw = FixtureGateway(
        tool_actions={
            "events": [
                _started("agent:main:subagent:xyz", "run-1",
                         occurred_at=100, tool_call_id="tc-1"),
                _finished(tool_call_id="tc-1"),
            ]
        }
    )
    with pytest.raises(AttributionError) as excinfo:
        attribute_caller(gw, t0_ms=1000)
    assert "視窗內 4 次查詢後仍無進行中的 tool.action（fail-closed）" in str(
        excinfo.value
    )


def test_outside_window_ignored():
    """守規則：視窗外不算。"""
    gw = FixtureGateway(
        tool_actions={
            "events": [
                _started("agent:main:subagent:xyz", "run-1",
                         occurred_at=2000, tool_call_id="tc-1")
            ]
        }
    )
    with pytest.raises(AttributionError) as excinfo:
        attribute_caller(gw, t0_ms=1000)
    assert "視窗內 4 次查詢後仍無進行中的 tool.action（fail-closed）" in str(
        excinfo.value
    )


# ---- run_info ----

def test_run_info_missing():
    """守規則：run 不存在於 Gateway 記錄 → fail。"""
    gw = FixtureGateway(runs={"run-1": {"events": []}})
    with pytest.raises(AttributionError) as excinfo:
        run_info(gw, "run-999")
    assert "run run-999 不存在於 Gateway 記錄" in str(excinfo.value)


def test_run_info_not_subagent():
    """守規則：非 subagent sessionKey → fail。"""
    gw = FixtureGateway(
        runs={
            "run-1": {
                "events": [
                    _event("tool.action.started", "agent:main:dashboard",
                           "run-1")
                ]
            }
        }
    )
    with pytest.raises(AttributionError) as excinfo:
        run_info(gw, "run-1")
    assert (
        "run run-1 不是 subagent run（sessionKey=agent:main:dashboard）"
        in str(excinfo.value)
    )


def test_run_info_returns_session_key():
    """守規則：單一 subagent run → 回 sessionKey。"""
    gw = FixtureGateway(
        runs={
            "run-1": {
                "events": [
                    _event("tool.action.started",
                           "agent:main:subagent:xyz", "run-1")
                ]
            }
        }
    )
    assert run_info(gw, "run-1") == "agent:main:subagent:xyz"


# ---- verify_agent_run ----

def test_verify_agent_run_requires_finished_succeeded():
    """守規則：run 必須有 agent.run.finished 與 status=succeeded，
    且 sessionKey 為 subagent；否則 fail。"""
    gw = FixtureGateway(
        runs={
            "run-1": {
                "events": [
                    _event("agent.run.started",
                           "agent:main:subagent:xyz", "run-1")
                ]
            }
        }
    )
    with pytest.raises(AttributionError) as excinfo:
        verify_agent_run(gw, "run-1", "審查者")
    assert (
        "不是 Gateway 記錄中已成功結束的 subagent run"
        in str(excinfo.value)
    )


def test_verify_agent_run_passes():
    """守規則：run 有 agent.run.finished + succeeded +
    subagent sessionKey → 通過。"""
    gw = FixtureGateway(
        runs={
            "run-1": {
                "events": [
                    _event("agent.run.finished",
                           "agent:main:subagent:xyz", "run-1",
                           status="succeeded")
                ]
            }
        },
    )
    verify_agent_run(gw, "run-1", "審查者")

def test_main_writes_to_given_absolute_path(tmp_path, monkeypatch):
    """守 M1 突變：刪掉 main() 的 REVIEW_RECORD_PATH 覆寫，這條必須紅。"""
    import gateway_attribution as ga

    class OKGateway:
        """所有驗證都過的假 Gateway。"""
        def _run(self, run_id):
            key = ("agent:main:subagent:reviewer"
                   if run_id.startswith("111")
                   else "agent:main:subagent:implementer")
            return {"events": [{
                "runId": run_id,
                "sessionKey": key,
                "action": "agent.run.finished",
                "status": "succeeded",
            }]}

        def agent_run(self, run_id, limit=50):
            return self._run(run_id)

        def run_events(self, run_id, limit=50):
            return self._run(run_id)

    monkeypatch.setattr(ga, "RealGateway", lambda: OKGateway())
    out = tmp_path / "reviews.jsonl"
    rc = ga.main(["record", "deadbeef" * 5, "PASS",
                  "11111111-1111-4111-8111-111111111111",
                  "22222222-2222-4222-8222-222222222222",
                  "t", str(out)])
    assert rc == 0
    assert out.exists(), "紀錄必須寫到第 6 個參數指定的路徑"


def test_main_rejects_relative_record_path(tmp_path, monkeypatch):
    """守必修 1：相對路徑必須被拒絕（rc=2）。"""
    import gateway_attribution as ga
    monkeypatch.chdir(tmp_path)
    rc = ga.main(["record", "deadbeef" * 5, "PASS",
                  "11111111-1111-4111-8111-111111111111",
                  "22222222-2222-4222-8222-222222222222",
                  "t", "relative.jsonl"])
    assert rc == 2
    assert not (tmp_path / "relative.jsonl").exists()
