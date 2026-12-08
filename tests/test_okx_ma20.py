"""OKX 模擬盤 1H/4H 20MA 當沖執行器:用假交易所驗證,不連網路。"""

from __future__ import annotations

import csv

import pytest

from core.live.okx_ma20 import (
    FORCE_FLAT_FROM, H1, H4, NO_NEW_ENTRY_FROM, Ma20Runner, _closed, decide_ma20,
)
from core.live.okx_orb import DAY_SECONDS, DayState, load_okx_broker_class

DAY = 20000 * DAY_SECONDS            # 某個 UTC 日的 00:00


def bars_1h(closes, end_start):
    """最後一根 1H K 的開始時間為 end_start,往前排。"""
    n = len(closes)
    return [[end_start - (n - 1 - k) * H1, c, c, c, c] for k, c in enumerate(closes)]


def bars_4h(closes, end_start):
    n = len(closes)
    return [[end_start - (n - 1 - k) * H4, c, c, c, c] for k, c in enumerate(closes)]


UP_4H = bars_4h([100] * 19 + [110], DAY - H4)          # 4H 收盤在 20MA 之上
DOWN_4H = bars_4h([100] * 19 + [90], DAY - H4)
# 1H:前 20 根 100,倒數第二根 99(在 MA 下),最後一根 105(站上 MA)
CROSS = [100] * 20 + [99, 105]


