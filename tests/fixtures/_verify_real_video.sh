#!/usr/bin/env bash
# 用真實影片驗證端到端輸出（手動執行，不在 pytest 裡）
#
# 為什麼不在 pytest：它需要網路與本地 LLM，放進 CI 會紅。
# 這支腳本是「使用者實際會看到的東西」的驗證，跑一次約 15-20 分鐘。
#
# 影片：台積電張忠謀訪談 676 秒，177 段逐字稿，6 個官方章節，中文。
# 預期：章節標題是官方標題（不是「第 N 章」），MD/HTML/PDF 都有英文譯文。
set -euo pipefail

cd /Volumes/Mini_4TB/ai_workspace/youtube_summary/yt_summary
OUT=$(mktemp -d /Volumes/Mini_4TB/ai_workspace/youtube_summary/output/e2e-XXXXXX)

YT_LLM_MODEL=nvidia-nemotron-3.5-super-vl-120b-a12b-mlx \
  .venv/bin/python -m youtube_summary \
  "https://www.youtube.com/watch?v=Mr4GqenYwco" \
  --out-lang zh-TW,en --format md,html,pdf -o "$OUT"

MD=$(find "$OUT" -name "*.md" | head -1)
HTML=$(find "$OUT" -name "*.html" | head -1)
PDF=$(find "$OUT" -name "*.pdf" | head -1)
fail=0

pass() { echo "  PASS  $1"; }
bad()  { echo "  FAIL  $1"; fail=1; }

echo
echo "=== 三格式都存在 ==="
[ -f "$MD" ]   && pass "MD 存在"   || bad "MD 不存在"
[ -f "$HTML" ] && pass "HTML 存在" || bad "HTML 不存在"
[ -f "$PDF" ]  && pass "PDF 存在"  || bad "PDF 不存在"

echo "=== 章節標題是官方標題 ==="
if grep -q "^### 01\. 開場" "$MD"; then
  pass "標題 01 是官方標題"
else
  bad "標題 01 不是官方標題"
fi
if grep -qE "^### [0-9]+\. 第 [0-9]+ 章　" "$MD"; then
  bad "出現自動編號標題（官方標題被覆蓋）"
else
  pass "無自動編號標題"
fi

echo "=== 英文譯文 ==="
grep -q "^\*\*English\*\* — " "$MD" && pass "MD 有英文譯文段" || bad "MD 無英文譯文段"
grep -q 'class="translation"' "$HTML" && pass "HTML 有 translation div" || bad "HTML 無 translation div"

TXT=$(pdftotext "$PDF" - 2>/dev/null || true)
echo "$TXT" | grep -q "English" && pass "PDF 有英文標籤" || bad "PDF 無英文標籤"

echo "=== 無 dict 殘骸 ==="
if grep -qF "{'zh-TW'" "$MD" "$HTML" 2>/dev/null; then
  bad "出現 dict 殘骸"
else
  pass "無 dict 殘骸"
fi

echo
if [ "$fail" -ne 0 ]; then
  echo "RESULT: FAIL"
  echo "輸出：$OUT"
  exit 1
fi
echo "RESULT: PASS"
echo "輸出：$OUT"
