"""把兩側都是中日韓字元的半形標點轉成全形。"""

from __future__ import annotations

_HALF_TO_FULL: dict[str, str] = {
    ",": "，",
    ".": "。",
    "?": "？",
    "!": "！",
    ";": "；",
    ":": "：",
}

_CJK_RANGES: tuple[tuple[int, int], ...] = (
    (0x3400, 0x4DBF),
    (0x4E00, 0x9FFF),
    (0xF900, 0xFAFF),
)

# 右側出現時視同 CJK：全形開引號與開括弧
_OPENING = "「『《【"
# 左側出現時視同 CJK：全形閉引號與閉括弧
_CLOSING = "」』）》】"


def _is_cjk(ch: str) -> bool:
    code = ord(ch)
    return any(lo <= code <= hi for lo, hi in _CJK_RANGES)


def normalize_punct(text: str) -> str:
    """把兩側都是中日韓字元的半形標點轉成全形。

    「兩側都是中日韓字元」：左邊最近的非空白字元與右邊最近的
    非空白字元都落在 U+3400–U+4DBF、U+4E00–U+9FFF、
    U+F900–U+FAFF 區間。

    全形閉/開括弧與引號視為 CJK 等效邊界：
    - 左側若是 `」』）》】`，視同 CJK。
    - 右側若是 `「『《【`，視同 CJK。

    非 CJK 與標點夾雜的半形標點（例如 `hello, world`、`版本 1.5`
    與單側 ASCII）保持原樣。
    """
    result: list[str] = []
    n = len(text)
    i = 0
    while i < n:
        ch = text[i]
        replacement = _HALF_TO_FULL.get(ch)
        if replacement is None:
            result.append(ch)
        else:
            left = i - 1
            while left >= 0 and text[left].isspace():
                left -= 1
            lch = text[left] if left >= 0 else ""
            right = i + 1
            while right < n and text[right].isspace():
                right += 1
            rch = text[right] if right < n else ""

            left_ok = bool(lch) and (_is_cjk(lch) or lch in _CLOSING)
            right_ok = bool(rch) and (_is_cjk(rch) or rch in _OPENING)
            if left_ok and right_ok:
                result.append(replacement)
            else:
                result.append(ch)
        i += 1
    return "".join(result)
