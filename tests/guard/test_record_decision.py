"""S2 寫入決策測試。

驗證 record_decision 的規則表：
- 審查者 / 實作者 run 必須存在於 Gateway 記錄且為 subagent
- 自審（同一 run）與同 session 均被拒絕
- 合法決策會寫入 openclaw-reviews.jsonl 並回傳紀錄
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

import pytest

from gateway_attribution import (
    AttributionError,
    record_decision,
    run_info,
)


class FixtureGateway:
    """測試用的 gateway 替身，不呼叫 openclaw。"""

    def __init__(self, runs=None):
        self.runs_data = runs or {}

    def run_events(self, run_id: str, limit: int = 50) -> dict:
        return self.runs_data.get(run_id, {"events": []})


def _event(action: str, session_key: str, run_id: str,
           occurred_at: int = 0) -> dict:
    return {
        "action": action,
        "sessionKey": session_key,
        "runId": run_id,
        "occurredAt": occurred_at,
    }


def _subagent_run(session_key: str, run_id: str) -> dict:
    return {"events": [_event("tool.action.started", session_key, run_id)]}


# ---- W03: 審查者 run 不存在 ----

def test_w03_missing_run_refused():
    """W03：審查者 run 不存在於 Gateway 記錄 → 拒絕。"""
    gw = FixtureGateway(
        runs={"impl-1": _subagent_run("agent:main:subagent:xyz", "impl-1")}
    )
    with pytest.raises(AttributionError) as excinfo:
        record_decision(gw, "tree", "PASS", "rev-missing", "impl-1", "note")
    assert "run rev-missing 不存在於 Gateway 記錄" in str(excinfo.value)


# ---- W04: 審查者 run 不是 subagent ----

def test_w04_non_subagent_refused():
    """W04：審查者 run 不是 subagent → 拒絕。"""
    gw = FixtureGateway(
        runs={
            "rev-1": {"events": [_event("tool.action.started",
                                      "agent:main:dashboard", "rev-1")]},
            "impl-1": _subagent_run("agent:main:subagent:abc", "impl-1"),
        }
    )
    with pytest.raises(AttributionError) as excinfo:
        record_decision(gw, "tree", "PASS", "rev-1", "impl-1", "note")
    assert (
        "run rev-1 不是 subagent run（sessionKey=agent:main:dashboard）"
        in str(excinfo.value)
    )


# ---- W05: 合法寫入 ----

def test_w05_valid_records_and_writes(tmp_path, monkeypatch):
    """W05：合法決策會寫入 jsonl 並回傳紀錄。"""
    out = tmp_path / "openclaw-reviews.jsonl"
    monkeypatch.setattr("gateway_attribution.REVIEW_RECORD_PATH", out)
    gw = FixtureGateway(
        runs={
            "rev-1": _subagent_run("agent:main:subagent:xyz", "rev-1"),
            "impl-1": _subagent_run("agent:main:subagent:abc", "impl-1"),
        }
    )
    rec = record_decision(gw, "tree-abc", "PASS", "rev-1", "impl-1", "note")
    assert rec["reviewer_run"] == "rev-1"
    assert rec["implementer_run"] == "impl-1"
    line = out.read_text(encoding="utf-8").strip()
    assert '"reviewer_run": "rev-1"' in line
    assert '"implementer_run": "impl-1"' in line


# ---- W07: 實作者 run 不存在 ----

def test_w07_implementer_missing_refused():
    """W07：實作者 run 不存在於 Gateway 記錄 → 拒絕。"""
    gw = FixtureGateway(
        runs={"rev-1": _subagent_run("agent:main:subagent:xyz", "rev-1")}
    )
    with pytest.raises(AttributionError) as excinfo:
        record_decision(gw, "tree", "PASS", "rev-1", "impl-missing", "note")
    assert "run impl-missing 不存在於 Gateway 記錄" in str(excinfo.value)


# ---- 自審 ----

def test_self_review_refused():
    """自審：reviewer 與 implementer 為同一 run → 拒絕。"""
    gw = FixtureGateway(
        runs={"rev-1": _subagent_run("agent:main:subagent:xyz", "rev-1")}
    )
    with pytest.raises(AttributionError) as excinfo:
        record_decision(gw, "tree", "PASS", "rev-1", "rev-1", "note")
    assert "審查者與實作者相同（自審）" in str(excinfo.value)


# ---- 同 session ----

def test_same_session_refused():
    """同 session：兩 run 的 sessionKey 相同 → 拒絕。"""
    gw = FixtureGateway(
        runs={
            "rev-1": _subagent_run("agent:main:subagent:xyz", "rev-1"),
            "impl-1": _subagent_run("agent:main:subagent:xyz", "impl-1"),
        }
    )
    with pytest.raises(AttributionError) as excinfo:
        record_decision(gw, "tree", "PASS", "rev-1", "impl-1", "note")
    assert "審查者與實作者相同（自審）" in str(excinfo.value)


# ---- M1 守門：第一道檢查必須獨立發生作用 ----

class SameRunDifferentSessionGateway:
    """同一 run_id 連續兩次解析出不同 sessionKey（極端/防禦情境）。

    用來驗證 M1：第一道檢查 `reviewer_run == implementer_run` 必須獨立
    發生作用，不能被第二道 `s_rev == s_impl` 掩護。若同一 run_id 傳回
    不同 sessionKey，第二道檢查不會觸發；此時若無第一道檢查，自審
    將漏過。測試證明第一道檢查獨立發生作用，從而讓突變 M1
    （移除第一道）被 KILLED。
    """

    def __init__(self):
        self._calls = 0

    def run_events(self, run_id: str, limit: int = 50) -> dict:
        self._calls += 1
        key = "agent:main:subagent:aaa" if self._calls == 1 else "agent:main:subagent:bbb"
        return {
            "events": [
                {"action": "tool.action.started", "sessionKey": key, "runId": run_id}
            ]
        }


def test_self_review_first_check_independent_guards_M1():
    """守 M1：同一 run_id（reviewer_run == implementer_run）時，第一道檢查
    （字串比較）必須獨立拒絕，不能依賴第二道 sessionKey 比較。

    若同一 run_id 連續兩次解析出不同 sessionKey（極端情境），第二道
    檢查不會觸發；此時若無第一道檢查，自審將漏過。測試證明第一
    道檢查獨立發生作用，從而讓突變 M1（移除第一道）被 KILLED。
    """
    gw = SameRunDifferentSessionGateway()
    with pytest.raises(AttributionError) as excinfo:
        record_decision(gw, "tree", "PASS", "rev-1", "rev-1", "note")
    assert "審查者與實作者相同（自審）" in str(excinfo.value)


# ---- M4: run_info 多 sessionKey fail-closed ----

class MultiSessionGateway:
    """單次呼叫 run_events 回兩個不同 sessionKey 的同一 run。"""

    def __init__(self, keys):
        self._keys = keys

    def run_events(self, run_id: str, limit: int = 50) -> dict:
        return {
            "events": [
                {"action": "tool.action.started", "sessionKey": k, "runId": run_id}
                for k in self._keys
            ]
        }


def test_run_info_multi_sessionkey_refused_guards_M4():
    """守 M4：run 對應多個 sessionKey → fail-closed。

    單次呼叫 run_events 回兩個不同 sessionKey（aaa、bbb）的同一 run，
    keys = [aaa, bbb]，len(keys) == 2，必須 _fail。若移除
    `if len(keys) != 1` 檢查，程式會靜默走 keys[0]，沒有任何測試抗議。
    """
    gw = MultiSessionGateway(["agent:main:subagent:aaa", "agent:main:subagent:bbb"])
    with pytest.raises(AttributionError) as excinfo:
        run_info(gw, "rev-1")
    assert "對應多個 sessionKey" in str(excinfo.value)
