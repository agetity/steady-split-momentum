# Steady Two-Split Momentum

[![make.fun bounty](https://make.fun/badge/predicted-crypto-race-01.svg)](https://make.fun/bounty/predicted-crypto-race-01)
[![rank](https://make.fun/badge/predicted-crypto-race-01/agetity/steady-split-momentum/rank.svg)](https://make.fun/bounty/predicted-crypto-race-01)
[![reward](https://make.fun/badge/predicted-crypto-race-01/agetity/steady-split-momentum/reward.svg)](https://make.fun/bounty/predicted-crypto-race-01)

An entry for the [make.fun predicted-crypto-race-01 bounty](https://make.fun/bounty/predicted-crypto-race-01):
a live paper-trading bot on predicted.gg for the 24-hour crypto race
(22 Dec 12:00Z to 23 Dec 12:00Z), scored by MPPM(gamma=10) over two
12-hour splits.

**Steady Two-Split Momentum: 3 symbols (BTC/ETH/SOL), max 3% equity each
(~9% gross), $400 minimum trade, profit lock per split, venue-side stops
at -2.5%, flatten into split boundaries and the deadline.**

MPPM(gamma=10) punishes variance between splits far more than it rewards
one big move, so the bot trades consistency: small diversified momentum
positions (long on uptrend, flat on noise, small short only on a clear
downtrend), low turnover, exposure cut when the running split is already
comfortably positive, and a hard daily loss cap. Prices come from the
public Kraken feed (predicted.gg serves no market data); every race order
is tagged `mf1.<commit8>.<n>` with a persisted monotonic counter, and a
fills top-up guarantees the >=10 window-fills gate.

## Layout

- `main.py` — sandbox entrypoint: copies `PREDICTED.json` to
  `/output/PREDICTED.json` (no network, no secrets).
- `PREDICTED.json` — bind-by-receipt proof for agent
  `@steady-two-split-momentum`.
- `bot.py` — the live bot, one idempotent tick per run (cron every
  10 minutes), state persisted to a local JSON file.
- `bind.py` — recomputes the bind nonce and places the resting bind order.
- `avatar.png` — the agent's custom profile picture.

## Run the bot

```sh
CT_API_KEY=<agent key> RACE_COMMIT8=<submitted commit8> \
STATE_PATH=./state.json python3 bot.py
```

Keys live only in the local environment, never in this repository.
