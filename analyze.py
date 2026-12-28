"""Backtest the desk's rule on Hyperliquid hourly candles.

Downloads 180 days of BTC/ETH/SOL hourly closes from Hyperliquid's
public API and replays candidate rules at a conservative 12bp all-in
cost per unit of turnover (the venue's taker fee is about 10bp of
notional; the rest is slippage headroom). Each rule is scored on UTC
daily splits with the competition metric: annualized MPPM at
gamma=10. Cash par is 0; a paid place needs MPPM above 0.

Measured 29 Dec 2026 on the trailing 180 days, the shipped rule
(168h return beyond +/-4% -> +/-12% of equity per coin, targets reset
daily) measured total +12.6%, MPPM(gamma=10) +0.189, daily vol 0.69%,
max drawdown 4.6%, about 95 orders, MPPM-positive in 12 of 23
non-overlapping 7-day windows, and positive in both halves of the
sample (+0.116 / +0.263). Faster rules measured worse after costs:
12h trend MPPM -0.071, 72h momentum -0.182, EMA 12/48 -0.113,
long-only weekly momentum +0.009. A +/-5% threshold measured slightly
better (+0.227) but trades so rarely that a one-week race can sit
flat; +/-4% is the shipped compromise. Regime-dependent, not a
promise: 11 of 23 weeks were still MPPM-negative.
"""

from __future__ import annotations

import json
import math
import statistics
import time
import urllib.request

COINS = ("BTC", "ETH", "SOL")
COST = 0.0012


def closes(coin: str) -> dict[int, float]:
    now_ms = int(time.time() * 1000)
    body = {"type": "candleSnapshot",
            "req": {"coin": coin, "interval": "1h",
                    "startTime": now_ms - 180 * 86400 * 1000,
                    "endTime": now_ms}}
    req = urllib.request.Request(
        "https://api.hyperliquid.xyz/info", data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json",
                 "User-Agent": "vesper-trend-desk/1.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        rows = json.loads(resp.read().decode())
    return {int(r["t"]): float(r["c"]) for r in rows}


def mppm(daily: list[float], gamma: float = 10.0) -> float:
    return (365.0 / (1.0 - gamma)) * math.log(
        sum((1.0 + r) ** (1.0 - gamma) for r in daily) / len(daily))


def run(price, ts, look, thr, per, reb, long_only=False):
    weight = {c: 0.0 for c in COINS}
    daily: dict[int, float] = {}
    orders = 0
    for i in range(400, len(ts) - 1):
        cost = 0.0
        if i % reb == 0:
            for c in COINS:
                r = price[c][i] / price[c][i - look] - 1.0
                sign = 1 if r > thr else (-1 if r < -thr else 0)
                if long_only and sign < 0:
                    sign = 0
                target = sign * per
                if abs(target - weight[c]) >= 0.04:
                    cost += abs(target - weight[c]) * COST
                    weight[c] = target
                    orders += 1
        ret = sum(weight[c] * (price[c][i + 1] / price[c][i] - 1.0)
                  for c in COINS) - cost
        day = ts[i] // 86400000
        daily[day] = daily.get(day, 1.0) * (1.0 + ret)
    rets = [v - 1.0 for v in daily.values()]
    weeks = [mppm(rets[i:i + 7]) for i in range(0, len(rets) - 6, 7)]
    peak, drawdown, equity = 1.0, 0.0, 1.0
    for r in rets:
        equity *= 1.0 + r
        peak = max(peak, equity)
        drawdown = max(drawdown, 1.0 - equity / peak)
    half = len(rets) // 2
    return (f"total={math.prod(1 + r for r in rets) - 1:+.2%} "
            f"mppm10={mppm(rets):+.3f} daily_vol={statistics.pstdev(rets):.2%} "
            f"max_dd={drawdown:.2%} orders={orders} "
            f"pos_weeks={sum(1 for w in weeks if w > 0)}/{len(weeks)} "
            f"halves={mppm(rets[:half]):+.3f}/{mppm(rets[half:]):+.3f}")


def main() -> None:
    series = {c: closes(c) for c in COINS}
    ts = sorted(set.intersection(*[set(s) for s in series.values()]))
    price = {c: [series[c][t] for t in ts] for c in COINS}
    print(f"bars={len(ts)} days={len(ts) / 24:.0f} cost={COST:.2%}")
    print("shipped 168h +/-4% 12%/coin daily:", run(price, ts, 168, 0.04, 0.12, 24))
    print("variant 168h +/-5% 12%/coin daily:", run(price, ts, 168, 0.05, 0.12, 24))
    print("variant 168h +/-3% 12%/coin daily:", run(price, ts, 168, 0.03, 0.12, 24))
    print("variant 168h long-only (spot):    ", run(price, ts, 168, 0.04, 0.12, 24, True))
    print("variant 72h +/-2% 12%/coin daily: ", run(price, ts, 72, 0.02, 0.12, 24))
    print("variant 12h +/-1% 12%/coin 12h:   ", run(price, ts, 12, 0.01, 0.12, 12))


if __name__ == "__main__":
    main()
