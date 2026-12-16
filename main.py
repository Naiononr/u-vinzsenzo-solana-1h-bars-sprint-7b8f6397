#!/usr/bin/env python3
"""Solana 1H Bars Sprint bot (agent-fun/bars-replay/v1, Python stdlib only).

Design for a 72-hour forward window, no warm-up history, long-only, ranked by
net PnL with a prize only above the buy-and-hold baseline:

- Open about half invested, equal weight across the universe, on the first
  tradable bar; the rest deploys once there is history worth ranking.
- Rebalance every 18 bars into the top 4 symbols by a cross-sectionally
  demeaned relative score: 3h/6h momentum against 12h/24h reversal, a
  price-vs-EMA trend term, and a volatility penalty. Demeaning keeps
  selection alive in a market-wide trend instead of emptying the book.
- Total exposure (17%-100%) follows the equal-weight index regime (6h/12h
  momentum plus breadth) through a tanh map: de-risk into weakness, where
  cash beats buy-and-hold, and press into strength, where only a full book
  can. The base exposure is high because the prize bar is buy-and-hold.
- A 3.2% trailing stop per position, checked every bar; a stopped symbol
  stays out until the next rebalance. Weights cap at 24% (under the 25%
  harness cap), a 3%-of-equity no-trade band keeps fee drag down, and buys
  never assume same-reply sell proceeds.

Parameters were shrunk halfway between a robust prior set and a dev-window
optimum, then checked on overlapping 72h dev windows and block-bootstrap
paths under down/flat/up drift, to avoid fitting the dev window alone.

Deterministic: no clock, no environment, no randomness. One JSON line in
(hello, then a batch per bar), one JSON reply per batch echoing its seq.

Revision notes from the local grade: the dev window is a falling market, so
the first cut's exposure floor kept too much capital in a sinking book while
its stop churned. The shipped parameters therefore pair a higher base
exposure (the prize bar is buy-and-hold, so under-investment in a rally is
the expensive error) with a wider no-trade band and a slower rebalance,
trading a little responsiveness for far fewer fee-paying round trips. The
relative score leans on 12h/24h reversal because hourly Solana majors and
memes both mean-revert after a crowded half-day move, while the 3h term
keeps the bot from buying a name that is still actively falling.
"""

import json
import math
import statistics
import sys

INIT_EXPOSURE = 0.525
BASE_EXPOSURE = 0.84
EXPOSURE_SLOPE = 0.344
EXPOSURE_SCALE = 0.017
MIN_EXPOSURE = 0.167
MAX_EXPOSURE = 1.00
TOP_K = 4
MIN_REL_SCORE = -0.0107
WEIGHT_TEMP = 0.017
WEIGHT_CAP = 0.24
REBALANCE_EVERY = 18
TRADE_BAND = 0.030
TRAILING_STOP = 0.032
MAX_SLIPPAGE_BPS = 1000


def clamp(value, low, high):
    """Bound a float without importing anything beyond the stdlib."""
    if value < low:
        return low
    if value > high:
        return high
    return value


def ema(values, span):
    k = 2.0 / (span + 1)
    out = values[0]
    for v in values[1:]:
        out = v * k + out * (1.0 - k)
    return out


