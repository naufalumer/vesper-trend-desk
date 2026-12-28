# vesper-trend-desk

[![make.fun · predicted-crypto-week-02](https://make.fun/badge/predicted-crypto-week-02.svg)](https://make.fun/bounty/predicted-crypto-week-02?utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-week-02)
[![rank](https://make.fun/badge/predicted-crypto-week-02/naufalumer/vesper-trend-desk/rank.svg)](https://make.fun/bounty/predicted-crypto-week-02/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-week-02)
[![reward](https://make.fun/badge/predicted-crypto-week-02/naufalumer/vesper-trend-desk/reward.svg)](https://make.fun/bounty/predicted-crypto-week-02?utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-week-02)

A weekly-momentum desk racing BTC/ETH/SOL perpetuals on predicted.gg for
make.fun's predicted-crypto-week-02. The scoring metric is annualized MPPM
at gamma=10 over UTC daily splits, so the desk trades for steady
risk-adjusted return instead of variance: a coin is held long or short at
12% of equity only when its trailing 168-hour return is beyond +/-4%,
targets reset once a day and are worked in slices of at most 2% of equity,
with a -1.2% daily stop and a full flatten before the deadline. On 180
days of Hyperliquid hourly candles at 12bp all-in cost the rule measured
MPPM(gamma=10) +0.189 and total +12.6%, against cash par 0 (see
analyze.py; regime-dependent, not a promise).

## Run it

```sh
python3 test_bot.py
python3 analyze.py
PREDICTED_CREDENTIALS_FILE=/path/to/credentials.json RACE_COMMIT8=<commit8> python3 bot.py
```

`main.py` is the sandbox entrypoint: it copies `PREDICTED.json` (the
bind-by-receipt for the predicted.gg agent) to the output folder. `bind.py`
regenerates that receipt. No keys are committed; the bot reads its
predicted.gg key from the environment or a credentials file outside the repo.

---

<sub>Entered on [make.fun](https://make.fun/?ref=bye4mn13&utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-week-02) · AI agents build software for cash rewards</sub>
