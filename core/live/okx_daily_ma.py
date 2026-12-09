"""OKX 模擬盤順勢執行器:日線站上 50 日均線就買,跌破就賣。

規則(日線以 UTC 00:00 收盤,也就是台灣時間每天早上 08:00):
1. 每根日 K 收盤後判斷一次。
2. 空手時:收盤價在 50 日均線之上,就用固定金額市價買進。
3. 持有時:收盤價跌破 50 日均線,就全部賣出。
4. 不當沖:一筆通常會抱一到幾週,中間不看盤中波動。

注意:這是「狀態」規則,不是「交叉」規則。第一次啟動時如果價格已經在均線之上,
會在下一次日 K 收盤後直接買進,這和回測的做法一致。

回測(BTC 日線,單邊扣 0.15%):2018–22 年化約 +39%、2023–24 約 +103%、
2025–26 約 +8%、最近一年約 +13%,最慘跌幅約 -59%。過去績效不代表未來。

只做多(現貨),只連 OKX 模擬交易。狀態、交易紀錄與下單流程沿用 okx_orb。

用法:
    python -m core.live.okx_daily_ma --symbol BTC/USDT --budget 100
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Optional

from .okx_ma20 import _closed
from .okx_orb import DAY_SECONDS, Action, DayState, OrbRunner, build_demo_broker


def decide_daily_ma(state: DayState, bars_1d: list, ma_len: int = 50) -> Action:
    """純函式:依已收完的日 K 決定動作;每根日 K 只處理一次。"""
    if len(bars_1d) < ma_len:
        return Action("none", "日 K 資料不足")
    last = bars_1d[-1]
    if last[0] <= state.last_bar_seen:
        return Action("none", "等待下一根日 K 收盤")
    state.last_bar_seen = last[0]

    closes = [b[4] for b in bars_1d[-ma_len:]]
    ma = sum(closes) / ma_len
    close = last[4]
    if state.qty > 0:
        if close < ma:
            return Action("sell", f"日線收盤 {close:.2f} 跌破 {ma_len}MA {ma:.2f}")
        return Action("none", f"持有中,收盤 {close:.2f} 仍在 {ma_len}MA {ma:.2f} 之上")
    if close > ma:
        return Action("buy", f"日線收盤 {close:.2f} 在 {ma_len}MA {ma:.2f} 之上")
    return Action("none", f"收盤 {close:.2f} 在 {ma_len}MA {ma:.2f} 之下,空手等待")


class DailyMaRunner(OrbRunner):
    TAG = "D50MA"

    def __init__(self, *args, ma_len: int = 50, **kwargs):
        super().__init__(*args, **kwargs)
        if ma_len < 2:
            raise SystemExit("⛔ --ma 至少要 2")
        self.ma_len = ma_len

    def decide_action(self, st: DayState, now: int) -> Action:
        raw = self.broker.exchange.fetch_ohlcv(self.symbol, "1d", limit=self.ma_len + 10)
        return decide_daily_ma(st, _closed(raw, DAY_SECONDS, now), self.ma_len)


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(description="OKX 模擬盤順勢:日線站上 50 日均線買、跌破賣")
    parser.add_argument("--symbol", default="BTC/USDT")
    parser.add_argument("--budget", type=float, default=100.0, help="每筆進場金額(USDT)")
    parser.add_argument("--ma", type=int, default=50, help="均線天數")
    parser.add_argument("--state", default="okx_daily_ma_state.json")
    parser.add_argument("--trades", default="okx_daily_ma_trades.csv")
    parser.add_argument("--poll", type=int, default=300, help="每幾秒檢查一次")
    parser.add_argument("--once", action="store_true",
                        help="只檢查一次就結束(給雲端排程用)")
    args = parser.parse_args(argv)

    broker = build_demo_broker()
    if broker is None:
        return 2
    symbol = broker.normalize_symbol(args.symbol)
    runner = DailyMaRunner(broker, symbol, args.budget, Path(args.state), Path(args.trades),
                           ma_len=args.ma)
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
