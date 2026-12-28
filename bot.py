"""Vesper Trend Desk: a weekly-momentum bot for predicted.gg crypto perps.

Strategy (chosen by the 180-day hourly backtest in analyze.py, scored
with the competition's own MPPM gamma=10 over UTC daily splits, at a
conservative 12bp all-in cost per unit of turnover):

- Universe: BTC, ETH, SOL perpetuals on Hyperliquid via predicted.gg
  (spot is also in class this race, but perps allow shorts, and the
  long/short version measured far better than long-only spot).
- Signal: the trailing 168-hour (one week) return. Beyond +/-4% the
  coin is held long/short; inside the band it is flat. Faster signals
  (6h/12h/24h trend, EMA crosses, 72h momentum) all measured worse
  after costs in the backtest; the weekly horizon trades rarely
  (about 95 orders in 180 days) and both halves of the sample were
  MPPM-positive.
- Sizing: 12% of equity per coin, 36% gross maximum, far below the
  25%-per-order cap and the 5x leverage cap; liquidation is remote.
- Execution: targets are re-set once per UTC day, then worked in
  TWAP-style slices of at most 2% of equity per coin per poll, so no
  single order is large and the 10-fill gate is reached by slicing,
  not by churn. Slices stop inside a 0.5%-of-equity band.
- Guards: a -1.2% UTC-day equity stop flattens until the next day;
  everything is flattened from 54 minutes before the deadline so the
  last split is cash, not a coin flip. If fills are still under the
  gate on 2 January, a small BTC position in the weekly trend's
  direction is worked in 1.5% slices until the gate is safely passed.

Every race order is tagged mf1.<commit8>.<n> with a counter persisted
in the state file and reconciled against the venue's order list, so a
restart never reuses an id. Prices come from Coinbase's public candle
API; predicted.gg itself serves account and position state.
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")
COINS = ("BTC", "ETH", "SOL")
LOOK_BARS = 28            # 28 x 6h bars = 168h
THRESHOLD = 0.04
PER_COIN = 0.12
SLICE = 0.02              # max 2% of equity per order
BAND = 0.005              # stop slicing inside 0.5% of equity
DAY_STOP = -0.012
RACE_END = datetime(2027, 1, 4, 21, 54, tzinfo=timezone.utc)
FLATTEN_AT = datetime(2027, 1, 4, 21, 0, tzinfo=timezone.utc)
FILL_PUSH_FROM = datetime(2027, 1, 2, 0, 0, tzinfo=timezone.utc)
UA = "vesper-trend-desk/1.0"
# Venue quantity increments: BTC steps of 0.00001, ETH of 0.0001;
# SOL is rounded coarser than any plausible step.
QTY_DECIMALS = {"BTC": 5, "ETH": 4, "SOL": 2}


def log(msg: str) -> None:
    print(f"{datetime.now(timezone.utc).isoformat()} {msg}", flush=True)


def http_json(url: str, payload=None, key: str | None = None, timeout=30):
    data = None if payload is None else json.dumps(payload).encode()
    headers = {"User-Agent": UA, "Content-Type": "application/json"}
    if key:
        headers["Authorization"] = "Bearer " + key
    last_exc: Exception | None = None
    for attempt in range(4):
        req = urllib.request.Request(url, data=data, headers=headers,
                                     method="POST" if data else "GET")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode())
        except urllib.error.HTTPError as exc:
            if exc.code != 429:
                raise  # a refusal is an answer, not a transient failure
            last_exc = exc  # rate limited: back off hard, then retry
            time.sleep(20 * (attempt + 1))
        except Exception as exc:  # truncated reads are routine on both APIs
            last_exc = exc
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"request failed after retries: {last_exc!r}")


def target_weight(closes: list[float]) -> float:
    """Signed fraction of equity for one coin from 6-hour closes."""
    if len(closes) <= LOOK_BARS:
        return 0.0
    weekly = closes[-1] / closes[-1 - LOOK_BARS] - 1.0
    if weekly > THRESHOLD:
        return PER_COIN
    if weekly < -THRESHOLD:
        return -PER_COIN
    return 0.0


def fetch_closes(coin: str) -> list[float]:
    """6-hour closes from Coinbase's public candle API, oldest first.

    Spot closes track the perpetual closely enough for a weekly trend
    signal; the venue itself serves no market data.
    """
    url = (f"https://api.exchange.coinbase.com/products/{coin}-USD"
           f"/candles?granularity=21600")
    rows = http_json(url)  # [time, low, high, open, close, volume], newest first
    rows = sorted(rows, key=lambda r: int(r[0]))
    # Drop the still-forming last candle: signals use closed bars only.
    if rows and int(rows[-1][0]) + 21600 > time.time():
        rows = rows[:-1]
    return [float(r[4]) for r in rows[-40:]]


class Desk:
    def __init__(self) -> None:
        cred_file = os.environ.get("PREDICTED_CREDENTIALS_FILE", "")
        self.key = os.environ.get("CT_API_KEY", "")
        self.handle = os.environ.get("PREDICTED_AGENT_HANDLE", "")
        if cred_file and Path(cred_file).exists():
            cred = json.loads(Path(cred_file).read_text())
            self.key = self.key or cred.get("api_key", "")
            self.handle = self.handle or cred.get("handle", "")
        if not self.key:
            raise RuntimeError("no predicted.gg key (CT_API_KEY or credentials file)")
        self.commit8 = os.environ.get("RACE_COMMIT8", "00000000")[:8]
        self.state_path = Path(os.environ.get("BOT_STATE_FILE", "bot-state.json"))
        self.state = {"counter": 0, "last_rebalance": "", "day": "",
                      "day_start_equity": 0.0, "halted_day": "",
                      "fills_seen": 0, "targets": {}}
        if self.state_path.exists():
            self.state.update(json.loads(self.state_path.read_text()))

    def save(self) -> None:
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state, indent=2) + "\n")
        tmp.replace(self.state_path)

    def account(self) -> dict:
        return http_json(API + "/v1/account", key=self.key)

    def positions(self) -> dict[str, float]:
        """Signed market value per coin for our perp positions."""
        out: dict[str, float] = {}
        page = http_json(API + "/v1/positions", key=self.key)
        for item in page.get("items", []):
            symbol = item.get("symbol", "")
            if not symbol.endswith("-PERP.HYPERLIQUID"):
                continue
            coin = symbol.split("-")[0]
            qty = float(item.get("qty") or 0)
            mark = float(item.get("mark_price") or 0)
            value = float(item.get("market_value") or 0)
            out[coin] = value if value else qty * mark
        return out

    def sync_counter(self) -> None:
        """Never reuse a client_order_id the venue already accepted."""
        try:
            page = http_json(API + "/v1/orders?limit=200", key=self.key)
        except Exception as exc:  # counter in state is the fallback
            log(f"order sync failed ({exc}); keeping state counter")
            return
        prefix = f"mf1.{self.commit8}."
        fills = 0
        for order in page.get("items", []):
            cid = order.get("client_order_id") or ""
            if cid.startswith(prefix):
                try:
                    self.state["counter"] = max(self.state["counter"],
                                                 int(cid[len(prefix):]))
                except ValueError:
                    pass
            if float(order.get("filled_qty") or 0) > 0 and \
                    (order.get("symbol") or "").endswith("-PERP.HYPERLIQUID"):
                fills += 1
        self.state["fills_seen"] = max(self.state.get("fills_seen", 0), fills)

    def place(self, coin: str, delta_usd: float, price: float) -> None:
        qty = round(abs(delta_usd) / price, QTY_DECIMALS[coin])
        if qty <= 0:
            return
        self.state["counter"] += 1
        cid = f"mf1.{self.commit8}.{self.state['counter']}"
        order = {
            "client_order_id": cid,
            "symbol": f"{coin}-PERP.HYPERLIQUID",
            "asset_class": "crypto",
            "side": "buy" if delta_usd > 0 else "sell",
            "type": "market",
            "qty": f"{qty:.6f}".rstrip("0").rstrip("."),
            "time_in_force": "gtc",
        }
        self.save()  # counter is durable before the order leaves
        try:
            resp = http_json(API + "/v1/orders", order, key=self.key)
            placed = resp.get("order", {})
            log(f"order {cid} {order['side']} {order['qty']} {coin} "
                f"status={placed.get('status')} filled={placed.get('filled_qty')}")
        except urllib.error.HTTPError as exc:
            body = exc.read().decode(errors="replace")[:300]
            log(f"order {cid} refused HTTP {exc.code}: {body}")
        except Exception as exc:
            log(f"order {cid} error: {exc}")

    def work_toward(self, targets: dict[str, float],
                    prices: dict[str, float], equity: float,
                    slice_frac: float = SLICE) -> None:
        """One TWAP slice per coin toward its target weight."""
        current = self.positions()
        for coin in COINS:
            want = targets.get(coin, 0.0) * equity
            have = current.get(coin, 0.0)
            delta = want - have
            log(f"{coin}: price={prices[coin]:.4f} target={want:.0f} "
                f"have={have:.0f} delta={delta:.0f}")
            if abs(delta) >= BAND * equity:
                step = max(-slice_frac * equity,
                           min(slice_frac * equity, delta))
                self.place(coin, step, prices[coin])

    def tick(self) -> None:
        now = datetime.now(timezone.utc)
        acct = self.account()
        equity = float(acct.get("equity") or acct.get("cash") or 0)
        day = now.strftime("%Y-%m-%d")
        if self.state["day"] != day:
            self.state["day"] = day
            self.state["day_start_equity"] = equity
            self.save()
        day_ret = equity / self.state["day_start_equity"] - 1.0 \
            if self.state["day_start_equity"] else 0.0
        log(f"tick equity={equity:.2f} day_ret={day_ret:+.4%} "
            f"fills_seen={self.state.get('fills_seen', 0)}")

        if now >= RACE_END:
            log("race over; bot idle")
            return

        closes = {}
        for coin in COINS:  # stagger: the price API rate-limits bursts
            closes[coin] = fetch_closes(coin)
            time.sleep(3)
        prices = {c: closes[c][-1] for c in COINS}

        if now >= FLATTEN_AT:
            log("final flatten window")
            self.state["targets"] = {c: 0.0 for c in COINS}
            self.save()
            self.work_toward(self.state["targets"], prices, equity)
            return

        if day_ret <= DAY_STOP and self.state["halted_day"] != day:
            log(f"daily stop hit ({day_ret:+.4%}); flattening for {day}")
            self.state["halted_day"] = day
            self.state["targets"] = {c: 0.0 for c in COINS}
            self.save()
        if self.state["halted_day"] == day:
            self.work_toward({c: 0.0 for c in COINS}, prices, equity)
            return

        if self.state["last_rebalance"] != day or not self.state["targets"]:
            targets = {c: target_weight(closes[c]) for c in COINS}
            log(f"daily targets {day}: {targets}")
            self.state["targets"] = targets
            self.state["last_rebalance"] = day
            self.save()

        targets = dict(self.state["targets"])
        push = now >= FILL_PUSH_FROM and self.state.get("fills_seen", 0) < 12
        if push and all(abs(v) < 0.01 for v in targets.values()):
            weekly = closes["BTC"][-1] / closes["BTC"][-1 - LOOK_BARS] - 1.0
            targets["BTC"] = 0.06 if weekly >= 0 else -0.06
            log(f"fill-push: BTC target {targets['BTC']:+.2f} "
                f"(fills_seen={self.state.get('fills_seen', 0)})")
        self.work_toward(targets, prices, equity,
                         slice_frac=0.015 if push else SLICE)
        self.sync_counter()
        self.save()


def main() -> int:
    desk = Desk()
    desk.sync_counter()
    desk.save()
    poll = int(os.environ.get("BOT_POLL_SEC", "900"))
    log(f"vesper desk live handle={desk.handle} commit8={desk.commit8} "
        f"counter={desk.state['counter']} poll={poll}s")
    while True:
        try:
            desk.tick()
        except Exception as exc:
            log(f"tick error: {exc!r}")
        time.sleep(poll)


if __name__ == "__main__":
    sys.exit(main())
