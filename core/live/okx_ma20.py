"""OKX 模擬盤當沖執行器:1 小時線 + 4 小時線對齊,20MA 進出場。

規則(以 UTC 日為一天,也就是台灣時間每天 08:00 換日):
1. 方向(4 小時線):最近一根已收完的 4H K 收盤價在 4H 20MA 之上,才允許做多。
2. 進場(1 小時線):1H K 收盤從 20MA 下方站上 20MA,就用固定金額市價買進。
3. 出場:1H K 收盤跌破 1H 20MA 就賣出。
4. 當天平倉:台灣 06:00(UTC 22:00)之後不開新倉;台灣 07:55(UTC 23:55)前一定全部賣出。
5. 每天最多進場 --max-trades 次(預設 3),避免盤整時來回被手續費吃掉。

只做多(現貨不能放空),只連 OKX 模擬交易。狀態、交易紀錄與下單流程沿用 okx_orb。

回測(BTC 2018-02~2026-12,扣單邊 0.15% 成本)這套規則年化約 -44%;
不算手續費時約 +10%。程式的目的是用假錢親眼驗證,不是賺錢保證。

用法:
    python -m core.live.okx_ma20 --symbol BTC/USDT --budget 100
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Optional

from .okx_orb import DAY_SECONDS, Action, DayState, OrbRunner, build_demo_broker

MA_LEN = 20
H1 = 3600
H4 = 4 * 3600
NO_NEW_ENTRY_FROM = DAY_SECONDS - 2 * H1     # UTC 22:00 起不開新倉
FORCE_FLAT_FROM = DAY_SECONDS - 5 * 60        # UTC 23:55 起強制平倉


def _closed(raw: list, bar_seconds: int, now: int) -> list:
    """ccxt OHLCV → [[開始秒, o, h, l, c], ...],只留已收完的 K,依時間排序、去重。"""
    seen = {}
    for t, o, h, l, c, *_ in raw:
        start = int(t) // 1000
        if start + bar_seconds <= now:
            seen[start] = [start, float(o), float(h), float(l), float(c)]
    return [seen[k] for k in sorted(seen)]


def _sma(closes: list, end: int) -> Optional[float]:
    """closes[end-MA_LEN+1 : end+1] 的平均;資料不足回傳 None。"""
    if end + 1 < MA_LEN:
        return None
    window = closes[end - MA_LEN + 1:end + 1]
    return sum(window) / MA_LEN


def decide_ma20(state: DayState, bars_1h: list, bars_4h: list, now: int,
                max_trades: int = 3) -> Action:
    """純函式:依已收完的 1H、4H K 與目前狀態決定動作。

    每根 1H K 只處理一次(state.last_bar_seen),重開程式或每 30 秒輪詢都不會重複觸發。
    """
    today = now // DAY_SECONDS
    seconds_into_day = now - today * DAY_SECONDS

    if state.qty > 0 and state.day != today:
        return Action("sell", "跨日仍有持倉,立即平倉")
    if state.qty > 0 and seconds_into_day >= FORCE_FLAT_FROM:
        return Action("sell", "收盤前強制平倉")

    if len(bars_1h) < MA_LEN + 1:
        return Action("none", "1 小時 K 線資料不足")
    last = bars_1h[-1]
    if last[0] <= state.last_bar_seen:
        return Action("none", "等待下一根 1 小時 K 收盤")
    state.last_bar_seen = last[0]

    closes = [b[4] for b in bars_1h]
    i = len(closes) - 1
    ma_now, ma_prev = _sma(closes, i), _sma(closes, i - 1)

    if state.qty > 0:
        if closes[i] < ma_now:
            return Action("sell", f"1H 收盤 {closes[i]:.2f} 跌破 20MA {ma_now:.2f}")
        return Action("none", "持倉中,1H 仍在 20MA 之上")

    if seconds_into_day >= NO_NEW_ENTRY_FROM:
        return Action("none", "接近換日,今天不再開新倉")
    if state.trades_today >= max_trades:
        return Action("none", f"今天已進場 {state.trades_today} 次,達上限")

    crossed_up = closes[i] > ma_now and closes[i - 1] <= ma_prev
    if not crossed_up:
        return Action("none", "1H 尚未由下往上站上 20MA")

    if len(bars_4h) < MA_LEN:
        return Action("none", "4 小時 K 線資料不足")
    closes_4h = [b[4] for b in bars_4h]
    ma_4h = _sma(closes_4h, len(closes_4h) - 1)
    if closes_4h[-1] <= ma_4h:
        return Action("none", f"4H 收盤 {closes_4h[-1]:.2f} 在 20MA {ma_4h:.2f} 之下,不做多")

    return Action("buy", f"4H 在 20MA 上,1H 收盤 {closes[i]:.2f} 站上 20MA {ma_now:.2f}")


class Ma20Runner(OrbRunner):
    TAG = "MA20"

    def __init__(self, *args, max_trades: int = 3, **kwargs):
        super().__init__(*args, **kwargs)
        if max_trades < 1:
            raise SystemExit("⛔ --max-trades 至少要 1")
        self.max_trades = max_trades

    def _bars(self, timeframe: str, bar_seconds: int, now: int) -> list:
        raw = self.broker.exchange.fetch_ohlcv(self.symbol, timeframe, limit=MA_LEN + 10)
        return _closed(raw, bar_seconds, now)

    def decide_action(self, st: DayState, now: int) -> Action:
        bars_1h = self._bars("1h", H1, now)
        bars_4h = self._bars("4h", H4, now) if st.qty <= 0 else []
        return decide_ma20(st, bars_1h, bars_4h, now, self.max_trades)


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(description="OKX 模擬盤當沖:1H/4H 對齊 20MA")
    parser.add_argument("--symbol", default="BTC/USDT")
    parser.add_argument("--budget", type=float, default=100.0, help="每筆進場金額(USDT)")
    parser.add_argument("--max-trades", type=int, default=3, help="每天最多進場次數")
    parser.add_argument("--state", default="okx_ma20_state.json")
    parser.add_argument("--trades", default="okx_ma20_trades.csv")
    parser.add_argument("--poll", type=int, default=30, help="每幾秒檢查一次")
    parser.add_argument("--once", action="store_true",
                        help="只檢查一次就結束(給雲端排程用)")
    args = parser.parse_args(argv)

    broker = build_demo_broker()
    if broker is None:
        return 2
    symbol = broker.normalize_symbol(args.symbol)
    runner = Ma20Runner(broker, symbol, args.budget, Path(args.state), Path(args.trades),
                        max_trades=args.max_trades)
    if args.once:
        action = runner.step()
        print(f"[{runner.TAG}] {action.kind}: {action.reason}")
        return 0
    try:
        runner.run_forever(args.poll)
    except KeyboardInterrupt:
        print("已停止。持倉狀態已存檔,重開會接續。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
