#!/usr/bin/env python3
"""check_test_name_regression.py — 比對凍結 inventory 與當前收集的測試名。

## 為什麼需要（2026-12-09 實測）

`check_fake_tests.py` 能抓空殼、死碼、未收集，但**抓不到「def 行被吃掉」**：
那種情況下函式名從檔案裡消失，AST 兩邊都看不到它。

今天實際發生過：
```python
def test_prev():
    assert True
    x = 1
    assert x == 1


    x = 2             ← def 行被吃，殘段變成上一個測試的 body
    assert x == 2
```
`test_empty_out_lang_exits_nonzero` 空轉了一整天沒人發現。

## 為什麼基線不用 HEAD（同一天實測）

`git reset --hard` 會先改寫工作區再更新 ref，HEAD 與工作區同時被移動，
所以「HEAD 對工作區的差集」本來就看不到——那不是 inventory 的必要理由，
而是 `git diff HEAD` 這個方法本身的錯。

真正的理由只有一個：inventory 的 diff 就是「這批改動動了哪些測試」的意圖紀錄。
inventory 是凍結後隨 commit 提交，讓審查者能看到這次改動涉及哪些測試。

## 用法

    # 驗收通過後，更新 inventory（寫入 tests/inventory.txt）
    .venv/bin/python scripts/check_test_name_regression.py --update

    # 第一次建立基線（只做一次；之後一律用 --update）
    .venv/bin/python scripts/check_test_name_regression.py --init

    # 檢查（ci-local / CI）
    .venv/bin/python scripts/check_test_name_regression.py

    # 總數閘門（手動用；ci-local 與 CI 不帶）
    .venv/bin/python scripts/check_test_name_regression.py --expect-total 882

    # 接受測試移除（每行一個 Removes-Test: <path>::<name>）
    .venv/bin/python scripts/check_test_name_regression.py --update \
        --accept-removals removals.txt

## 已知的操作陷阱

`--expect-total` 只在 `--update` 路徑擋寫入（`:226–230`）；ci-local 與 CI 不帶它。

## 判準

以「檔名::測試名」為 key（不是只比名字），分兩層：

- 函式層（切掉 `[..]` 後綴）：inventory 有、現在沒有 → **消失**（error，rc=1）
  若用 `--accept-removals <清單檔>` 對該函式的全部案例宣告，可接受。
- 案例層（完整 node id 含 `[..]`）：inventory 有、現在沒有 → **消失**（error，rc=1）
  若用 `--accept-removals <清單檔>` 對該完整 id 宣告，可接受。

（`--accept-removals` 讀的是**檔案**，不是 commit message。那份清單可以同時貼進
commit message 當作給人看的說明，但程式不讀 commit。會讀 commit message 的是
工單 15 之後的版本。）
- 現在有、inventory 沒有 → **新增**（info，不擋；但要 --update 記錄）

## --update 的安全規則

若檢測到消失的條目（missing 非空）且未提供 `--accept-removals`，
拒絕寫入，rc=1，列出消失條目。

若提供 `--accept-removals <file>`，讀取的集合必須**恰好等於**
案例層 missing（多了、少了都 rc=1）。只有兩者相等時才寫入 inventory。

若 inventory 不存在，`--update` **不會**自動建立，rc=2。
要從無到有建立必須明確用 `--init`。

為什麼：若 `--update` 能從無到有建立，只要 mv 掉 inventory 再跑 --update，
任何被刪的測試都會被當成新基線 —— 這是實測過的繞過（2026-12-10）。

## 限制（誠實揭露）

- 只看名字層級。同一個測試的 body 被整個換掉，收集 ID 不變，這支看不到
  （那要靠 `check_fake_tests.py` 的空殼/死碼檢查，以及突變測試）。
- inventory 是手動更新的。忘記更新時，「新增」會持續出現，但不會擋。
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INVENTORY = ROOT / "tests" / "inventory.txt"
PYTEST = ROOT / ".venv" / "bin" / "pytest"


def collect() -> tuple[list[str], str]:
    """回傳 (node id 清單, stderr)。收集失敗時 stderr 非空。"""
    exe = str(PYTEST) if PYTEST.exists() else "pytest"
    r = subprocess.run(
        [exe, "tests", "--collect-only", "-q"],
        cwd=ROOT, capture_output=True, text=True,
    )
    if r.returncode not in (0, 5):
        return [], r.stderr or r.stdout
    ids = [ln.strip() for ln in r.stdout.splitlines() if "::" in ln]
    return ids, r.stderr


def read_baseline(rev: str) -> tuple[set[str], str]:
    """從 git rev 讀 tests/inventory.txt。回傳 (行集合, 錯誤訊息)。"""
    if rev == "0" * 40:
        return set(), ("GATE_BASE 是 40 個 0（首次 push 事件），不可當基線。"
                       "請提供真實的 base sha。")
    r = subprocess.run(
        ["git", "show", f"{rev}:tests/inventory.txt"],
        cwd=ROOT, capture_output=True, text=True,
    )
    if r.returncode != 0:
        return set(), (f"無法從 base {rev} 讀取 tests/inventory.txt："
                       f"{(r.stderr or '').strip()[:200]}")
    return set(r.stdout.splitlines()), ""


def read_inventory_file(path: str) -> tuple[set[str], str]:
    """讀檔案型基線（--base-inventory），切行用 splitlines()。"""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError as e:
        return set(), f"無法讀取基線檔案 {path}：{e}"
    lines = text.splitlines()
    if not lines:
        return set(), "基線檔案是空的（0 條）——這不是「所有測試都是新增」，是基線損毀。"
    return set(lines), ""



def resolve_base(arg_base: str | None) -> str:
    """優序：--base > GATE_BASE > origin/master。都沒有回空字串。"""
    if arg_base:
        return arg_base
    env = os.environ.get("GATE_BASE")
    if env:
        return env
    r = subprocess.run(["git", "rev-parse", "--verify", "origin/master"],
                       cwd=ROOT, capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ""


def func_id(node_id: str) -> str:
    """切掉 parametrize 的 [..] 後綴，回傳函式層級 id。"""
    return node_id.split("[")[0]


def summary_tail(total_mismatch_msg: str | None, missing: list[str],
                 conclusion: str | None = None) -> None:
    """把結論放在最後，讓 ci-local 的 tail -20 一定看得到。

    成功路徑（rc=0）印「✅ 沒有測試消失」；錯誤路徑（rc≠0）須傳 conclusion，
    不得以「沒有測試消失」蓋掉真正的失敗原因（規格 A3）。
    """
    print("\n──── 結論 ────", file=sys.stderr)
    if total_mismatch_msg:
        print(total_mismatch_msg, file=sys.stderr)
    if missing:
        print(f"消失 {len(missing)} 條（案例層）：", file=sys.stderr)
        for m in missing[:10]:
            print(f"  - {m}", file=sys.stderr)
        if len(missing) > 10:
            print(f"  …還有 {len(missing) - 10} 條", file=sys.stderr)
    if conclusion:
        print(conclusion, file=sys.stderr)


def parse_removals(path: str) -> set[str]:
    """讀取 --accept-removals 檔案，每行一條。

    `--accept-removals <file>` 每行一條，可寫成：
        Removes-Test: tests/test_x.py::test_y
    或直接寫裸 id：
        tests/test_x.py::test_y
    兩種都接受（前綴只是為了讓這份檔案本身能直接貼進 commit 訊息）。"""

    removals = set()
    with open(path, encoding="utf-8") as f:
        for ln in f:
            ln = ln.strip()
            if not ln or ln.startswith("#"):
                continue
            if ln.startswith("Removes-Test:"):
                removals.add(ln[len("Removes-Test:"):].strip())
            else:
                removals.add(ln)
    return removals


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--update", action="store_true", help="寫入/更新 inventory")
    ap.add_argument("--init", action="store_true",
                    help="從無到有建立 inventory（僅在缺檔時使用）")
    ap.add_argument("--base", metavar="<rev>",
                    help="基線來源的 git rev（預設 GATE_BASE，再退到 origin/master）")
    ap.add_argument("--base-inventory", metavar="<path>",
                    help="基線 inventory 檔路徑（優先於 --base / GATE_BASE / origin/master，僅限檢查模式）")
    ap.add_argument("--accept-removals", metavar="<file>",
                    help="宣告移除的測試清單檔")
    ap.add_argument("--expect-total", type=int, metavar="<N>",
                    help="預期收集的測試總數，不符則 rc=1")
    args = ap.parse_args(argv[1:])

    if args.base_inventory and (args.update or args.init):
        print("🛑 --base-inventory 只用於檢查模式，不可與 --update / --init 併用。",
              file=sys.stderr)
        summary_tail(None, [], "結論：未通過（rc=2，見上方原因）")
        return 2

    ids, err = collect()
    if err.strip() and not ids:
        print("pytest 收集失敗，stderr 原文：", file=sys.stderr)
        print(err, file=sys.stderr)
        summary_tail(None, [], "結論：未通過（rc=2，見上方原因）")
        return 2

    current = set(ids)  # 全 id，含 [..]
    if not current:
        print("收集到 0 條測試 —— 這本身就是要報告的異常。", file=sys.stderr)
        print(err or "(無 stderr)", file=sys.stderr)
        summary_tail(None, [], "結論：未通過（rc=2，見上方原因）")
        return 2

    # --expect-total 閘門（A5）。
    # 不在此提早 return：收集數不符時，下面仍要跑案例層比對，
    # 否則「哪一條消失」的診斷會被「881 != 882」蓋掉（2026-12-10 實測）。
    total_mismatch = (args.expect_total is not None
                      and len(current) != args.expect_total)
    if total_mismatch:
        print(f"收集數 {len(current)}，spec 說 {args.expect_total}", file=sys.stderr)

    if args.update:
        removals = set()
        if args.accept_removals:
            try:
                removals = parse_removals(args.accept_removals)
            except OSError as e:
                print(f"🛑 無法讀取 --accept-removals 檔案：{e}", file=sys.stderr)
                summary_tail(None, [], "結論：未通過（rc=2，見上方原因）")
                sys.exit(2)

        if total_mismatch:
            print("收集數與 --expect-total 不符時不可 --update（先把總數弄清楚）。",
                  file=sys.stderr)
            summary_tail(f"收集數 {len(current)}，spec 說 {args.expect_total}", [],
                         "結論：未通過（rc=1，見上方原因）")
            return 1

        if not INVENTORY.exists():
            # 基線不存在：只有 --init 才能從無到有建立
            if not args.init:
                print("🛑 inventory 不存在（tests/inventory.txt）", file=sys.stderr)
                print("", file=sys.stderr)
                print("這不是「第一次建立」就是「被刪掉了」。兩者都不該由 --update 靜默處理：",
                      file=sys.stderr)
                print("  - 第一次建立：明確跑 --init（會寫入當前收集結果）", file=sys.stderr)
                print("  - 被刪掉了：git checkout HEAD -- tests/inventory.txt", file=sys.stderr)
                print("", file=sys.stderr)
                print("為什麼不自動建立：若 --update 能從無到有建立，", file=sys.stderr)
                print("只要 `mv` 掉 inventory 再跑 --update，任何被刪的測試都會被當成新基線。",
                      file=sys.stderr)
                summary_tail(None, [], "結論：未通過（rc=2，見上方原因）")
                return 2
            # --init：明確建立
            INVENTORY.parent.mkdir(parents=True, exist_ok=True)
            INVENTORY.write_text("\n".join(sorted(current)) + "\n", encoding="utf-8")
            print(f"inventory 已建立：{INVENTORY}（{len(current)} 條）", file=sys.stderr)
            summary_tail(None, [], "✅ 沒有測試消失")
            return 0

        baseline = set(INVENTORY.read_text(encoding="utf-8").splitlines())
        if not baseline:
            print("🛑 inventory 是空的（0 條）——這不是「所有測試都是新增」，是基線損毀。",
                  file=sys.stderr)
            print("   修法：git show HEAD:tests/inventory.txt > tests/inventory.txt", file=sys.stderr)
            print("   或（確定要重建）rm tests/inventory.txt 後跑 --update。", file=sys.stderr)
            summary_tail(None, [], "結論：未通過（rc=2，見上方原因）")
            return 2

        # A3: 兩層比對
        baseline_funcs = {func_id(i) for i in baseline}
        current_funcs = {func_id(i) for i in current}
        missing_funcs = sorted(baseline_funcs - current_funcs)

        missing_full = sorted(baseline - current)   # 案例層（全 id）
        added_full = sorted(current - baseline)

        if args.accept_removals:
            # --accept-removals 集合必須恰好等於案例層 missing
            extra = removals - set(missing_full)
            short = set(missing_full) - removals
            if extra:
                print(f"宣告了實際沒消失的 {len(extra)} 條：", file=sys.stderr)
                for e in sorted(extra):
                    print(f"  + {e}", file=sys.stderr)
                summary_tail(None, [], "結論：未通過（rc=1，見上方原因）")
                return 1
            if short:
                print(f"消失的 {len(short)} 條未在 --accept-removals 宣告：", file=sys.stderr)
                for s in sorted(short):
                    print(f"  - {s}", file=sys.stderr)
                summary_tail(None, sorted(short), "結論：未通過（rc=1，見上方原因）")
                return 1

        if missing_full and not args.accept_removals:
            print(f"🛑 消失 {len(missing_full)} 條（案例層，全 id）：", file=sys.stderr)
            for m in missing_full:
                print(f"  - {m}", file=sys.stderr)
            if missing_funcs:
                print(f"函式層消失 {len(missing_funcs)} 個：", file=sys.stderr)
                for f in missing_funcs:
                    print(f"  - {f}", file=sys.stderr)
            print("", file=sys.stderr)
            print("消失的測試必須逐條宣告：寫一份清單（每行一條 `Removes-Test: <path>::<name>`），"
                  "用 `--accept-removals <該檔>` 傳入。", file=sys.stderr)
            summary_tail(None, missing_full, "結論：未通過（rc=1，見上方原因）")
            return 1

        if added_full:
            print(f"\n新增 {len(added_full)} 條（不擋，記得 --update）：", file=sys.stderr)
            for a in added_full[:20]:
                print(f"  + {a}", file=sys.stderr)
            if len(added_full) > 20:
                print(f"  …（共 {len(added_full)} 條）", file=sys.stderr)

        if missing_full:
            print(f"\n✅ 已接受 {len(missing_full)} 條移除", file=sys.stderr)

        INVENTORY.write_text("\n".join(sorted(current)) + "\n", encoding="utf-8")
        print(f"inventory 已更新：{INVENTORY}（{len(current)} 條）", file=sys.stderr)
        summary_tail(None, [], "✅ 沒有測試消失")
        return 0

    if not INVENTORY.exists():
        if args.init:
            # --init：從無到有建立基線
            INVENTORY.parent.mkdir(parents=True, exist_ok=True)
            INVENTORY.write_text("\n".join(sorted(current)) + "\n", encoding="utf-8")
            print(f"inventory 已建立：{INVENTORY}（{len(current)} 條）", file=sys.stderr)
            summary_tail(None, [], "✅ 沒有測試消失")
            return 0
        print("🛑 inventory 不存在（tests/inventory.txt）", file=sys.stderr)
        print("", file=sys.stderr)
        print("這不是「第一次建立」就是「被刪掉了」。兩者都不該靜默處理：", file=sys.stderr)
        print("  - 第一次建立：明確跑 --init（會寫入當前收集結果）", file=sys.stderr)
        print("  - 被刪掉了：git checkout HEAD -- tests/inventory.txt", file=sys.stderr)
        print("", file=sys.stderr)
        summary_tail(None, [], "結論：未通過（rc=2，見上方原因）")
        return 2

    if args.base_inventory:
        # 規格 A1：--base-inventory 優先於 --base / GATE_BASE / origin/master，
        # 且不呼叫 resolve_base()（規格 B5：候選的 git 不參與基線解析）。
        baseline, base_err = read_inventory_file(args.base_inventory)
        if base_err:
            print(f"🛑 {base_err}", file=sys.stderr)
            summary_tail(None, [], "結論：未通過（rc=2，見上方原因）")
            return 2
    else:
        base_rev = resolve_base(args.base)
        if not base_rev:
            print("🛑 找不到基線來源：沒有 --base、沒有 GATE_BASE、也沒有 origin/master。",
                  file=sys.stderr)
            print("   修法：設 --base <rev> 或 GATE_BASE=<rev>，或 git fetch origin",
                  file=sys.stderr)
            summary_tail(None, [], "結論：未通過（rc=2，見上方原因）")
            return 2

        baseline, base_err = read_baseline(base_rev)
        if base_err:
            print(f"🛑 {base_err}", file=sys.stderr)
            summary_tail(None, [], "結論：未通過（rc=2，見上方原因）")
            return 2

        if not baseline:
            print("🛑 inventory 是空的（0 條）——這不是「所有測試都是新增」，是基線損毀。",
                  file=sys.stderr)
            print("   修法：git show HEAD:tests/inventory.txt > tests/inventory.txt", file=sys.stderr)
            print("   或（確定要重建）rm tests/inventory.txt 後跑 --update。", file=sys.stderr)
            summary_tail(None, [], "結論：未通過（rc=2，見上方原因）")
            return 2

    # A3: 兩層比對
    baseline_funcs = {func_id(i) for i in baseline}
    current_funcs = {func_id(i) for i in current}
    missing_funcs = sorted(baseline_funcs - current_funcs)

    missing_full = sorted(baseline - current)
    added_full = sorted(current - baseline)

    print(f"inventory {len(baseline)} 條 / 現在收集 {len(current)} 條", file=sys.stderr)

    declared: set[str] = set()
    if args.accept_removals:
        try:
            declared = parse_removals(args.accept_removals)
        except OSError as e:
            print(f"🛑 無法讀取 --accept-removals 檔案：{e}", file=sys.stderr)
            summary_tail(None, [], "結論：未通過（rc=2，見上方原因）")
            return 2

    if added_full:
        print(f"\n🛑 新增 {len(added_full)} 條（inventory 未同步）：", file=sys.stderr)
        for a in added_full[:20]:
            print(f"  + {a}", file=sys.stderr)
        if len(added_full) > 20:
            print(f"  …（共 {len(added_full)} 條）", file=sys.stderr)
        print("", file=sys.stderr)
        print("跑 --update 把新增登記進 inventory（新增不會被拒絕，但必須登記）。",
              file=sys.stderr)

    if missing_full:
        print(f"\n🛑 案例層消失 {len(missing_full)} 條：", file=sys.stderr)
        for m in missing_full:
            print(f"  - {m}", file=sys.stderr)

        undescribed = [m for m in missing_full if m not in declared]
        stale = sorted(declared - set(missing_full))

        if stale:
            print(f"\n🛑 宣告了實際沒消失的 {len(stale)} 條：", file=sys.stderr)
            for s in stale:
                print(f"  + {s}", file=sys.stderr)
            summary_tail(None, missing_full, "結論：未通過（rc=1，見上方原因）")
            return 1

        if undescribed:
            print(f"\n🛑 案例層消失 {len(undescribed)} 條（未宣告）：", file=sys.stderr)
            for m in undescribed:
                print(f"  - {m}", file=sys.stderr)
            print("", file=sys.stderr)
            print("這是「def 行被吃掉」或「整條測試被刪」的信號。", file=sys.stderr)
            print("若是刻意刪除，寫一份 --accept-removals 清單逐條宣告。", file=sys.stderr)
            summary_tail(None, undescribed, "結論：未通過（rc=1，見上方原因）")
            return 1

        print(f"\n✅ 已接受 {len(missing_full)} 條移除（全部已宣告）", file=sys.stderr)

    if added_full:
        print(f"\nℹ 新增 {len(added_full)} 條（base 沒有，屬正常）：", file=sys.stderr)
        for a in added_full[:10]:
            print(f"  + {a}", file=sys.stderr)
        if len(added_full) > 10:
            print(f"  …（共 {len(added_full)} 條）", file=sys.stderr)

    # 工作區 inventory 必須與現在收集完全一致（新增與移除都算）。
    # 這是「新增也要登記」的防線：base 比對看不到新增，這裡看得到。
    if not INVENTORY.exists():
        print(f"🛑 找不到工作區 inventory：{INVENTORY}", file=sys.stderr)
        summary_tail(None, [], "結論：未通過（rc=2，見上方原因）")
        return 2
    # 工作區 inventory 必須與現在收集一致，但「已宣告的移除」不算不一致。
    # （宣告後還沒跑 --update 是合法過渡狀態）
    ws_inv = set(INVENTORY.read_text(encoding="utf-8").splitlines())
    ws_missing = sorted((ws_inv - current) - declared)
    ws_extra = sorted(current - ws_inv)
    if ws_missing or ws_extra:
        if ws_missing:
            print(f"\n🛑 工作區 inventory 有 {len(ws_missing)} 條，現在收集沒有：", file=sys.stderr)
            for m in ws_missing[:10]:
                print(f"  - {m}", file=sys.stderr)
        if ws_extra:
            print(f"\n🛑 現在收集有 {len(ws_extra)} 條，工作區 inventory 沒有（跑 --update）：", file=sys.stderr)
            for e in ws_extra[:10]:
                print(f"  + {e}", file=sys.stderr)
        summary_tail(None, [], "結論：未通過（rc=1，見上方原因）")
        return 1

    if total_mismatch:
        summary_tail(f"收集數 {len(current)}，spec 說 {args.expect_total}", missing_full,
                     "結論：未通過（rc=1，見上方原因）")
        return 1

    # 成功路徑：只用 summary_tail 印一次 "✅ 沒有測試消失"
    summary_tail(None, [], "✅ 沒有測試消失")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
