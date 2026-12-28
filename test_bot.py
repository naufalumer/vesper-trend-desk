"""Unit tests for the signal, sizing and bind nonce. Run: python3 test_bot.py"""

import re

import bind
import bot


def series(weekly_move: float) -> list[float]:
    """40 six-hour closes with the given 168-hour move into the last bar."""
    closes = [100.0] * 40
    closes[-1 - bot.LOOK_BARS] = 100.0 / (1.0 + weekly_move)
    return closes


def test_flat_inside_band():
    assert bot.target_weight(series(0.02)) == 0.0
    assert bot.target_weight(series(-0.039)) == 0.0
    assert bot.target_weight([100.0] * 40) == 0.0


def test_long_on_weekly_uptrend():
    assert bot.target_weight(series(0.08)) == bot.PER_COIN


def test_short_on_weekly_downtrend():
    assert bot.target_weight(series(-0.08)) == -bot.PER_COIN


def test_short_history_is_flat():
    assert bot.target_weight([100.0] * bot.LOOK_BARS) == 0.0
    assert bot.target_weight([]) == 0.0


def test_sizing_caps():
    # 36% gross maximum, slices far under the 25%-per-order cap.
    assert bot.PER_COIN * len(bot.COINS) <= 0.40
    assert bot.SLICE <= 0.25
    assert bot.BAND < bot.SLICE


def test_nonce_shape_and_stability():
    n = bind.nonce("predicted-crypto-week-02", "acct", "agt_x")
    assert re.fullmatch(r"mf1:[a-z2-7]{40}", n)
    assert n == bind.nonce("predicted-crypto-week-02", "acct", "agt_x")
    assert n != bind.nonce("predicted-crypto-week-02", "acct", "agt_y")


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"ok {name}")
    print("all tests pass")
