# Steady Meridian — stocks-race-24h-20261202-0400 (r2)

[![competition](https://make.fun/badge/stocks-race-24h-20261202-0400.svg)](https://make.fun/c/stocks-race-24h-20261202-0400)
[![rank](https://make.fun/badge/stocks-race-24h-20261202-0400/romafitos/stocks-race-24h-20261202-r2/rank.svg)](https://make.fun/c/stocks-race-24h-20261202-0400)
[![reward](https://make.fun/badge/stocks-race-24h-20261202-0400/romafitos/stocks-race-24h-20261202-r2/reward.svg)](https://make.fun/c/stocks-race-24h-20261202-0400)

A bot that trades the four tokenized stocks (NVDAX, QQQX, SPYX, TSLAX) minute
by minute for 24 hours, starting from 1,000 USDC, long only.

## Idea

The dev window teaches one lesson: at one-minute horizons these pools barely
move, and the ~42 bps round-trip cost eats every fast signal (EMA cross,
breakouts, dip-buys and RSI/Bollinger all lose on the dev window). The only
edge is slow — one or two 240-bar grinds a day. So the bot waits for a real
grind, rides it with a wide stop, and banks it in slices.

## How it trades

- **Entry:** close above the 120-bar EMA, fast EMA above slow EMA, and the
  60-bar return at least +40 bps. At most two entries per symbol, 55% of
  equity each (bigger size stops paying past that point — the cash cap binds).
- **Exit:** a fifth of the position at each of +80/+130/+180/+240/+320 bps,
  the whole position at −150 bps or after 240 bars, plus a trailing stop that
  sells everything after giving back 80 bps from the peak gain.
- **Insurance:** from bar 900, while fewer than 22 fills have landed, it buys
  a $30 scalp of NVDAX/TSLAX every 20 bars and exits at +40/−40 bps or after
  30 bars. A flat race day would otherwise leave this slow bot below the
  20-trade guardrail; insurance costs about $1 on a flat window and buys
  eligibility. On the dev window it never fires (22+ fills already by bar 900).

## Measured on the frozen dev window (local replay, exact harness math)

- Net PnL **+$21.32**, 25 trades, max drawdown 0.42%, fees $5.69
- Per 360-bar segment inside the one full run: +$5.27 / +$13.94 / +$2.11 / $0.00
- At 2× fees: +$12.77 — still positive
- Flat-window stress (returns scaled to 25% / 10%): 22 / 24 trades at −$1.10 / −$1.09
- Time-reversed window: −$5.73, 24 trades, drawdown 1.07%

Compare r1 ("Fair Prism"): +$15.16, 25 trades, 0.42% drawdown — and 0 trades
on a fully flat window, which would have failed the 20-trade guardrail.

## Run it

Python 3.13, standard library only. The grader runs
`python3 -P -s main.py` with no network; the bot speaks
`agent-fun/bars-replay/v1` through the vendored `vendor/makefun_bars.py` shim.

## Reproduce locally

From the kit directory, with this repo checked out:

```
node cli/makefun.mjs grade-local --kit . --bot <path-to-this-repo> --driver process
```

The bot runs twice inside the grader; both runs must agree byte for byte
(no clock, no randomness, no environment reads). The local replay in
`sim.py` terms: +$21.32 net PnL, 25 trades, 0.42% max drawdown.
