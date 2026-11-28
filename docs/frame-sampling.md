# Frame sampling — interval definition and budget trade-offs

## Interval definition (commit `34c8752` message corrected)

The commit message of `34c8752` states the minimum-gap guarantee as
`duration / budget >= MIN_FRAME_GAP`. That is wrong.

N frames placed across `[0, duration]` create **N-1 intervals**, so the real
distance between two adjacent frames is:

```
real_gap = duration / (budget - 1)
```

not `duration / budget`. The old sampling formula
`int(duration // MIN_FRAME_GAP) + 1` added one extra frame on every divisible
duration (e.g. 100 s → 21 frames, 4.76 s apart although MIN_FRAME_GAP is 5.0).
`ceil(duration / MIN_FRAME_GAP)` is the honest count: 100 s → exactly 20 frames
5.0 s apart.

## Chapter-count floor takes priority over the gap

When chapter count pushes the budget above `duration / MIN_FRAME_GAP`, the
resulting gap falls below 5 s. This is an explicit, user-sanctioned trade-off
(2026-11-28): **keep every chapter illustrated, even if frames are closer than
5 s**, rather than leave chapters without any image.

## Zero-length chapters and over-budget chapters

- A zero-length chapter (`start == end`) gets no frame: there is no span to
  sample from, and the one-per-chapter floor would steal frames from real
  chapters.
- When chapter count exceeds the budget, only the longest chapters receive a
  frame; the rest get zero. Overrunning `max_frames` is worse than an
  unillustrated short chapter.
