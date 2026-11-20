"""攻擊性邊界測試：故意餵異常輸入"""
import sys, os
D = "/Volumes/Mini_4TB/ai_dev/repos/youtube-summary"
sys.path.insert(0, os.path.join(D, "src"))
from youtube_summary.vtt import parse_vtt, pick_source, to_taiwan, _merge_duplicate_rows

ok = 0; bad = []
def t(name, fn):
    global ok
    try:
        fn(); ok += 1
    except Exception as e:
        bad.append(f"{name}: {type(e).__name__}: {e}")

# 1. 3+ 連續 cue 不崩
def many():
    vtt = "WEBVTT\n\n" + "\n\n".join(
        f"00:00:0{i}.000 --> 00:00:0{i+1}.000\nline {i}" for i in range(1, 6))
    assert len(parse_vtt(vtt)) == 5
t("5 個連續 cue 不崩", many)

# 2. 時間相接但內容不同不合併
def no_merge():
    vtt = ("WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n第一句\n\n"
           "00:00:02.000 --> 00:00:03.000\n第二句\n\n"
           "00:00:03.000 --> 00:00:04.000\n第三句\n")
    r = parse_vtt(vtt)
    assert len(r) == 3, f"合併了不該合的: {[c['text'] for c in r]}"
t("時間相接不自動合併", no_merge)

# 3. 數學式保留
def math_ok():
    for src in ["if a < b > c then", "let x<5 and y>3"]:
        r = parse_vtt(f"WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n{src}")
        assert r[0]["text"] == src, f"{r[0]['text']!r} != {src!r}"
t("數學式不被誤刪", math_ok)

# 4. 越界/負數時間要 raise
def bad_time():
    for bad in ["00:99:99.000 --> 00:99:99.500", "-00:00:01.000 --> 00:00:02.000"]:
        try:
            parse_vtt(f"WEBVTT\n\n{bad}\nx")
        except ValueError:
            continue
        raise AssertionError(f"{bad} 應 raise ValueError")
t("越界/負數時間 raise", bad_time)

# 5. zh-Hans 人工字幕
def zh_hans():
    r = pick_source({"subtitles": {"zh-Hans": [{"ext": "vtt"}]}})
    assert r["kind"] == "manual", f"zh-Hans 應為 manual，得到 {r['kind']}"
t("zh-Hans → manual", zh_hans)

# 6. subtitles 是 list 形狀
def list_shape():
    r = pick_source({"subtitles": [{"ext": "vtt", "name": "zh-TW"}]})
    assert r["kind"] != "whisper", f"list 形狀應可辨識，得到 {r['kind']}"
t("subtitles list 形狀", list_shape)

# 7. 缺 end 時間不該靜默丟
def no_end():
    try:
        r = parse_vtt("WEBVTT\n\n00:00:01.000 -->\nx")
        raise AssertionError(f"缺 end 應報錯，卻回 {r}")
    except (ValueError, IndexError):
        pass
t("缺 end 時間要報錯", no_end)

print(f"PASS {ok}/{ok+len(bad)}")
for b in bad: print(f"FAIL: {b}")
sys.exit(1 if bad else 0)
