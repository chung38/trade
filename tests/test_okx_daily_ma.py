"""OKX 模擬盤日線 50MA 執行器:用假交易所驗證,不連網路。"""

from __future__ import annotations

import csv

import pytest

from core.live.okx_daily_ma import DailyMaRunner, decide_daily_ma
from core.live.okx_orb import DAY_SECONDS, DayState, load_okx_broker_class
from okx_fakes import FakeExchange

DAY = 20000 * DAY_SECONDS


def daily(closes, last_start):
    n = len(closes)
    return [[last_start - (n - 1 - k) * DAY_SECONDS, c, c, c, c] for k, c in enumerate(closes)]


def test_needs_enough_bars_and_processes_each_bar_once():
    st = DayState()
    assert decide_daily_ma(st, daily([100] * 49, DAY)).kind == "none"
    bars = daily([100] * 49 + [110], DAY)
    assert decide_daily_ma(st, bars).kind == "buy"
    assert decide_daily_ma(st, bars).kind == "none"


def test_hold_above_and_sell_below_ma():
    st = DayState(qty=0.01, entry_price=110)
    assert decide_daily_ma(st, daily([100] * 49 + [105], DAY)).kind == "none"
    assert decide_daily_ma(st, daily([100] * 49 + [105, 95], DAY + DAY_SECONDS)).kind == "sell"


def test_flat_below_ma_waits():
    assert decide_daily_ma(DayState(), daily([100] * 49 + [90], DAY)).kind == "none"


def _runner(tmp_path, demo=True):
    OKXBroker = load_okx_broker_class()
    ex = FakeExchange()
    broker = OKXBroker("k", "s", "p", demo=demo, exchange=ex)
    broker.connect()
    broker.confirm_live_trading(i_understand_the_risk=True)
    runner = DailyMaRunner(broker, "BTC/USDT", 50, tmp_path / "state.json",
                           tmp_path / "trades.csv", log=lambda *_: None, sleep=lambda _: None)
    return runner, ex


def test_runner_refuses_real_money(tmp_path):
    with pytest.raises(SystemExit, match="模擬"):
        _runner(tmp_path, demo=False)


def test_holds_across_days_then_sells_and_logs(tmp_path):
    runner, ex = _runner(tmp_path)
    # 最後一根(今天)還沒收完,不能用來判斷
    ex.ohlcv["1d"] = daily([100] * 49 + [110, 111], DAY + DAY_SECONDS)
    ex.price = 111.0
    assert runner.step(DAY + DAY_SECONDS + 60).kind == "buy"
    assert ex.orders[0][0] == "buy"

    # 隔天、後天仍在均線上:持有,不因換日而賣
    ex.ohlcv["1d"] = daily([100] * 49 + [110, 111, 112], DAY + 2 * DAY_SECONDS)
    assert runner.step(DAY + 2 * DAY_SECONDS + 60).kind == "none"
    ex.ohlcv["1d"] = daily([100] * 49 + [110, 111, 112, 113], DAY + 3 * DAY_SECONDS)
    assert runner.step(DAY + 3 * DAY_SECONDS + 60).kind == "none"
    assert len(ex.orders) == 1 and runner.state.qty > 0

    # 重開程式後跌破均線:賣出並記錄
    again = DailyMaRunner(runner.broker, "BTC/USDT", 50, tmp_path / "state.json",
                          tmp_path / "trades.csv", log=lambda *_: None, sleep=lambda _: None)
    ex.ohlcv["1d"] = daily([100] * 49 + [110, 111, 112, 113, 90, 90], DAY + 5 * DAY_SECONDS)
    ex.price = 90.0
    assert again.step(DAY + 5 * DAY_SECONDS + 60).kind == "sell"
    assert again.state.qty == 0
    rows = list(csv.DictReader((tmp_path / "trades.csv").open(encoding="utf-8")))
    assert len(rows) == 1 and rows[0]["tag"].startswith("D50MA:日線收盤")
    assert float(rows[0]["pnl"]) < 0
