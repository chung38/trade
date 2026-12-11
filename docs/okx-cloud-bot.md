# 不開電腦也能跑：用 GitHub Actions 雲端排程

`.github/workflows/okx-bot.yml` 會在 GitHub 的雲端每 5 分鐘檢查一次兩支機器人：

- **20MA 當沖**（`core.live.okx_ma20`）：每根 1 小時 K 收完後的下一次檢查做判斷。
- **日線 50MA**（`core.live.okx_daily_ma`）：每天台灣 08:00 後的第一次執行會判斷前一天的日 K，其餘時間不動作。

預設只連 **OKX 模擬交易**（假錢），電腦可以關掉。

GitHub 的定時排程很不準（實測一天只觸發 3 次），所以每次執行會連續跑約 5.5 小時，
結束前自己觸發下一次執行接力。每小時的排程只是接力斷掉時的備援。

## 啟用步驟（只要做一次）

1. **建議先把專案改成私人**：GitHub 專案頁 → Settings → 最下面 Danger Zone →
   Change visibility → Private。公開專案的執行紀錄和交易紀錄任何人都看得到。
2. 在 OKX「模擬交易」建立 API key（只勾「交易」，不要勾「提領」）。
   **不要綁定 IP**：GitHub 雲端每次的 IP 都不一樣，綁了會被 OKX 擋掉。
3. GitHub 專案頁 → Settings → Secrets and variables → Actions：
   - **Secrets** 分頁按 New repository secret，新增三個：
     `OKX_API_KEY`、`OKX_API_SECRET`、`OKX_API_PASSPHRASE`
   - 也可以放在 Settings → Environments 裡名為 `API key` 的環境；
     環境名稱不同的話，新增 repository variable `OKX_ENVIRONMENT` 填入環境名稱。
4. Actions 分頁 → 左邊選「OKX bot」→ Run workflow，手動跑一次確認沒有錯誤。

## 可調整的設定（Variables，可不填）

| 名稱 | 預設 | 用途 |
|---|---|---|
| `OKX_SYMBOL` | `BTC/USDT` | 交易哪個幣 |
| `OKX_MA20_BUDGET` | `100` | 20MA 當沖每筆金額（USDT） |
| `OKX_DAILY_BUDGET` | `100` | 日線 50MA 每筆金額（USDT） |
| `OKX_MA20_ENABLED` | `true` | 填 `false` 就停掉 20MA 當沖 |
| `OKX_DAILY_ENABLED` | `true` | 填 `false` 就停掉日線 50MA |
| `OKX_POLL_SECONDS` | `300` | 每隔幾秒檢查一次 |
| `OKX_RUN_SECONDS` | `19800` | 每次執行連續跑幾秒再接力（上限約 5.8 小時） |

要全部停止：在 **Variables** 分頁（或放金鑰的 Environment）新增 `OKX_BOT_ENABLED`，值填 `false`，
再到 Actions 把正在跑的那次 Cancel。取消的那次不會再接力。

## 看結果

- Actions 分頁每一次執行的「Run bots」步驟會印出每次檢查的決定與原因。
- 每次執行最下面的 Artifacts 有 `okx-bot-state`，下載後裡面是兩支的交易紀錄 CSV。

## 限制

- 接力之間會有幾分鐘空檔（新的執行要排隊、安裝）。當沖如果沒趕上台灣 07:55 的平倉，
  下一次檢查會立刻賣掉。
- 持倉狀態在每次執行結束時才存檔。如果某次執行中途當掉，這 5.5 小時內的買賣狀態會遺失。
- 機器人的持倉狀態存在 GitHub Actions 的快取裡。快取如果被清掉，機器人會忘記自己買過，
  可能再買一次，也不會幫你賣掉之前那筆。每次接力都會用到快取，正常情況下不會被清掉。
- 專案超過 60 天沒有任何更新時，GitHub 會自動停用排程，要到 Actions 頁面重新啟用。
