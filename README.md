# youtube-summary

Local-only endpoint guard (`local_guard`) for provider configuration.

## 開發者設定

clone 後執行一次，安裝 git hooks（ruff、mypy、CI preflight、授權檢查）：

    ./scripts/install-hooks.sh

hooks 定義在 `scripts/hooks/`，是 repo 的一部分，不是本地設定。
若不想使用，跳過這步即可；CI 仍會跑完整的測試與 lint。

修改 `src/` 或 `tests/` 的 commit 需要以下其中一個標記：

- `[main-authorized-by-user]` — 本專案維護者的 commit（還需 `Delegated-By: <uuid>`）
- `[external-contributor]` — 外部貢獻者

## 臨時快照

`git for-each-ref refs/snapshots/` 可列出自動快照（每 30 分鐘，保留 48 個）。
還原某個快照：

    git checkout refs/snapshots/<時間> -- .
