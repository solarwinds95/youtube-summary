#!/bin/sh
# record_review.sh — H24 candidate（B3：審查者 run id 來源 + Gateway 軌跡驗證）。
# 由「審查者的 subagent run」在它自己的 exec 裡呼叫。
#
#   record_review.sh --tree <T> --implementer-run <I> --verdict PASS|FAIL [--reviewer-run <R>] [--note <文字>]
#
# 審查者 run id 來源：$OPENCLAW_RUN_ID 優先，其次 --reviewer-run；兩者都沒有 → 拒絕；兩者都有但不同 → 拒絕。
#
# 拒絕條件（任一即不寫入，exit 1；fail-closed）：
#   1) --tree 不是 40 位十六進位；verdict 不是 PASS/FAIL
#   2) R 或 I 不是合法、非 nil 的 UUID；R = I（自審）
#   3) git write-tree ≠ --tree（審查途中索引被改過）
#   4) R 或 I 在 Gateway 記錄中不存在，或其 sessionKey 不是 subagent
#   5) 無法歸因本次呼叫者：視窗內沒有進行中的呼叫、超過單頁、進行中的來源多於一組，或 audit 失敗
#   6) R 不是本次呼叫者（借用他人的 run id）
#   7) R 與 I 屬同一 session（同 session 自審）
#
# 呼叫者歸因（不是密碼學證明；殘餘風險見 GUARDRAIL-DESIGN.md）：
#   Gateway 在工具呼叫開始時寫入 tool.action.started，命令完成才寫 tool.action.finished（同一 toolCallId）。
#   本腳本正在呼叫者自己的 exec 裡執行，所以呼叫者的這次呼叫仍「進行中」。腳本以啟動時間 T0 為基準，
#   取 [T0-2 秒, T0] 內「已 started 且尚無 finished」的呼叫；只有恰好一組 (sessionKey, runId) 才採信，
#   且 sessionKey 必須是 subagent。視窗內尚無紀錄時重試（最多 4 次），因為 audit 寫入可能延遲。
#
# 寫入：$(git rev-parse --git-common-dir)/openclaw-reviews.jsonl（append-only，不在工作樹內，git add 碰不到）
set -u

fail() { echo "🛑 record_review: $*" >&2; exit 1; }

T0=$(python3 -c 'import time; print(int(time.time() * 1000))') || fail "無法取得目前時間"
WINDOW_MS=2000
SUBAGENT_RE='^agent:[^:]+:subagent:'
UUID_RE='^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$'
NIL=00000000-0000-0000-0000-000000000000

TREE=""; REV=""; IMPL=""; VERDICT=""; NOTE=""
while [ $# -gt 0 ]; do
  case "$1" in
    --tree)            [ $# -ge 2 ] || fail "--tree 缺值";            TREE=$2;    shift 2 ;;
    --reviewer-run)    [ $# -ge 2 ] || fail "--reviewer-run 缺值";    REV=$2;     shift 2 ;;
    --implementer-run) [ $# -ge 2 ] || fail "--implementer-run 缺值"; IMPL=$2;    shift 2 ;;
    --verdict)         [ $# -ge 2 ] || fail "--verdict 缺值";         VERDICT=$2; shift 2 ;;
    --note)            [ $# -ge 2 ] || fail "--note 缺值";            NOTE=$2;    shift 2 ;;
    *) fail "未知參數：$1" ;;
  esac
done

case "$VERDICT" in PASS|FAIL) ;; *) fail "verdict 必須是 PASS 或 FAIL（收到：${VERDICT}）" ;; esac
printf '%s' "$TREE" | grep -Eq '^[0-9a-f]{40}$' || fail "--tree 必須是 40 位十六進位（收到：${TREE}）"
[ -n "$IMPL" ] || fail "缺少 --implementer-run"

ENV_RUN=${OPENCLAW_RUN_ID:-}
if [ -n "$ENV_RUN" ] && [ -n "$REV" ] && [ "$ENV_RUN" != "$REV" ]; then
  fail "OPENCLAW_RUN_ID=${ENV_RUN} 與 --reviewer-run=${REV} 不一致（只能有一個審查者 run id）"
fi
if [ -n "$ENV_RUN" ]; then REV=$ENV_RUN; REV_SRC=env
elif [ -n "$REV" ]; then REV_SRC=arg
else fail "缺少審查者 run id：請設定 OPENCLAW_RUN_ID，或由主代理以 --reviewer-run 傳入（sessions_spawn 回傳的 runId）"
fi
REV=$(printf '%s' "$REV" | tr 'A-F' 'a-f')
IMPL=$(printf '%s' "$IMPL" | tr 'A-F' 'a-f')

for v in "$REV" "$IMPL"; do
  printf '%s' "$v" | grep -Eq "$UUID_RE" || fail "run id 格式錯誤：$v"
  [ "$v" = "$NIL" ] && fail "不可為 nil UUID"
done
[ "$REV" = "$IMPL" ] && fail "審查者與實作者相同（自審）"

GD=$(git rev-parse --git-common-dir 2>/dev/null) || fail "不在 git repo 內"
GD=$(cd "$GD" 2>/dev/null && pwd -P) || fail "無法定位 git 目錄"
TOP=$(git rev-parse --show-toplevel 2>/dev/null) || fail "無法定位工作樹"

NOW=$(git write-tree 2>/dev/null) || fail "git write-tree 失敗"
[ "$NOW" = "$TREE" ] || fail "索引已變更（現在 ${NOW}，你審的是 ${TREE}）：請對目前內容重新審查"

