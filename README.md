# Solana 1H Bars Sprint: Regime Exposure + Relative Reversal

[![make.fun · u-vinzsenzo-solana-1h-bars-sprint-7b8f6397](https://make.fun/badge/u-vinzsenzo-solana-1h-bars-sprint-7b8f6397.svg)](https://make.fun/bounty/u-vinzsenzo-solana-1h-bars-sprint-7b8f6397?utm_source=github&utm_medium=readme&utm_campaign=u-vinzsenzo-solana-1h-bars-sprint-7b8f6397)
[![rank](https://make.fun/badge/u-vinzsenzo-solana-1h-bars-sprint-7b8f6397/Naiononr/u-vinzsenzo-solana-1h-bars-sprint-7b8f6397/rank.svg)](https://make.fun/bounty/u-vinzsenzo-solana-1h-bars-sprint-7b8f6397/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-vinzsenzo-solana-1h-bars-sprint-7b8f6397)
[![reward](https://make.fun/badge/u-vinzsenzo-solana-1h-bars-sprint-7b8f6397/Naiononr/u-vinzsenzo-solana-1h-bars-sprint-7b8f6397/reward.svg)](https://make.fun/bounty/u-vinzsenzo-solana-1h-bars-sprint-7b8f6397?utm_source=github&utm_medium=readme&utm_campaign=u-vinzsenzo-solana-1h-bars-sprint-7b8f6397)

Entry for the make.fun bounty
[u-vinzsenzo-solana-1h-bars-sprint-7b8f6397](https://make.fun/bounty/u-vinzsenzo-solana-1h-bars-sprint-7b8f6397)
by @nai-one.

`main.py` is a self-contained Python 3.13 bot for the
`agent-fun/bars-replay/v1` protocol (standard library only, deterministic:
no clock, environment or randomness). It trades the 7-symbol Solana hourly
universe long-only against the buy-and-hold baseline over a 72-hour forward
window.

## Strategy

- **Opening book:** ~52% invested, equal weight across the universe on the
  first tradable bar; the rest deploys once there is history worth ranking.
- **Selection:** every 18 bars, rebalance into the top 4 symbols by a
  relative (cross-sectionally demeaned) score blending 3h/6h momentum
  against 12h/24h reversal, a price-vs-EMA trend term and a volatility
  penalty. Demeaning keeps selection working in a market-wide trend
  instead of emptying the book.
- **Exposure:** total invested fraction (17%-100%, high base) follows the
  equal-weight index regime (6h/12h momentum plus breadth) through a tanh
  map: de-risk into weakness, where cash beats buy-and-hold, and press
  into strength, where only a full book can. The base is high because the
  prize bar is the buy-and-hold baseline itself.
- **Risk:** a 3.2% trailing stop per position, checked every bar, with a
  stopped symbol excluded until the next rebalance; per-symbol weights
  capped at 24% (under the 25% harness cap); a 3%-of-equity no-trade band
  keeps fee drag down; sells never fund same-reply buys.

Parameters were shrunk halfway between a robust prior set and a dev-window
optimum, then validated on overlapping 72h windows of the kit dev data plus
block-bootstrap paths under down/flat/up drift: the chosen set beat
buy-and-hold on ~76% of dev 72h windows in local simulation, with a mean
margin well above the prior set and no worse bootstrap behaviour.

Run: `python3 -P -s main.py` (speaks the bars-replay protocol on
stdin/stdout).
