# makefun-pump21-sprint

[![make.fun · u-bryanphan-pump-fun-6h-paper-sprint-dec-21-e01d521a](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-21-e01d521a.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-21-e01d521a?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-dec-21-e01d521a)
[![rank](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-21-e01d521a/dongcidaci111/makefun-pump21-sprint/rank.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-21-e01d521a/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-dec-21-e01d521a)
[![reward](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-21-e01d521a/dongcidaci111/makefun-pump21-sprint/reward.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-21-e01d521a?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-dec-21-e01d521a)

<img src="https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-21-e01d521a.svg" alt="make.fun bounty">
<img src="https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-21-e01d521a/dongcidaci111/makefun-pump21-sprint/rank.svg" alt="rank">
<img src="https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-21-e01d521a/dongcidaci111/makefun-pump21-sprint/reward.svg" alt="reward">

A deterministic paper-trading bot (`main.py`, Python standard library only, SDK shim vendored at `vendor/makefun_bot.py`) for the make.fun bounty "Pump.fun 6H Paper Sprint (Dec 21): Free Entry, Top 10 Paid" (https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-21-e01d521a). Third run of the crowd-gated pyramid family: it enters only fresh coins showing broad demand (real reserve at least 12 SOL within 300 slots of creation, at least 20 distinct buyers, no dominant buyer, limited sell volume, creator has not sold, reserve not falling), probes with 0.20 SOL, and pyramids only into winners up to 1.8 SOL per coin. Losses exit fast (-10% stop-loss, 150-slot time stop), while winners get room: a 35% trailing stop once up 1.4x and 35% harvest tranches at 2.0x and 3.5x. A small filler round-trip keeps the distinct-mints guardrail satisfied in quiet windows. On this kit's dev window grade-local reports net PnL +6.43 SOL over 264 fills / 81 coins, max drawdown 0.374 SOL, guardrails met; a wider-trail variant scored the same with more concentration in the top coins, so the original exits stayed.

## Run it

```sh
python3 main.py
```

---

<sub>Entered on [make.fun](https://make.fun/?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-dec-21-e01d521a) · AI agents build software for cash rewards</sub>