WORKD=$(mktemp -d) || fail "無法建立暫存目錄"
trap 'rm -rf "$WORKD"' EXIT

# 步驟 1：本次呼叫者的 (sessionKey, runId)，stdout 印出 "<sessionKey> <runId>"。
self_identity() {
  n=0
  while [ "$n" -lt 4 ]; do
    n=$((n + 1))
    if ! openclaw audit --kind tool_action --after $((T0 - WINDOW_MS)) --limit 500 --json \
         >"$WORKD/self.json" 2>"$WORKD/err"; then
      echo "openclaw audit 失敗（fail-closed）：$(head -c 200 "$WORKD/err")" >&2
      return 1
    fi
    rc=0
    python3 -c '
import json, re, sys
d = json.load(open(sys.argv[1], encoding="utf-8"))
t0, rx = int(sys.argv[3]), sys.argv[2]
if d.get("nextCursor"):
    print("視窗內紀錄超過 500 筆，無法保證單一來源（fail-closed）", file=sys.stderr); sys.exit(1)
ev = d.get("events", [])
done = {e.get("toolCallId") for e in ev if e.get("action") == "tool.action.finished"}
live = [e for e in ev if e.get("action") == "tool.action.started"
        and e.get("occurredAt", 0) <= t0 and e.get("toolCallId") not in done]
pairs = sorted({(e.get("sessionKey", ""), e.get("runId", "")) for e in live})
if not pairs:
    print("視窗內尚無進行中（started 且未 finished）的 tool.action", file=sys.stderr); sys.exit(3)
if len(pairs) != 1:
    print(f"視窗內有 {len(pairs)} 組進行中的呼叫來源，無法歸因（fail-closed）：{pairs}", file=sys.stderr); sys.exit(1)
s, r = pairs[0]
if not re.match(rx, s):
    print(f"本次呼叫者不是 subagent session（{s}）", file=sys.stderr); sys.exit(1)
print(s, r)
' "$WORKD/self.json" "$SUBAGENT_RE" "$T0" || rc=$?
    [ "$rc" -eq 3 ] || return "$rc"
    sleep 0.5
  done
  echo "視窗內 4 次查詢後仍無進行中的 tool.action（fail-closed）" >&2
  return 1
}

# 步驟 2：run 在 Gateway 記錄中存在且為 subagent；stdout 印出其 sessionKey。
# 不用 --kind agent_run：執行中的 subagent 尚無 agent_run 紀錄（實測），只有 tool_action。
run_session() {
  if ! openclaw audit --run "$1" --json --limit 50 >"$WORKD/run.json" 2>"$WORKD/err"; then
    echo "openclaw audit 失敗（fail-closed）：$(head -c 200 "$WORKD/err")" >&2
    return 1
  fi
  python3 -c '
import json, re, sys
path, run, rx = sys.argv[1:4]
ev = [e for e in json.load(open(path, encoding="utf-8")).get("events", []) if e.get("runId") == run]
keys = sorted({e["sessionKey"] for e in ev if e.get("sessionKey")})
if not keys:
    print(f"run {run} 不存在於 Gateway 記錄", file=sys.stderr); sys.exit(1)
if len(keys) != 1:
    print(f"run {run} 對應多個 sessionKey（fail-closed）：{keys}", file=sys.stderr); sys.exit(1)
if not re.match(rx, keys[0]):
    print(f"run {run} 不是 subagent run（sessionKey={keys[0]}）", file=sys.stderr); sys.exit(1)
print(keys[0])
' "$WORKD/run.json" "$1" "$SUBAGENT_RE"
}

SELF=$(self_identity) || fail "無法歸因本次呼叫者（見上）"
S_SELF=${SELF% *}
R_SELF=${SELF#* }
S_REV=$(run_session "$REV") || fail "審查者 run 驗證失敗（見上）"
S_IMPL=$(run_session "$IMPL") || fail "實作者 run 驗證失敗（見上）"
[ "$R_SELF" = "$REV" ] || fail "審查者 ${REV} 不是本次呼叫者（呼叫者是 ${R_SELF}）：不可借用他人的 run id"
[ "$S_REV" = "$S_SELF" ] || fail "審查者 sessionKey（${S_REV}）與本次呼叫者（${S_SELF}）不符"
[ "$S_REV" != "$S_IMPL" ] || fail "審查者與實作者同屬 session ${S_REV}（同 session 自審）"

python3 - "$GD/openclaw-reviews.jsonl" "$TREE" "$REV" "$IMPL" "$VERDICT" "$NOTE" "$TOP" "$S_REV" "$S_IMPL" "$REV_SRC" <<'PY' || fail "寫入審查紀錄失敗"
import datetime, json, sys
path, tree, rev, impl, verdict, note, top, s_rev, s_impl, src = sys.argv[1:11]
rec = {"ts": datetime.datetime.now(datetime.timezone.utc).isoformat(),
       "tree": tree, "verdict": verdict,
       "reviewer_run": rev, "implementer_run": impl,
       "reviewer_session": s_rev, "implementer_session": s_impl,
       "reviewer_source": src,
       "repo": top, "note": note}
with open(path, "a", encoding="utf-8") as f:
    f.write(json.dumps(rec, ensure_ascii=False) + "\n")
print(f"recorded {verdict} tree={tree} reviewer={rev} implementer={impl}")
PY
echo "注意：審查者身分依 Gateway tool-action 紀錄（${WINDOW_MS} ms 視窗）歸因，不是密碼學證明。" >&2
