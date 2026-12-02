#!/usr/bin/env python3
"""驗證摘要是否真的涵蓋逐字稿的重點。

兩個分開的量測，因為它們回答不同的問題：

  召回率（recall）  逐字稿裡的實體，摘要有沒有提到？
                    答「漏了什麼」。低分代表重點被省略。

  精確率（precision）摘要裡的數字，逐字稿有沒有來源？
                     答「有沒有編造或記錯」。這比漏掉更嚴重 —— 讀者
                     無法從摘要本身察覺數字是錯的。

Haiku 審查時指出：單用召回率驗不到「逐字稿 17% → 摘要 7%」這種錯，
因為 7% 只會被記成「漏掉 17%」，錯值本身不被檢查。所以精確率是必須的。

精確率用語意對齊：摘要的每個數字，用 bge-m3 找出逐字稿裡最相近的句子，
只查那句有沒有同一個數字。沒有語意對齊時，「7%」在逐字稿別處出現過
就會靜默通過。

用法：
    python3 scripts/verify_entity_coverage.py <transcript.txt> <summary.md>
    python3 scripts/verify_entity_coverage.py --no-embed ...   # 跳過精確率

離開碼：
    0  全部通過
    1  有召回或精確率不合格
    2  用法或環境錯誤（讀不到檔、embedding 服務不在）
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

# ── 門檻 ────────────────────────────────────────────────────
# 數字與金額這類硬事實漏掉或寫錯，讀者無法察覺，所以要求高覆蓋。
# 專有名詞（次要人名、產品線）省略是合理的摘要行為，門檻較低。
# 樣本太小時百分比沒有意義（6 項漏 1 項就是 83%），所以設下限。
RECALL_MIN_HARD = 0.80
RECALL_MIN_NAME = 0.60
MIN_ENTITY_SAMPLE = 5

# 語意對齊的窗口：最相近那句話，前後各取幾句。
# 逐字稿一句常常只有片段（「Google第3技的搜尋與其他廣告銀收」），
# 數字往往落在相鄰那句。窗口太窄會把正確摘要誤判成「找不到來源」。
WINDOW = 2

# 對齊信心門檻。低於這個分數時，「最相近的句子」其實跟摘要句沒什麼關係，
# 拿來比數字只會產生噪音。這種情況標成「對齊不足」交人看，不假裝通過。
MIN_ALIGN_SCORE = 0.60

# ── 實體抽取 ────────────────────────────────────────────────

NUM_UNIT = re.compile(
    r"\d+(?:\.\d+)?\s*(?:%|％|億|萬|千|美元|美金|元|倍|個百分點|兆)"
)
# 「百分之十二」與「百分之12」都要抓 —— _cn_to_arabic 會先把十二轉成 12，
# 所以這裡的捕獲群要同時接受中文與阿拉伯數字。
CN_PCT = re.compile(r"(?:百分之)\s*([零一二三四五六七八九十百點]+|\d+(?:\.\d+)?)")
CN_NUM = {
    "零": 0, "一": 1, "二": 2, "三": 3, "四": 4, "五": 5,
    "六": 6, "七": 7, "八": 8, "九": 9, "十": 10,
}

# 只抓已知的機構與產品名。早期版本用「...公司 / ...模型」後綴，把
# 「不僅殺迴文字模型」「付回銀行」這種一般語句也抓進來，45 項裡有 15 項
# 是噪音，覆蓋率因此被低估。中文沒有可靠的詞邊界，寧可少抓（偏保守）
# 也不要亂抓（分數失真）。
KNOWN_ORGS = re.compile(
    r"(?:Google|Gemini|OpenAI|Anthropic|Microsoft|Apple|Meta|Nvidia|"
    r"Tesla|SpaceX|Amazon|DeepMind|YouTube|TikTok|"
    r"谷歌|輝達|微軟|蘋果|特斯拉|亞馬遜|馬斯克|布林)"
)


def _cn_to_int(text: str) -> int | None:
    """「十七」→ 17、「二十」→ 20、已轉過的「12」→ 12。"""
    if not text:
        return None
    try:
        return int(text)
    except ValueError:
        pass
    current = 0
    for ch in text:
        if ch in CN_NUM:
            n = CN_NUM[ch]
            if n == 10:
                current = max(current, 1) * 10
            else:
                current += n
        elif ch == "百":
            current = max(current, 1) * 100
    return current or None


# 中文數字：一二三四五六七八九十百千萬億。逐字稿常見「十七美元」「兩成」，
# 摘要會寫「17 美元」。不做這層轉換，「十七」與「17」永遠對不上，
# 精確率會誤報成「摘要沒有來源的數字」。
_CN_DIGITS = "零一二三四五六七八九十百千萬億"
_CN_ARABIC_MAP = {
    "零": "0", "一": "1", "二": "2", "三": "3", "四": "4",
    "五": "5", "六": "6", "七": "7", "八": "8", "九": "9",
    "十": "10", "百": "100", "千": "1000", "萬": "10000", "億": "100000000",
}
# 「九點二億」這種小數：點（或点）當小數點，兩邊都是中文數字。
# 先處理小數，再處理整數序列 —— 反過來「九點二億」會被切成「九」+「二億」。
_CN_DECIMAL = re.compile(
    r"([零一二三四五六七八九])\s*[點点]\s*([零一二三四五六七八九]+)"
)
_CN_NUM_SEQ = re.compile(f"[{_CN_DIGITS}]{{2,}}")


def _cn_to_arabic(text: str) -> str:
    """把連續的中文數字片段轉成阿拉伯數字。

    「十七」→「17」、「二十四」→「24」、「兩成」不動（成不是數字）。

    只處理獨立的數字片段，不跨字轉換 —— 「一把」不會變「1把」，
    因為單一中文字不構成數字序列（需要至少兩個字）。
    """
    def decimal_repl(m: re.Match) -> str:
        whole = {"零": 0, "一": 1, "二": 2, "三": 3, "四": 4,
                 "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}[m.group(1)]
        frac = "".join(str({"零": 0, "一": 1, "二": 2, "三": 3, "四": 4,
                            "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}[c])
                       for c in m.group(2))
        return f"{whole}.{frac}"
    text = _CN_DECIMAL.sub(decimal_repl, text)

    def repl(m: re.Match) -> str:
        seq = m.group(0)
        n = _cn_to_int_seq(seq)
        return str(n) if n is not None else seq
    return _CN_NUM_SEQ.sub(repl, text)


def _cn_to_int_seq(seq: str) -> int | None:
    """把「十七」「一百二十三」「五千六百」解析成整數。

    中文數字是「位數累加」：十七 = 10 + 7，一百二十三 = 100 + 20 + 3。
    逐字賦值會把「十」的 10 覆蓋掉（十七 → 7），這是第一版的錯誤。
    """
    if not seq:
        return None

    digits = {"零": 0, "一": 1, "二": 2, "三": 3, "四": 4,
              "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
    units = {"十": 10, "百": 100, "千": 1000}
    big_units = {"萬": 10000, "億": 100000000}

    total = 0       # 已完成的「萬/億」段
    section = 0     # 當前段內的累積值
    pending = 0     # 剛讀到、還沒乘上位數的數字

    for ch in seq:
        if ch in digits:
            pending = digits[ch]
        elif ch in units:
            section += max(pending, 1) * units[ch]
            pending = 0
        elif ch in big_units:
            section += pending
            total += max(section, 1) * big_units[ch]
            section = 0
            pending = 0
        else:
            return None

    result = total + section + pending
    return result if result else None


def extract_entities(text: str) -> dict[str, list[str]]:
    """回 {"hard": [數字], "name": [專有名詞]}，已去重。

    先把中文數字轉成阿拉伯數字（十七→17），再抽實體。不做這層，
    「十七美元」與「17美元」會被當成不同的東西。
    """
    text = _cn_to_arabic(text)
    hard: list[str] = []
    for m in NUM_UNIT.finditer(text):
        hard.append(re.sub(r"\s+", "", m.group(0)))
    for m in CN_PCT.finditer(text):
        n = _cn_to_int(m.group(1))
        if n is not None:
            hard.append(f"{n}%")

    names: list[str] = []
    for m in KNOWN_ORGS.finditer(text):
        names.append(m.group(0))

    return {
        "hard": sorted(set(hard), key=lambda s: (len(s), s)),
        "name": sorted(set(names)),
    }


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", s).replace("％", "%")


# ── 召回率 ─────────────────────────────────────────────────

def recall(entities: list[str], summary_norm: str) -> tuple[list[str], list[str]]:
    """回 (命中, 漏掉)。"""
    hit = [e for e in entities if _norm(e) in summary_norm]
    missing = [e for e in entities if _norm(e) not in summary_norm]
    return hit, missing


# ── 精確率（語意對齊）──────────────────────────────────────

class EmbeddingUnavailable(RuntimeError):
    pass


def _embed(texts: list[str]) -> list[list[float]]:
    host = os.environ.get("YT_EMBED_HOST", "192.168.88.3")
    port = os.environ.get("YT_EMBED_PORT", "8090")
    url = f"http://{host}:{port}/v1/embeddings"
    req = urllib.request.Request(
        url,
        data=json.dumps({"model": "bge-m3", "input": texts}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            data = json.load(r)
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise EmbeddingUnavailable(f"{url}：{e}") from e
    return [d["embedding"] for d in data["data"]]


def _cos(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = sum(x * x for x in a) ** 0.5
    nb = sum(x * x for x in b) ** 0.5
    return dot / (na * nb) if na and nb else 0.0


def split_sentences(text: str) -> list[str]:
    """粗分句：中文句號、問號、驚嘆號、換行。逐字稿沒有標點時整段一句。"""
    parts = re.split(r"[。！？\n]+", text)
    return [p.strip() for p in parts if p.strip()]


def _split_by_numbers(sentence: str) -> list[tuple[str, list[str]]]:
    """把一句話按數字切成 (片段, [該片段的數字])。

    「Google 股價單日大漲超過 7%，優於達克約 1.45% 的表現，股價一度
    拉回接近 300 美元」→
      ("Google 股價單日大漲超過 7%", ["7%"])
      ("優於達克約 1.45% 的表現", ["1.45%"])
      ("股價一度拉回接近 300 美元", ["300美元"])

    中文沒有空格，所以用逗號、頓號、分號當次要邊界，把每個數字併到
    它所在的那一小段，上下文才夠窄、足夠精確。
    """
    # 先按逗號類斷開
    chunks = re.split(r"[，,、；;]", sentence)
    out: list[tuple[str, list[str]]] = []
    for chunk in chunks:
        if not chunk.strip():
            continue
        chunk = _cn_to_arabic(chunk)
        nums = [re.sub(r"\s+", "", m.group(0))
                for m in NUM_UNIT.finditer(chunk)]
        nums += [f"{n}%" for m in CN_PCT.finditer(chunk)
                 if (n := _cn_to_int(m.group(1))) is not None]
        if nums:
            out.append((chunk.strip(), nums))
    return out


def precision_conflicts(summary: str, transcript: str
                        ) -> tuple[list[dict], list[dict], list[dict]]:
    """回 (確認有來源, 找不到來源, 對齊信心不足)。

    只檢查 hard 實體（數字、金額、百分比）。專有名詞的對齊誤差太大，
    容易產生假警報，人工複核成本反而更高。

    第三類是誠實條款：對齊分數太低時，我們其實不知道該比哪一句。
    那種情況既不該判通過（沒驗到）也不該判失敗（可能是誤判），
    只能列出來請人看。
    """
    sents = split_sentences(summary)
    # 逐字稿端也要轉：摘要寫「17美元」、逐字稿寫「十七美元」時，只轉一邊
    # 等於永遠比對失敗。實測 9 個「不一致」裡有 7 個是這個原因。
    tr_sents = split_sentences(_cn_to_arabic(transcript))
    if not sents or not tr_sents:
        return [], [], []

    # 把含數字的句子按數字切段，每段各自帶一個數字。
    # 整句對齊的問題：一句話裡有 3 個數字時，embedding 只能落在其中一段
    # 附近（實測「7%…1.45%…300美元」整句對到「拉回接近300美元」，
    # 7% 與 1.45% 都被判定無來源）。切段後每個數字都有自己的上下文。
    fragments: list[tuple[str, list[str]]] = []
    for sent in sents:
        pieces = _split_by_numbers(sent)
        for frag, nums in pieces:
            if nums:
                fragments.append((frag, nums))
    if not fragments:
        return [], [], []

    s_vecs = _embed([f for f, _ in fragments])
    t_vecs = _embed(tr_sents)

    ok: list[dict] = []
    bad: list[dict] = []
    weak: list[dict] = []
    for (sent, nums), sv in zip(fragments, s_vecs):

        # 取「最相近那一句」再往前往後各展 WINDOW 句，形成連續窗口。
        # 只用 top_k 散句會漏掉數字：一句「Google第3技的搜尋與其他廣告
        # 銀收」不含數字，但它的下一句就是「633.5 億」，散句取樣拿不到。
        best_score, best_i = max(
            ((_cos(sv, tv), i) for i, tv in enumerate(t_vecs)),
            default=(0.0, 0),
        )
        lo = max(0, best_i - WINDOW)
        hi = min(len(tr_sents), best_i + WINDOW + 1)
        window = tr_sents[lo:hi]
        window_norm = _norm("".join(window))

        for n in nums:
            entry = {"number": n, "sentence": sent[:50],
                     "matched": window[WINDOW][:60] if window else "",
                     "score": round(best_score, 3)}
            if best_score < MIN_ALIGN_SCORE:
                # 對齊本身不可信：不判通過，也不判失敗，標出來交人看。
                entry["aligned"] = False
                weak.append(entry)
            elif _norm(n) in window_norm:
                entry["aligned"] = True
                ok.append(entry)
            else:
                entry["aligned"] = True
                bad.append(entry)
    return ok, bad, weak


# ── 主流程 ─────────────────────────────────────────────────

def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    use_embed = "--no-embed" not in sys.argv
    if len(args) != 2:
        print(__doc__)
        return 2

    transcript_path, summary_path = Path(args[0]), Path(args[1])
    for p in (transcript_path, summary_path):
        if not p.exists():
            print(f"找不到檔案：{p}")
            return 2

    transcript = transcript_path.read_text(encoding="utf-8")
    summary = summary_path.read_text(encoding="utf-8")
    s_norm = _norm(summary)

    ent = extract_entities(transcript)
    problems = 0

    print("=== 召回率：逐字稿的實體，摘要有沒有 ===")
    for kind, label, floor in (
        ("hard", "硬事實（數字/金額/百分比）", RECALL_MIN_HARD),
        ("name", "專有名詞", RECALL_MIN_NAME),
    ):
        items = ent[kind]
        if not items:
            print(f"  {label}：抽取到 0 項，跳過")
            continue
        hit, missing = recall(items, s_norm)
        rate = len(hit) / len(items)
        if len(items) < MIN_ENTITY_SAMPLE:
            ok = True
            note = f"（樣本 {len(items)} < {MIN_ENTITY_SAMPLE}，不套門檻）"
        else:
            ok = rate >= floor
            note = f"（門檻 {floor:.0%}）"
        if not ok:
            problems += 1
        print(f"  [{'PASS' if ok else 'FAIL'}] {label}: "
              f"{len(hit)}/{len(items)} = {rate:.1%}{note}")
        for m in missing:
            print(f"        缺：{m}")

    print("\n=== 精確率：摘要的數字，逐字稿有沒有來源 ===")
    if not use_embed:
        print("  （--no-embed，跳過）")
    else:
        try:
            ok_list, bad_list, weak_list = precision_conflicts(summary, transcript)
        except EmbeddingUnavailable as e:
            print(f"  無法檢查：{e}")
            print("  提示：設定 YT_EMBED_HOST / YT_EMBED_PORT，"
                  "或用 --no-embed 跳過")
            return 2
        total = len(ok_list) + len(bad_list) + len(weak_list)
        if total == 0:
            print("  摘要裡沒有數字，跳過")
        else:
            rate = len(ok_list) / total
            if bad_list:
                problems += 1
            print(f"  [{'PASS' if not bad_list else 'FAIL'}] "
                  f"{len(ok_list)}/{total} = {rate:.1%} 的數字有來源"
                  f"（另 {len(weak_list)} 項對齊不足，需人工複核）")
            for b in bad_list:
                print(f"        不一致：{b['number']}（來自「{b['sentence']}」）")
                print(f"          對齊到：「{b['matched']}」 相似度 {b['score']}")
            for w in weak_list:
                print(f"        需人看：{w['number']}"
                      f"（對齊分數僅 {w['score']}）")

    print(f"\n{'通過' if problems == 0 else f'{problems} 項不合格'}")
    return 0 if problems == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
