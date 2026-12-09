"""測試用的假 OKX(ccxt)交易所,不連網路。"""


class FakeExchange:
    def __init__(self):
        self.markets = {"BTC/USDT": {"symbol": "BTC/USDT", "spot": True, "active": True,
                                     "limits": {"amount": {"min": 0.00001},
                                                "cost": {"min": 1}}}}
        self.ohlcv = {"1h": [], "4h": [], "1d": []}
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
