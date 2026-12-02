"""Seam 3 的失敗測試：抽幀要跟著摘要標出的時間，不是均勻分布。

守的突變：
  - 仍用 allocate_frames 均勻取點 → test_uses_summary_timestamps 紅
  - 沒有視覺重點的章節仍抽幀 → test_empty_points_yield_no_frames 紅
  - 總量上限失效 → test_caps_total_at_budget 紅
"""

import youtube_summary.frames as fr


def _chapter(i, start, end, points):
    return {
        "index": i,
        "title": f"ch{i}",
        "start": start,
        "end": end,
        "text": "x",
        "text_timed": f"[00:00:{int(start):02d}] x",
        "zh": "摘要",
        "visual_points": points,
    }


def test_uses_summary_timestamps():
    """抽幀時間點必須等於 visual_points 給的秒數。"""
    chapters = [
        _chapter(0, 10.0, 60.0, [(12.0, "圖一"), (35.0, "圖二")]),
        _chapter(1, 60.0, 120.0, [(75.0, "圖三")]),
    ]
    plan = fr.plan_frames_from_points(chapters)
    assert [p for p, _ in plan[0]] == [12.0, 35.0], f"實際 {plan[0]}"
    assert [p for p, _ in plan[1]] == [75.0]


def test_empty_points_yield_no_frames():
    """沒有視覺重點的章節不抽幀 —— 純口述截圖只是干擾。"""
    chapters = [
        _chapter(0, 0.0, 30.0, []),
        _chapter(1, 30.0, 60.0, [(45.0, "有畫面")]),
    ]
    plan = fr.plan_frames_from_points(chapters)
    assert plan[0] == [], f"空章節卻有幀：{plan[0]}"
    assert [p for p, _ in plan[1]] == [45.0]


def test_preserves_notes_in_order():
    """說明要跟著時間點一起回傳，且保持 LLM 給的順序。"""
    chapters = [_chapter(0, 0.0, 60.0, [(40.0, "第三"), (10.0, "第一"), (25.0, "第二")])]
    plan = fr.plan_frames_from_points(chapters)
    assert plan[0] == [(40.0, "第三"), (10.0, "第一"), (25.0, "第二")]


def test_caps_total_at_budget():
    """總張數超過預算時要縮減，不是照單全收。"""
    chapters = [_chapter(i, i * 10.0, (i + 1) * 10.0,
                         [(i * 10.0 + 1.0, f"p{i}-{j}") for j in range(8)])
                for i in range(20)]
    plan = fr.plan_frames_from_points(chapters, max_total=50)
    total = sum(len(p) for p in plan)
    assert total <= 50, f"總張數 {total} 超過上限 50"
    assert total > 0, "縮減後不該全部歸零"


def test_no_points_at_all():
    """全部章節都沒有視覺重點 → 回空清單（呼叫端據此跳過抽幀）。"""
    chapters = [_chapter(i, i * 10.0, (i + 1) * 10.0, []) for i in range(3)]
    plan = fr.plan_frames_from_points(chapters)
    assert plan == [[], [], []]
