# 不開電腦也能跑：用 GitHub Actions 雲端排程

`.github/workflows/okx-bot.yml` 會在 GitHub 的雲端每小時跑一次兩支機器人：

- **20MA 當沖**（`core.live.okx_ma20`）：每小時第 3 分鐘檢查剛收完的 1 小時 K。
- **日線 50MA**（`core.live.okx_daily_ma`）：每天台灣 08:00 後的第一次執行會判斷前一天的日 K，其餘時間不動作。

預設只連 **OKX 模擬交易**（假錢），電腦可以關掉。

## 啟用步驟（只要做一次）

1. **建議先把專案改成私人**：GitHub 專案頁 → Settings → 最下面 Danger Zone →
   Change visibility → Private。公開專案的執行紀錄和交易紀錄任何人都看得到。
2. 在 OKX「模擬交易」建立 API key（只勾「交易」，不要勾「提領」）。
   **不要綁定 IP**：GitHub 雲端每次的 IP 都不一樣，綁了會被 OKX 擋掉。
3. GitHub 專案頁 → Settings → Secrets and variables → Actions：
   - **Secrets** 分頁按 New repository secret，新增三個：
     `OKX_API_KEY`、`OKX_API_SECRET`、`OKX_API_PASSPHRASE`
   - 也可以放在 Settings → Environments 裡名為 `Configure API key` 的環境；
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

要全部停止：在 **Variables** 分頁新增 `OKX_BOT_ENABLED`，值填 `false`。

## 看結果

- Actions 分頁每一次執行的「20MA day trading」「Daily 50MA trend」步驟會印出這小時的決定與原因。
- 每次執行最下面的 Artifacts 有 `okx-bot-state`，下載後裡面是兩支的交易紀錄 CSV。

## 限制

- GitHub 排程常會延遲幾分鐘到十幾分鐘，偶爾會漏跑一次。當沖如果沒趕上台灣 07:56 的平倉，
  台灣 08:03 那次會立刻賣掉。
- 機器人的持倉狀態存在 GitHub Actions 的快取裡。快取如果被清掉，機器人會忘記自己買過，
  可能再買一次，也不會幫你賣掉之前那筆。每小時都會用到快取，正常情況下不會被清掉。
- 專案超過 60 天沒有任何更新時，GitHub 會自動停用排程，要到 Actions 頁面重新啟用。