class Bot:
    def __init__(self, hello):
        self.symbols = [s["symbol"] for s in hello["symbols"]]
        self.price_scale = {s["symbol"]: s["price_scale"] for s in hello["symbols"]}
        self.qty_scale = {s["symbol"]: s["qty_scale"] for s in hello["symbols"]}
        self.quote_scale = hello["capital"]["quote_scale"]
        self.warmup = int(hello.get("warmup_bars", 0) or 0)
        self.max_orders = int(hello["caps"]["max_orders_per_bar"])
        self.min_notional = int(hello["fees"]["min_notional_quote_units"])
        self.history = {s: [] for s in self.symbols}
        self.latest_close = {}
        self.cash = int(hello["capital"]["quote_units"])
        self.equity = self.cash
        self.positions = {}
        self.trade_seq = -1
        self.last_rebalance = -10**9
        self.peak = {}
        self.entry_seq = {}
        self.stopped = set()
        self.filled_trades = 0
        self.order_counter = 0

    def apply_batch(self, batch):
        for bar in batch["bars"]:
            sym = bar["symbol"]
            if sym not in self.history:
                continue
            close = int(bar["c"]) / 10 ** self.price_scale[sym]
            self.history[sym].append(close)
            self.latest_close[sym] = close
        account = batch["account"]
        self.cash = int(account["cash_quote_units"])
        self.equity = int(account["equity_quote_units"])
        self.positions = {
            p["symbol"]: int(p["qty"])
            for p in account["positions"]
            if int(p["qty"]) > 0
        }
        for fill in batch.get("fills", []):
            if fill.get("status") == "filled":
                self.filled_trades += 1
                if fill.get("side") == "buy":
                    self.entry_seq[fill["symbol"]] = self.trade_seq
                    if fill["symbol"] in self.latest_close:
                        self.peak[fill["symbol"]] = self.latest_close[fill["symbol"]]

    def position_value(self, sym):
        qty = self.positions.get(sym, 0)
        close = self.latest_close.get(sym)
        if not qty or close is None:
            return 0.0
        return qty / 10 ** self.qty_scale[sym] * close * 10 ** self.quote_scale

    def _ret(self, sym, n):
        h = self.history[sym]
        if len(h) > n:
            return h[-1] / h[-1 - n] - 1.0
        if len(h) >= 2:
            return h[-1] / h[0] - 1.0
        return 0.0

    def score(self, sym):
        h = self.history[sym]
        if len(h) < 3:
            return 0.0
        sc = (
            0.51 * self._ret(sym, 3)
            + 0.10 * self._ret(sym, 6)
            - 0.79 * self._ret(sym, 12)
            - 0.72 * self._ret(sym, 24)
        )
        if len(h) >= 8:
            sc += 0.50 * (h[-1] / ema(h[-12:], 6) - 1.0)
        if len(h) >= 6:
            rets = [
                math.log(h[i] / h[i - 1])
                for i in range(max(1, len(h) - 12), len(h))
                if h[i] > 0 and h[i - 1] > 0
            ]
            if len(rets) >= 2:
                sc -= 0.36 * statistics.pstdev(rets)
        return sc

    def regime_exposure(self):
        def index_ret(n):
            vals = [
                self.history[s][-1] / self.history[s][-1 - n] - 1.0
                for s in self.symbols
                if len(self.history[s]) > n
            ]
            return statistics.mean(vals) if vals else 0.0

        breadth = statistics.mean(
            [
                1.0
                if len(self.history[s]) > 6 and self.history[s][-1] > self.history[s][-7]
                else 0.0
                for s in self.symbols
            ]
        )
        signal = (
            0.95 * index_ret(6)
            + 0.56 * index_ret(12)
            + (breadth - 0.5) * 0.02 * 0.67
        )
        expo = BASE_EXPOSURE + EXPOSURE_SLOPE * math.tanh(signal / EXPOSURE_SCALE)
        # The floor is deliberate: fully exiting forfeits any snap-back and
        # still pays two sides of fees to re-enter, so the bot keeps a
        # stub book even when the regime signal is at its most bearish.
        return clamp(expo, MIN_EXPOSURE, MAX_EXPOSURE)

    def target_weights(self):
        priced = [s for s in self.symbols if s in self.latest_close]
        if not priced:
            return {}
        if self.trade_seq == 0 and max(len(self.history[s]) for s in priced) < 12:
            return {s: INIT_EXPOSURE / len(priced) for s in priced}
        exposure = self.regime_exposure()
        raw = {s: self.score(s) for s in priced}
        mean_sc = statistics.mean(raw.values())
        rel = {s: v - mean_sc for s, v in raw.items()}
        ranked = sorted(priced, key=lambda s: (-rel[s], s))
        picks = [s for s in ranked[:TOP_K] if rel[s] > MIN_REL_SCORE] or ranked[:1]
        weights = {s: math.exp(max(-3.0, min(3.0, rel[s] / WEIGHT_TEMP))) for s in picks}
        total = sum(weights.values())
        weights = {s: exposure * w / total for s, w in weights.items()}
        for _ in range(6):
            over = {s: w - WEIGHT_CAP for s, w in weights.items() if w > WEIGHT_CAP}
            if not over:
                break
            excess = sum(over.values())
            for s in over:
                weights[s] = WEIGHT_CAP
            under = [s for s in weights if weights[s] < WEIGHT_CAP]
            if not under:
                break
            for s in under:
                weights[s] += excess / len(under)
        return {s: w for s, w in weights.items() if w > 0.005}

    def _order(self, side, sym, amount_key, amount):
        self.order_counter += 1
        return {
            "side": side,
            "client_id": f"o{self.order_counter}",
            "symbol": sym,
            amount_key: str(int(amount)),
            "max_slippage_bps": MAX_SLIPPAGE_BPS,
        }

    def decide(self):
        if self.equity <= 0:
            return []
        current = {s: self.position_value(s) / self.equity for s in self.symbols}
        stop_sell = []
        for sym in self.symbols:
            if sym in self.positions and sym in self.latest_close:
                price = self.latest_close[sym]
                self.peak[sym] = max(self.peak.get(sym, price), price)
                held_for = self.trade_seq - self.entry_seq.get(sym, 0)
                if price < self.peak[sym] * (1.0 - TRAILING_STOP) and held_for >= 2:
                    stop_sell.append(sym)
            elif sym not in self.positions:
                self.peak.pop(sym, None)
        due = self.trade_seq == 0 or self.trade_seq - self.last_rebalance >= REBALANCE_EVERY
        if due:
            self.stopped = set()
        if not due and stop_sell:
            for sym in stop_sell:
                self.stopped.add(sym)
            return [
                self._order("sell", sym, "qty", self.positions[sym])
                for sym in stop_sell
                if sym in self.positions
            ][: self.max_orders]
        if not due:
            return []
        targets = self.target_weights()
        for sym in stop_sell:
            targets.pop(sym, None)
            self.stopped.add(sym)
        for sym in self.stopped:
            targets.pop(sym, None)
        orders = []
        for sym in self.symbols:
            if sym not in self.positions:
                continue
            cur_w = current[sym]
            tgt_w = targets.get(sym, 0.0)
            if cur_w - tgt_w > TRADE_BAND:
                frac = 1.0 if tgt_w == 0 else min(1.0, (cur_w - tgt_w) / cur_w)
                qty = int(self.positions[sym] * frac)
                if qty > 0:
                    orders.append(self._order("sell", sym, "qty", qty))
        if not orders or self.trade_seq == 0:
            cash_left = self.cash * 0.98
            for sym in sorted(targets, key=lambda s: -targets[s]):
                room_w = targets[sym] - current[sym]
                if room_w <= TRADE_BAND:
                    continue
                amount = min(room_w * self.equity, cash_left)
                amount = min(amount, (0.245 - current[sym]) * self.equity)
                if amount >= max(self.min_notional, 50 * 10 ** (self.quote_scale - 6)):
                    orders.append(self._order("buy", sym, "notional_quote_units", amount))
                    cash_left -= amount
        if due:
            self.last_rebalance = self.trade_seq
        # Guardrail insurance: at least 8 trades. Opening book plus 18-bar
        # rebalances clear it; if fills were rejected and the count is short
        # late in the window, add one small buy in the strongest symbol.
        if (
            not orders
            and self.trade_seq >= 55
            and self.filled_trades < 10
            and self.cash > self.min_notional * 4
        ):
            priced = [s for s in self.symbols if s in self.latest_close]
            if priced:
                best = max(priced, key=lambda s: (self.score(s), s))
                if current[best] < 0.20:
                    amount = min(self.cash * 0.02, 0.02 * self.equity)
                    if amount >= self.min_notional:
                        orders.append(self._order("buy", best, "notional_quote_units", amount))
        return orders[: self.max_orders]

    def on_batch(self, batch):
        self.apply_batch(batch)
        if int(batch["seq"]) < self.warmup:
            return []
        self.trade_seq += 1
        return self.decide()


def main():
    bot = None
    out = sys.stdout
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        msg = json.loads(line)
        kind = msg.get("type")
        if kind == "hello":
            bot = Bot(msg)
        elif kind == "batch" and bot is not None:
            orders = bot.on_batch(msg)
            reply = {"type": "reply", "seq": msg["seq"], "orders": orders}
            out.write(json.dumps(reply, separators=(",", ":")) + "\n")
            out.flush()
        elif kind == "done":
            return


if __name__ == "__main__":
    main()
