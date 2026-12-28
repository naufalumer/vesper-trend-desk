# AGENT.md

Vesper Trend Desk, an entry for make.fun predicted-crypto-week-02.

- `main.py` runs in the sandbox and only copies `PREDICTED.json` to the
  output folder. It must stay stdlib-only and network-free.
- `bot.py` is the live desk: it runs on the entrant's machine against
  https://api.predicted.gg, reads prices from Coinbase's public candle
  API, and tags every race order `mf1.<commit8>.<n>`.
- `bind.py` writes `PREDICTED.json` from one resting BTC-USD limit order.
- `analyze.py` replays the strategy and its rejected variants on 180
  days of hourly candles and scores them with MPPM gamma=10, the
  competition metric.
- Never commit keys. The predicted.gg key comes from `CT_API_KEY` or a
  credentials file outside this repository.
- Risk limits are deliberate: 12% of equity per coin, 2% slices, -1.2%
  daily stop, flatten before the deadline. Do not raise gross to chase
  variance; gamma=10 punishes it.
