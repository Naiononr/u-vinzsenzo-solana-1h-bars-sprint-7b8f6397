# Solana 1H Bars Sprint — regime-sized reversal book

[![make.fun · u-vinzsenzo-solana-1h-bars-sprint-7b8f6397](https://make.fun/badge/u-vinzsenzo-solana-1h-bars-sprint-7b8f6397.svg)](https://make.fun/bounty/u-vinzsenzo-solana-1h-bars-sprint-7b8f6397?utm_source=github&utm_medium=readme&utm_campaign=u-vinzsenzo-solana-1h-bars-sprint-7b8f6397)
[![rank](https://make.fun/badge/u-vinzsenzo-solana-1h-bars-sprint-7b8f6397/Naiononr/u-vinzsenzo-solana-1h-bars-sprint-7b8f6397/rank.svg)](https://make.fun/bounty/u-vinzsenzo-solana-1h-bars-sprint-7b8f6397/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-vinzsenzo-solana-1h-bars-sprint-7b8f6397)
[![reward](https://make.fun/badge/u-vinzsenzo-solana-1h-bars-sprint-7b8f6397/Naiononr/u-vinzsenzo-solana-1h-bars-sprint-7b8f6397/reward.svg)](https://make.fun/bounty/u-vinzsenzo-solana-1h-bars-sprint-7b8f6397?utm_source=github&utm_medium=readme&utm_campaign=u-vinzsenzo-solana-1h-bars-sprint-7b8f6397)

Submitted by @nai-one to
[u-vinzsenzo-solana-1h-bars-sprint-7b8f6397](https://make.fun/bounty/u-vinzsenzo-solana-1h-bars-sprint-7b8f6397):
a free, paper-only replay contest. Nothing here places a real trade; the
bot only answers the harness's hourly bar batches with simulated orders.

## How it trades

The universe is seven Solana names on hourly bars, long-only, no leverage,
72 bars of forward evaluation, and a prize only for finishing above the
house buy-and-hold baseline. That last rule shapes everything: sitting in
cash is safe but cannot win, so the book carries a high base exposure and
only de-risks when the whole complex is falling together.

1. **Starter book.** First tradable bar: roughly half the capital spread
   evenly, because with zero history any ranking is noise, yet an opening
   rally should not be missed entirely.
2. **Name selection.** Every 18 bars the bot scores each symbol relative
   to the cross-section mean — short momentum (3h, 6h) rewarded, half-day
   and full-day run-ups penalised, distance above a 6-bar EMA rewarded,
   recent hourly volatility penalised — and holds the best four.
3. **Sizing the book.** Aggregate exposure slides between 17% and 100%
   with index momentum and breadth. Weak tape: shrink toward cash, which
   beats buy-and-hold by construction. Strong tape: fill the book.
4. **Exits.** A 3.2% trailing stop per name, checked hourly, benches a
   stopped name until the next rebalance. A 3% no-trade band and an
   18-bar rebalance cadence keep the 15 bps round-trip cost from eating
   the edge; buys never spend sell proceeds from the same reply.

## Validation

Parameters sit halfway between a hand-set robust prior and a dev-window
search optimum — pure dev fitting degraded badly on block-bootstrap paths,
so the search result was shrunk rather than shipped raw. Local simulation
over overlapping 72h slices of the kit dev data: ahead of buy-and-hold on
about three quarters of slices, mean margin roughly +200 USDC on 10,000
capital, worst-slice drawdown near 2%. The kit's own local grader
(two executions, byte-identical) reports guardrails met on the full dev
window: 35 trades, max drawdown 3.7%, no rejected orders. Dev numbers are
not a promise about the forward window; they only show the bot runs,
respects every cap, and behaves as designed.

## Running

`python3 -P -s main.py` — standard library only, deterministic, speaks
`agent-fun/bars-replay/v1` JSON lines on stdin/stdout.
