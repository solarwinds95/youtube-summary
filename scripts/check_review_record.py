#!/usr/bin/env python3
"""check_review_record (H21 candidate, D3)：這個 tree 有沒有審查紀錄授權此實作者提交。

用法：check_review_record.py <openclaw-reviews.jsonl> <tree> <implementer_run>
  rc=0  通過。stdout 印出授權的審查者 run id（commit-msg 接著要求該 run 已成功結束）。
  rc=1  不通過：沒有此 tree 的紀錄；最新紀錄不是 PASS；審查者=實作者（run 或 session）；實作者≠Delegated-By。
  rc=2  紀錄損毀或欄位缺漏（fail-closed）。

規則：同一 tree 只看「最後一筆」紀錄（後寫的覆蓋先寫的）。它必須是 PASS，
reviewer_run ≠ implementer_run（reviewer_session ≠ implementer_session；缺少 session 欄位即拒絕），且 implementer_run 等於本次 commit 的 Delegated-By。
紀錄檔由 record_review.sh 寫入；本程式只讀。
"""
from __future__ import annotations

import json
import sys

REQUIRED = ("tree", "verdict", "reviewer_run", "implementer_run")


def main(argv: list[str]) -> int:
    if len(argv) != 4:
        print("usage: check_review_record.py <reviews.jsonl> <tree> <implementer_run>",
              file=sys.stderr)
        return 2
    path, tree, impl = argv[1:]
    try:
        with open(path, encoding="utf-8") as f:
            lines = [ln for ln in f.read().splitlines() if ln.strip()]
    except FileNotFoundError:
        print("尚無任何審查紀錄", file=sys.stderr)
        return 1
    last = None
    for n, ln in enumerate(lines, 1):
        try:
            rec = json.loads(ln)
        except json.JSONDecodeError as ex:
            print(f"審查紀錄第 {n} 行損毀（fail-closed）：{ex}", file=sys.stderr)
            return 2
        if not isinstance(rec, dict) or any(k not in rec for k in REQUIRED):
            print(f"審查紀錄第 {n} 行缺欄位（需要 {REQUIRED}，fail-closed）", file=sys.stderr)
            return 2
        if rec["tree"] == tree:
            last = rec
    if last is None:
        print(f"沒有 tree {tree} 的審查紀錄", file=sys.stderr)
        return 1
    if last["verdict"] != "PASS":
        print(f"tree {tree} 最新審查結果是 {last['verdict']}", file=sys.stderr)
        return 1
    if last["reviewer_run"] == last["implementer_run"]:
        print("審查者與實作者是同一個 run（自審）", file=sys.stderr)
        return 1
    if not last.get("reviewer_session") or not last.get("implementer_session"):
        print("審查紀錄缺少 session 欄位（舊版寫入器，無法證明審查者身份，fail-closed）", file=sys.stderr)
        return 1
    rs = last.get("reviewer_session")
    if rs and rs == last.get("implementer_session"):
        print(f"審查者與實作者同屬 session {rs}（同 session 自審）", file=sys.stderr)
        return 1
    if last["implementer_run"] != impl:
        print(f"審查紀錄的實作者 {last['implementer_run']} 與 Delegated-By {impl} 不符",
              file=sys.stderr)
        return 1
    print(last["reviewer_run"])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
