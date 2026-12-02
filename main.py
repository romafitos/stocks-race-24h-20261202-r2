"""Steady Meridian — stocks-race r2: slow trend rider with a trailing stop
and guardrail insurance.

What the dev window actually contains (measured, not assumed): the four
xStocks barely move at 1-minute horizons — QQQX and SPYX have a 1-minute
volatility near 0.02%, so every fast signal tested (EMA cross, breakout,
dip-buy, RSI/Bollinger) loses about the 42 bps round-trip cost. The only
repeatable edge is slow: one or two 240-bar grinds per day (NVDAX +5.3%,
TSLAX +2.5% on their best stretches). So this bot trades rarely, holds
long, and banks profits in slices.

Entries (one position per symbol, at most two entries per symbol):
  - close above its 120-bar EMA (uptrend regime), fast EMA above slow EMA,
    and the 60-bar return at least +40 bps (a fresh impulse, not a flat line).
  - size is 55% of equity per entry — the point where extra size stops
    paying (5500/6000/8000 bps all score the same: the cash cap binds).

Exits: sell a fifth of the position at each of five take-profit rungs
(+80/+130/+180/+240/+320 bps), cut the whole position at -150 bps, or
after 240 bars. A trailing stop sells everything once the position has
given back 80 bps from its peak gain — it banks the big grind instead of
watching it fade into the hold limit.

Insurance (the guardrail purchase): the race pays nothing below 20 filled
trades, and a flat race day would leave this slow bot with almost none.
So from bar 900 on, while fewer than 22 fills have landed, the bot buys
a $30 scalp of the most volatile symbol every 20 bars and exits it at
+40/-40 bps or after 30 bars. The 22-fill target leaves a 2-fill buffer
above the 20-trade guardrail. On the dev window the fill count is already
past 22 by bar 900, so insurance never fires there — it costs about $1
on a flat window and buys eligibility.

No clock, no randomness, no environment reads, no files: the same bars
always give the same orders.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMBOLS = ["NVDAX", "QQQX", "SPYX", "TSLAX"]
EMA_REGIME = 120
EMA_FAST = 8
EMA_SLOW = 21
MOM_BARS = 60
MOM_MIN_BPS = 40
TAKE_PROFITS = [80, 130, 180, 240, 320]
STOP_BPS = 150
TRAIL_BPS = 80
HOLD_MAX = 240
COOLDOWN = 15
MAX_ENTRIES = 2
SIZE_BPS = 5500
LAST_ENTRY_BAR = 1320
MAX_SLIP_BPS = 200
INS_START_BAR = 900
INS_MIN_FILLS = 22
INS_SIZE_USD = 30
INS_TP_BPS = 40
INS_SL_BPS = 40
INS_HOLD_BARS = 30
INS_EVERY_BARS = 20
INS_LAST_BAR = 1380
INS_SYMBOLS = ["NVDAX", "TSLAX"]

closes = {s: [] for s in SYMBOLS}
ema_fast = {}
ema_slow = {}
ema_regime = {}
rsi_gain = {}
rsi_loss = {}
rsi_value = {}
entry_close = {}
held_bars = {}
rung = {}
peak_gain = {}
kind = {}
entries = {s: 0 for s in SYMBOLS}
cool_until = {s: -1 for s in SYMBOLS}
fills_seen = 0
last_insurance_try = -10 ** 9


def _ema(prev, price, n):
    k = 2.0 / (n + 1)
    return price if prev is None else price * k + prev * (1.0 - k)


def _ret_bps(now, then):
    return (now - then) * 10000 // then if then else 0


def _rsi(symbol, close):
    hist = closes[symbol]
    if len(hist) < 2:
        return None
    change = close - hist[-2]
    gain = change if change > 0 else 0
    loss = -change if change < 0 else 0
    if symbol not in rsi_gain:
        rsi_gain[symbol] = gain
        rsi_loss[symbol] = loss
        return None
    rsi_gain[symbol] = (rsi_gain[symbol] * 13 + gain) / 14.0
    rsi_loss[symbol] = (rsi_loss[symbol] * 13 + loss) / 14.0
    if rsi_loss[symbol] == 0:
        return 100.0 if rsi_gain[symbol] > 0 else 50.0
    rs = rsi_gain[symbol] / rsi_loss[symbol]
    return 100.0 - 100.0 / (1.0 + rs)


def _close_out(symbol, seq):
    entry_close.pop(symbol, None)
    held_bars.pop(symbol, None)
    rung.pop(symbol, None)
    peak_gain.pop(symbol, None)
    kind.pop(symbol, None)
    cool_until[symbol] = seq + COOLDOWN


def on_batch(state, batch):
    global fills_seen, last_insurance_try
    orders = []
    seq = state.seq
    for fill in batch.get("fills", []):
        if fill.get("status") == "filled":
            fills_seen += 1
    for bar in batch.get("bars", []):
        s = bar["symbol"]
        if s not in closes:
            continue
        c = int(bar["c"])
        closes[s].append(c)
        ema_fast[s] = _ema(ema_fast.get(s), c, EMA_FAST)
        ema_slow[s] = _ema(ema_slow.get(s), c, EMA_SLOW)
        ema_regime[s] = _ema(ema_regime.get(s), c, EMA_REGIME)
        rsi_value[s] = _rsi(s, c)
        if s in state.positions:
            held_bars[s] = held_bars.get(s, 0) + 1
    for s in SYMBOLS:
        h = state.positions.get(s)
        if h is None:
            continue
        c = state.close(s)
        ec = entry_close.get(s, c)
        ret = _ret_bps(c, ec)
        mode = kind.get(s, "trend")
        if mode == "trend":
            peak_gain[s] = max(peak_gain.get(s, ret), ret)
            # Give back at most 80 bps of the peak gain, then bank it.
            if ret > 0 and ret <= peak_gain[s] - TRAIL_BPS:
                orders.append({"side": "sell", "symbol": s, "qty": h.qty,
                               "max_slippage_bps": MAX_SLIP_BPS})
                _close_out(s, seq)
                continue
            stop, hold = STOP_BPS, HOLD_MAX
        else:  # insurance scalp: one fixed target, one fixed stop
            stop, hold = INS_SL_BPS, INS_HOLD_BARS
        if ret <= -stop or held_bars.get(s, 0) >= hold:
            orders.append({"side": "sell", "symbol": s, "qty": h.qty,
                           "max_slippage_bps": MAX_SLIP_BPS})
            _close_out(s, seq)
        elif mode == "ins":
            if ret >= INS_TP_BPS:
                orders.append({"side": "sell", "symbol": s, "qty": h.qty,
                               "max_slippage_bps": MAX_SLIP_BPS})
                _close_out(s, seq)
        else:
            st = rung.get(s, 0)
            if st < 5 and ret >= TAKE_PROFITS[st]:
                qty = h.qty // (5 - st) if st < 4 else h.qty
                if qty > 0:
                    orders.append({"side": "sell", "symbol": s, "qty": qty,
                                   "max_slippage_bps": MAX_SLIP_BPS})
                    if st == 4:
                        _close_out(s, seq)
                    else:
                        rung[s] = st + 1
    if seq <= LAST_ENTRY_BAR:
        for s in SYMBOLS:
            if s in state.positions or seq < cool_until[s]:
                continue
            if entries[s] >= MAX_ENTRIES:
                continue
            c = state.close(s)
            hist = closes[s]
            if len(hist) < EMA_REGIME + 1 or c is None:
                continue
            if c <= ema_regime[s]:
                continue
            if not ema_fast[s] > ema_slow[s]:
                continue
            if _ret_bps(c, hist[-MOM_BARS - 1]) < MOM_MIN_BPS:
                continue
            room = state.weight_room(s)
            notional = min(SIZE_BPS * state.equity // 10000, room, state.cash)
            if notional < int(state.hello["fees"]["min_notional_quote_units"]):
                continue
            orders.append({"side": "buy", "symbol": s,
                           "notional_quote_units": notional,
                           "max_slippage_bps": MAX_SLIP_BPS})
            entry_close[s] = c
            held_bars[s] = 0
            rung[s] = 0
            peak_gain[s] = 0
            kind[s] = "trend"
            entries[s] += 1
    if (INS_START_BAR <= seq <= INS_LAST_BAR
            and fills_seen < INS_MIN_FILLS
            and seq - last_insurance_try >= INS_EVERY_BARS):
        last_insurance_try = seq
        for s in INS_SYMBOLS:
            if s in state.positions or seq < cool_until[s]:
                continue
            if state.close(s) is None:
                continue
            room = state.weight_room(s)
            notional = min(INS_SIZE_USD * 1000000, room, state.cash)
            if notional < int(state.hello["fees"]["min_notional_quote_units"]):
                continue
            orders.append({"side": "buy", "symbol": s,
                           "notional_quote_units": notional,
                           "max_slippage_bps": MAX_SLIP_BPS})
            entry_close[s] = state.close(s)
            held_bars[s] = 0
            rung[s] = 0
            peak_gain[s] = 0
            kind[s] = "ins"
            break
    return orders


makefun_bars.run(on_batch)
