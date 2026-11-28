"""frame_budget 與 allocate_frames：預算不超限，每章至少一張。"""

import pytest


@pytest.mark.parametrize("duration,chapters,expected", [
    (19, 3, 4),
    (30, 3, 6),
    (60, 5, 12),
    (300, 10, 60),
    (600, 8, 100),
])
def test_budget_matches_the_density_rule(duration, chapters, expected):
    from youtube_summary.frames import frame_budget

    assert frame_budget(duration, chapters) == expected


def test_budget_is_monotonic_in_duration():
    """長度遞增，預算不得下降——舊版在 600→601 從 80 跳到 100。"""
    from youtube_summary.frames import frame_budget

    values = [frame_budget(d, 5) for d in range(0, 1200, 7)]
    assert values == sorted(values), "預算隨時長下降"


def test_budget_never_exceeds_the_cap():
    from youtube_summary.frames import MAX_FRAMES, frame_budget

    assert frame_budget(100000, 5) == MAX_FRAMES
    assert frame_budget(100000, 500) == MAX_FRAMES


def test_allocation_never_exceeds_the_budget():
    from youtube_summary.frames import allocate_frames, frame_budget

    lengths = [100, 60, 40, 30, 20, 20, 10, 10, 5, 5]
    chapters = [{"start": sum(lengths[:i]), "end": sum(lengths[:i + 1])} for i in range(len(lengths))]
    counts = allocate_frames(chapters, sum(lengths))
    assert sum(counts) <= frame_budget(sum(lengths), len(lengths))


def test_every_chapter_gets_at_least_one():
    from youtube_summary.frames import allocate_frames

    lengths = [6.3, 6.3, 6.3]
    chapters = [{"start": sum(lengths[:i]), "end": sum(lengths[:i + 1])} for i in range(3)]
    assert allocate_frames(chapters, 19) == [2, 1, 1]
    assert all(c >= 1 for c in allocate_frames(chapters, 19))


def test_longer_chapters_get_more_frames():
    from youtube_summary.frames import allocate_frames

    chapters = [
        {"start": 0, "end": 600},
        {"start": 600, "end": 800},
        {"start": 800, "end": 900},
    ]
    counts = allocate_frames(chapters, 900)
    assert counts[0] > counts[1] > counts[2], counts


def test_more_chapters_than_budget_keeps_the_cap():
    """200 章但上限 100：寧可有些章節沒圖，也不能超上限。"""
    from youtube_summary.frames import allocate_frames

    chapters = [{"start": i * 18, "end": (i + 1) * 18} for i in range(200)]
    counts = allocate_frames(chapters, 3600)
    assert sum(counts) <= 100
    assert all(c in (0, 1) for c in counts)


def test_budget_respects_chapter_count():
    from youtube_summary.frames import frame_budget

    # 多章節時，預算至少要夠每章一張（不受密度上限壓過）
    assert frame_budget(30, 10) == 10


def test_no_chapters_yields_no_allocation():
    from youtube_summary.frames import allocate_frames

    assert allocate_frames([], 100) == []


def test_pick_timestamps_honours_count():
    from youtube_summary.frames import pick_timestamps

    chapter = {"start": 10.0, "end": 40.0}
    for n in (1, 2, 3, 5):
        ts = pick_timestamps(chapter, "x" * 100, count=n)
        assert len(ts) == n, (n, ts)
        assert all(10.0 < t < 40.0 for t in ts), ts
        assert ts == sorted(ts), ts


def test_pick_timestamps_spreads_them_evenly():
    from youtube_summary.frames import pick_timestamps

    ts = pick_timestamps({"start": 0.0, "end": 30.0}, "x" * 100, count=2)
    assert ts == [10.0, 20.0], ts


def test_zero_span_chapter_returns_nothing():
    from youtube_summary.frames import pick_timestamps

    assert pick_timestamps({"start": 5.0, "end": 5.0}, "x" * 100, count=3) == []


@pytest.mark.parametrize("duration", [5, 10, 45, 50, 60, 99, 100, 101, 250, 499, 500, 1000])
def test_budget_keeps_the_minimum_gap(duration):
    """相鄰兩張的間隔不得小於 MIN_FRAME_GAP。

    預算 N 張把全片分成 N-1 個區間，所以間隔是 duration / (N - 1)，
    不是 duration / N。舊公式 int(d // gap) + 1 在整除時多給一幀：
    100 秒給 21 張，19 個區間各 5.26 秒，但平均每張只 4.76 秒。
    """
    from youtube_summary.frames import MIN_FRAME_GAP, frame_budget

    budget = frame_budget(duration, 1)
    if budget == 1:
        return
    gap = duration / (budget - 1)
    assert gap >= MIN_FRAME_GAP, (duration, budget, gap)
