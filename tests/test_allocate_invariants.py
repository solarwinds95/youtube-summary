"""allocate_frames 的不變式：不超預算、真章節有圖、空章節不喫格。"""

import random

import pytest


def _mk(spans):
    return [{"start": s, "end": e} for s, e in spans]


def test_flat_lift_overshoot_is_corrected():
    """兩個極短章把總和抬到超過預算，while 迴圈要收回來。"""
    from youtube_summary.frames import allocate_frames, frame_budget

    chapters = _mk([(0, 0.5), (0.5, 1.0), (1.0, 45.0)])
    budget = frame_budget(45, 3)
    assert budget == 9
    counts = allocate_frames(chapters, 45)
    assert sum(counts) == budget, counts
    assert all(c >= 1 for c in counts), counts


def test_zero_length_chapter_gets_nothing():
    from youtube_summary.frames import allocate_frames

    assert allocate_frames(_mk([(0, 22.5), (22.5, 22.5), (22.5, 45)]), 45)[1] == 0
    assert allocate_frames(_mk([(0, 0), (0, 10)]), 10)[0] == 0


def test_empty_chapters_do_not_starve_the_real_one():
    from youtube_summary.frames import allocate_frames, frame_budget

    chapters = _mk([(0, 0)] * 5 + [(0, 45)])
    budget = frame_budget(45, 6)
    counts = allocate_frames(chapters, 45)
    assert counts[:5] == [0, 0, 0, 0, 0], counts
    assert counts[5] == budget, (counts, budget)


def test_largest_remainder_goes_to_the_real_fraction():
    from youtube_summary.frames import allocate_frames

    counts = allocate_frames(_mk([(0, 3.6), (3.6, 13.6), (13.6, 20)]), 20)
    assert counts == [1, 2, 1], counts


@pytest.mark.parametrize("seed", [1, 7, 42, 99, 2026])
@pytest.mark.parametrize("run", range(4))
def test_invariants_hold_on_random_shapes(seed, run):
    from youtube_summary.frames import allocate_frames, frame_budget

    rng = random.Random(seed * 1000 + run)
    for _ in range(500):
        n = rng.randint(2, 8)
        lengths = []
        for _ in range(n):
            r = rng.random()
            if r < 0.20:
                lengths.append(0.0)
            elif r < 0.50:
                lengths.append(rng.uniform(0.1, 5.0))
            else:
                lengths.append(rng.uniform(5.0, 300.0))
        spans, acc = [], 0.0
        for L in lengths:
            spans.append((acc, acc + L))
            acc += L
        chapters = _mk(spans)
        cue = [rng.random() < 0.3 for _ in range(n)]
        total_len = sum(lengths)
        budget = frame_budget(total_len, n)
        counts = allocate_frames(chapters, total_len, cue_flags=cue)

        assert sum(counts) <= budget, (lengths, counts, budget)
        for i, L in enumerate(lengths):
            if L > 0:
                assert counts[i] >= 1, (lengths, counts, i)
            else:
                assert counts[i] == 0, (lengths, counts, i)


def test_cue_chapter_still_wins_under_b_plus():
    from youtube_summary.frames import allocate_frames

    lengths = [100, 60, 40, 30, 20, 20, 10, 10, 5, 5]
    chapters = _mk([(sum(lengths[:i]), sum(lengths[:i + 1])) for i in range(10)])
    plain = allocate_frames(chapters, 300)
    cued = allocate_frames(chapters, 300, cue_flags=[False, True] + [False] * 8)
    assert cued[1] > plain[1], (cued[1], plain[1])
    assert sum(cued) == sum(plain)


def test_zero_count_does_not_reach_the_legacy_sampler():
    from youtube_summary.frames import allocate_frames, frame_budget, pick_timestamps

    n = 200
    chapters = _mk([(i * 18, (i + 1) * 18) for i in range(n)])
    for c in chapters:
        c["text"] = "x" * 100
    counts = allocate_frames(chapters, 3600)
    budget = frame_budget(3600, n)
    assert sum(counts) == budget, (sum(counts), budget)

    guarded = sum(
        len(pick_timestamps(c, c["text"], count=k)) for c, k in zip(chapters, counts) if k > 0
    )
    unguarded = sum(len(pick_timestamps(c, c["text"], count=k)) for c, k in zip(chapters, counts))

    assert guarded == budget, guarded
    assert unguarded > budget, f"測試前提失效：count=0 沒有多產幀（{unguarded}）"

def test_cue_flags_length_must_match_chapters():
    """cue_flags 與 chapters 必須等長，否則就是呼叫端 bug。"""
    import pytest as _pytest

    from youtube_summary.frames import allocate_frames

    chapters = [{"start": 0, "end": 50}, {"start": 50, "end": 100}]
    with _pytest.raises(ValueError, match="cue_flags"):
        allocate_frames(chapters, 100, cue_flags=[True])
    with _pytest.raises(ValueError, match="cue_flags"):
        allocate_frames(chapters, 100, cue_flags=[True, False, True])
    # 超預算分支也要擋（200 章但只給 1 個 flag）
    many = [{"start": i * 10, "end": (i + 1) * 10} for i in range(200)]
    with _pytest.raises(ValueError, match="cue_flags"):
        allocate_frames(many, 2000, cue_flags=[True])


def test_dead_chapters_do_not_inflate_the_budget():
    """空的章節不算進 frame_budget 的章節數。

    49 個零長度章旁邊一個 100 秒真章：舊寫法 frame_budget(100,50)=50，
    真章被灌到 50 張（每 2 秒一張，違反 MIN_FRAME_GAP）。
    用 live 章數後 frame_budget(100,1)=21。
    """
    from youtube_summary.frames import allocate_frames, frame_budget

    chapters = _mk([(0, 0)] * 49 + [(0, 100)])
    counts = allocate_frames(chapters, 100)
    assert counts[:49] == [0] * 49, counts[:49]
    assert counts[49] == frame_budget(100, 1), (counts[49], frame_budget(100, 1))
    assert counts[49] == 20, counts[49]

