"""HTML 結構解析：數 <body> 的直接子元素。

2026-12-05 建立。原本 test_html_layout.py 與 test_transcript_html.py 各有一套
實作（都是正則數深度），正則會被 <br>/<hr>/<img> 這類 void 元素帶歪，
導致正確結構被判紅、錯誤結構被判綠（Haiku 盲審實測 SURVIVED）。
現在統一用標準庫 html.parser。
"""

def body_top_level_tags(html: str) -> list[str]:
    """回傳 <body> 底下的直接子元素標籤名（深度 0）。

    用 html.parser 而不是正則數 depth：正則會把 `<br>`、`<hr>`、`<img>`
    這類「沒有斜線的 void 元素」當成容器開標籤，把結構算歪；HTMLParser
    內建 void element 清單，不會誤判。
    """
    from html.parser import HTMLParser

    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input",
            "link", "meta", "param", "source", "track", "wbr"}

    class BodyCollector(HTMLParser):
        def __init__(self):
            super().__init__()
            self.depth = 0
            self.in_body = False
            self.top: list[str] = []
            self._skip_depth = 0

        def handle_starttag(self, tag, attrs):
            if tag == "body":
                self.in_body = True
                return
            if not self.in_body:
                return
            if tag in ("script", "style"):
                self._skip_depth += 1
                return
            if self._skip_depth:
                if tag in ("script", "style"):
                    self._skip_depth += 1
                return
            # void 元素（<br>、<img>…）在 DOM 裡是 body 的直接子元素，
            # 所以頂層時要計入 top；但它們不是容器，不增加深度。
            # 漏計會讓「插一個 <br> 在 nav 與 main 之間」的突變 SURVIVED
            # （2026-12-05 Haiku 盲審實測：1440px 下 main 被推開 40px）。
            if tag in VOID:
                if self.depth == 0:
                    self.top.append(tag)
                return
            if self.depth == 0:
                self.top.append(tag)
            self.depth += 1

        def handle_endtag(self, tag):
            if tag == "body":
                self.in_body = False
                return
            if not self.in_body:
                return
            if tag in ("script", "style") and self._skip_depth:
                self._skip_depth -= 1
                return
            if self._skip_depth:
                return
            if tag not in VOID:
                self.depth -= 1

        def handle_startendtag(self, tag, attrs):
            # <br/> 這類自閉合：頂層時要計入 top，但不改深度
            if not self.in_body or self._skip_depth:
                return
            if tag in VOID:
                if self.depth == 0:
                    self.top.append(tag)
                return
            # 非 void 的自閉合寫法（<section/>）在瀏覽器裡仍算元素，
            # 但沒有對應的結束標籤可扣深度，這裡當作不影響深度。
            if self.depth == 0:
                self.top.append(tag)

    p = BodyCollector()
    p.feed(html)
    return p.top