def state():
    return DayState(day=DAY // DAY_SECONDS)


def test_closed_drops_unfinished_bar_and_duplicates():
    raw = [[DAY * 1000, 1, 2, 0.5, 1.5, 9], [DAY * 1000, 1, 2, 0.5, 1.6, 9],
           [(DAY + H1) * 1000, 1, 2, 0.5, 1.7, 9]]
    out = _closed(raw, H1, DAY + H1 + 10)
    assert out == [[DAY, 1.0, 2.0, 0.5, 1.6]]


def test_buy_only_when_1h_crosses_up_and_4h_above_ma():
    now = DAY + 6 * H1 + 5
    b1 = bars_1h(CROSS, DAY + 5 * H1)
    assert decide_ma20(state(), b1, UP_4H, now).kind == "buy"
    assert decide_ma20(state(), b1, DOWN_4H, now).kind == "none"
    already_above = bars_1h([100] * 20 + [104, 105], DAY + 5 * H1)
    assert decide_ma20(state(), already_above, UP_4H, now).kind == "none"


def test_each_1h_bar_is_processed_once():
    st = state()
    now = DAY + 6 * H1 + 5
    b1 = bars_1h(CROSS, DAY + 5 * H1)
    assert decide_ma20(st, b1, UP_4H, now).kind == "buy"
    assert decide_ma20(st, b1, UP_4H, now + 30).kind == "none"   # 下一輪輪詢同一根 K


def test_exit_when_1h_closes_below_ma():
    st = DayState(day=DAY // DAY_SECONDS, qty=0.01, entry_price=105)
    now = DAY + 7 * H1 + 5
    holding = bars_1h([100] * 21 + [101], DAY + 6 * H1)
    assert decide_ma20(st, holding, [], now).kind == "none"
    st.last_bar_seen = 0
    broke = bars_1h([100] * 21 + [95], DAY + 6 * H1)
    assert decide_ma20(st, broke, [], now).kind == "sell"


def test_no_new_entry_late_and_forced_flat_and_daily_cap():
    late = DAY + NO_NEW_ENTRY_FROM + 5
    b1 = bars_1h(CROSS, DAY + NO_NEW_ENTRY_FROM - H1)
    assert decide_ma20(state(), b1, UP_4H, late).kind == "none"

    holding = DayState(day=DAY // DAY_SECONDS, qty=0.01, entry_price=105)
    assert decide_ma20(holding, b1, [], DAY + FORCE_FLAT_FROM).kind == "sell"
    assert decide_ma20(holding, [], [], DAY + DAY_SECONDS + 5).kind == "sell"

    capped = DayState(day=DAY // DAY_SECONDS, trades_today=3)
    b1 = bars_1h(CROSS, DAY + 5 * H1)
    assert decide_ma20(capped, b1, UP_4H, DAY + 6 * H1 + 5, max_trades=3).kind == "none"


class FakeExchange:
    def __init__(self):
        self.markets = {"BTC/USDT": {"symbol": "BTC/USDT", "spot": True, "active": True,
                                     "limits": {"amount": {"min": 0.00001},
                                                "cost": {"min": 1}}}}
        self.ohlcv = {"1h": [], "4h": []}
        self.price = 100.0
        self.base_free = 0.0
        self.orders = []

    def set_sandbox_mode(self, enabled):
        pass

    def load_markets(self):
        return self.markets

    def fetch_ohlcv(self, symbol, timeframe, since=None, limit=None):
        return [[b[0] * 1000, *b[1:], 1.0] for b in self.ohlcv[timeframe]]

    def fetch_ticker(self, symbol):
        return {"last": self.price}

    def fetch_balance(self):
        return {"USDT": {"free": 1000, "total": 1000}, "BTC": {"free": self.base_free},
                "total": {"USDT": 1000, "BTC": self.base_free}}

    def amount_to_precision(self, symbol, amount):
        return f"{int(amount * 1e6) / 1e6:.6f}"

    def create_order(self, symbol, type_, side, amount, price, params):
        self.orders.append((side, amount))
        self.base_free += amount * 0.999 if side == "buy" else -amount
        return {"id": str(len(self.orders))}

    def fetch_order(self, order_id, symbol):
        side, amount = self.orders[int(order_id) - 1]
        fee = ({"cost": amount * 0.001, "currency": "BTC"} if side == "buy"
               else {"cost": amount * self.price * 0.001, "currency": "USDT"})
        return {"id": order_id, "filled": amount, "average": self.price,
                "status": "closed", "fee": fee}


def _runner(tmp_path, demo=True, max_trades=3):
    OKXBroker = load_okx_broker_class()
    ex = FakeExchange()
    broker = OKXBroker("k", "s", "p", demo=demo, exchange=ex)
    broker.connect()
    broker.confirm_live_trading(i_understand_the_risk=True)
    runner = Ma20Runner(broker, "BTC/USDT", 50, tmp_path / "state.json",
                        tmp_path / "trades.csv", log=lambda *_: None,
                        sleep=lambda _: None, max_trades=max_trades)
    return runner, ex


def test_runner_refuses_real_money(tmp_path):
    with pytest.raises(SystemExit, match="模擬"):
        _runner(tmp_path, demo=False)


def test_full_cycle_buy_hold_sell_and_log(tmp_path):
    runner, ex = _runner(tmp_path)
    ex.ohlcv["4h"] = UP_4H
    ex.ohlcv["1h"] = bars_1h(CROSS, DAY + 5 * H1) + [[DAY + 6 * H1, 105, 106, 104, 105.5]]
    ex.price = 105.0
    # 最後一根(DAY+6H)還沒收完,不能拿來判斷
    assert runner.step(DAY + 6 * H1 + 30).kind == "buy"
    assert ex.orders[0][0] == "buy"
    assert runner.step(DAY + 6 * H1 + 60).kind == "none"          # 同一根 K 不重買
    assert len(ex.orders) == 1

    ex.ohlcv["1h"] = bars_1h([100] * 20 + [99, 105, 96], DAY + 6 * H1)
    ex.price = 96.0
    assert runner.step(DAY + 7 * H1 + 30).kind == "sell"
    assert runner.state.qty == 0
    rows = list(csv.DictReader((tmp_path / "trades.csv").open(encoding="utf-8")))
    assert len(rows) == 1 and rows[0]["tag"].startswith("MA20:1H 收盤")
    assert float(rows[0]["pnl"]) < 0


def test_trades_per_day_cap_counts_attempts(tmp_path):
    runner, ex = _runner(tmp_path, max_trades=1)
    ex.ohlcv["4h"] = UP_4H
    ex.ohlcv["1h"] = bars_1h(CROSS, DAY + 5 * H1)
    runner.step(DAY + 6 * H1 + 30)
    ex.ohlcv["1h"] = bars_1h([100] * 20 + [99, 105, 96], DAY + 6 * H1)
    runner.step(DAY + 7 * H1 + 30)                                 # 賣出
    ex.ohlcv["1h"] = bars_1h([100] * 20 + [99, 105, 96, 106], DAY + 7 * H1)
    assert runner.step(DAY + 8 * H1 + 30).kind == "none"           # 今天額度用完
    assert [o[0] for o in ex.orders] == ["buy", "sell"]


def test_state_survives_restart_and_resets_next_day(tmp_path):
    runner, ex = _runner(tmp_path)
    ex.ohlcv["4h"] = UP_4H
    ex.ohlcv["1h"] = bars_1h(CROSS, DAY + 5 * H1)
    runner.step(DAY + 6 * H1 + 30)
    again = Ma20Runner(runner.broker, "BTC/USDT", 50, tmp_path / "state.json",
                       tmp_path / "trades.csv", log=lambda *_: None, sleep=lambda _: None)
    assert again.state.qty > 0 and again.state.trades_today == 1
    assert again.step(DAY + FORCE_FLAT_FROM + 1).kind == "sell"
    again.step(DAY + DAY_SECONDS + 30)
    assert again.state.day == DAY // DAY_SECONDS + 1 and again.state.trades_today == 0
