r"""F1 靜態守護：$VAR 不得緊接非 ASCII 字元。

偵測器正則：\$[A-Za-z_][A-Za-z0-9_]*[^\x00-\x7f]
掃描範圍：scripts/hooks/* 與 scripts/*.sh（可執行行，整行註解不掃）。
"""
from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
UNSAFE = re.compile(r"\$[A-Za-z_][A-Za-z0-9_]*[^\x00-\x7f]")


def _scan_text(text: str) -> list[tuple[int, str]]:
    """回傳 (行號, 原始行) 的命中清單；整行註解不掃。"""
    hits: list[tuple[int, str]] = []
    for i, line in enumerate(text.split("\n"), 1):
        if line.lstrip().startswith("#"):
            continue
        for m in UNSAFE.finditer(line):
            hits.append((i, line))
    return hits


def _scan_files() -> list[Path]:
    """回傳要掃描的檔案清單：scripts/hooks/* 與 scripts/*.sh。"""
    files: list[Path] = []
    files += sorted((REPO / "scripts" / "hooks").glob("*"))
    files += sorted((REPO / "scripts").glob("*.sh"))
    return files


def _repo_hits() -> list[tuple[str, int, str]]:
    """掃描 scripts/hooks/* 與 scripts/*.sh，回傳 (檔, 行號, 原始行)。"""
    hits: list[tuple[str, int, str]] = []
    for f in _scan_files():
        text = f.read_text(encoding="utf-8")
        for lineno, line in _scan_text(text):
            hits.append((str(f), lineno, line))
    return list(hits)


def test_no_unbraced_var_before_non_ascii() -> None:
    """可執行行上，$VAR 緊接非 ASCII 的命中數必須為 0。"""
    assert _repo_hits() == [], f"殘餘命中：{_repo_hits()}"


def test_detector_flags_unbraced_and_not_braced() -> None:
    """偵測器自測：能抓 $VAR 接非 ASCII，不誤報 ${VAR}、$VAR+ASCII、$1(…)、註解。"""
    samples = [
        ("deny \"不可刪除 $ref（快照\"", True),   # 兩處命中：$ref（ 與 $new（
        ("echo \"amend（${ref}）\"", False),      # 已加花括號
        ("echo \"$LOGDIR（fail-closed）\"", True),  # $LOGDIR 接全形
        ("[ -n \"$1\" ] && echo ok", False),       # $1 不是 [A-Za-z_]
        ("# 注解行：$ref（不掃\"", False),          # 整行註解
    ]
    for line, expect_hit in samples:
        got = bool(_scan_text(line))
        assert got == expect_hit, f"{line!r}: 期望命中={expect_hit}, 實際={got}"


def test_scan_scope_covers_hooks_and_sh_scripts() -> None:
    """掃描範圍必須含 reference-transaction、pre-commit、commit-msg、ci-local.sh。"""
    scanned_names = {p.name for p in _scan_files()}
    assert {"reference-transaction", "pre-commit", "commit-msg"} <= scanned_names
    assert {"ci-local.sh"} <= scanned_names
