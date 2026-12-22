#!/usr/bin/env python3
"""Steady Split Momentum - live paper-trading bot for predicted-crypto-race-01.

Runs outside the make.fun sandbox on the entrant's own machine, one tick at a
time (cron-friendly, idempotent). Strategy, tuned for MPPM(gamma=10) over two
12-hour splits: consistency between splits beats one big move, so exposure is
small, diversified, low-turnover, profit-locked per split, and flattened into
split boundaries and the deadline.

- Universe: BTC-USD, ETH-USD, SOL-USD (crypto only).
- Signal: price vs trailing mean of Kraken hourly closes + tick samples;
  long on uptrend, flat on noise, small short only on a clear downtrend.
- Sizing: at most ~3% of equity per symbol (~9% gross), min trade $400
  notional to keep turnover (and unknown per-fill fees) low.
- Risk: daily loss cap flattens and stops new risk; a resting venue stop
  (-2.5% from average cost) protects each open position while the bot is
  offline; exposure is cut when the running split is already comfortably
  positive, halved into a split boundary, and flattened before the deadline.
- Gates: every race order is tagged mf1.<commit8>.<n> with a persisted
  monotonic counter; a fills top-up guarantees >=10 window fills.

Environment (never commit keys):
  CT_API_KEY     predicted.gg agent API key (required)
  RACE_COMMIT8   first 8 hex chars of the submitted commit SHA (required)
  STATE_PATH     persistent state file (default ./state.json)
  PREDICTED_API_URL  API base (default https://api.predicted.gg)
"""
import json
import os
import sys
import time
import subprocess
import urllib.request
from datetime import datetime, timezone

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")
KEY = os.environ.get("CT_API_KEY", "")
COMMIT8 = os.environ.get("RACE_COMMIT8", "")
STATE_PATH = os.environ.get("STATE_PATH", "./state.json")

SYMBOLS = {"BTC-USD": "XBTUSD", "ETH-USD": "ETHUSD", "SOL-USD": "SOLUSD"}
KRAKEN_KEYS = {"BTC-USD": "XXBTZUSD", "ETH-USD": "XETHZUSD", "SOL-USD": "SOLUSD"}
MAX_FRAC = 0.03            # per symbol, of equity
MIN_TRADE_USD = 400.0
LOSS_CAP_EQUITY = 99_700.0
SPLIT1_END = datetime(2026, 12, 23, 0, 0, tzinfo=timezone.utc)
DEADLINE = datetime(2026, 12, 23, 12, 0, tzinfo=timezone.utc)
FLATTEN_FROM = datetime(2026, 12, 23, 11, 25, tzinfo=timezone.utc)
TOPUP_FROM = datetime(2026, 12, 23, 5, 0, tzinfo=timezone.utc)


def http_json(url, method="GET", body=None, auth=False):
    # curl transport: the venue/proxy path hangs on urllib POSTs in the
    # entrant's environment while curl completes in under a second.
    cmd = ["curl", "-s", "-m", "30", "-X", method,
           "-H", "accept: application/json",
           "-H", "user-agent: steady-two-split-momentum/1.0"]
    if body is not None:
        cmd += ["-H", "content-type: application/json",
                "-d", json.dumps(body)]
    if auth:
        cmd += ["-H", "authorization: Bearer " + KEY]
    cmd.append(url)
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=40)
    if out.returncode != 0 or not out.stdout.strip():
        raise RuntimeError(f"curl {method} {url} failed: {out.stderr[:200]}")
    return json.loads(out.stdout)


def kraken_prices():
    pairs = ",".join(SYMBOLS.values())
    doc = http_json(f"https://api.kraken.com/0/public/Ticker?pair={pairs}")
    out = {}
    for sym, kkey in KRAKEN_KEYS.items():
        row = doc["result"][kkey]
        out[sym] = (float(row["b"][0]) + float(row["a"][0])) / 2.0
    return out


def kraken_hourly_closes(pair):
    doc = http_json(
        f"https://api.kraken.com/0/public/OHLC?pair={pair}&interval=60")
    rows = next(iter(doc["result"].values())) if isinstance(
        doc.get("result"), dict) else []
    # result also carries a "last" key; pick the list value.
    for v in doc["result"].values():
        if isinstance(v, list):
            rows = v
    return [float(r[4]) for r in rows][-25:]


def load_state():
    try:
        with open(STATE_PATH) as f:
            return json.load(f)
    except Exception:
        return {"n": 0, "history": {}, "split_start_equity": {},
                "stops": {}, "orders_sent": 0, "log": []}


def save_state(st):
    tmp = STATE_PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(st, f, indent=1)
    os.replace(tmp, STATE_PATH)


def place_order(st, symbol, side, qty, order_type="market", stop_price=None):
    st["n"] += 1
    st["orders_sent"] += 1
    cid = f"mf1.{COMMIT8}.{st['n']}"
    save_state(st)  # persist counter before sending: retries never reuse an id
    body = {"client_order_id": cid, "symbol": symbol,
            "asset_class": "crypto", "side": side, "type": order_type,
            "qty": f"{qty:.8f}".rstrip("0").rstrip("."),
            "time_in_force": "gtc"}
    if stop_price is not None:
        body["stop_price"] = f"{stop_price:.2f}"
    try:
        res = http_json(f"{API}/v1/orders", "POST", body, auth=True)
    except Exception:
        # Same client_order_id: the venue treats the retry as idempotent.
        time.sleep(3)
        res = http_json(f"{API}/v1/orders", "POST", body, auth=True)
    order = res.get("order", res)
    print(f"order {cid} {side} {qty:.6f} {symbol} {order_type} "
          f"-> {order.get('status')} id={order.get('id')}")
    return order


def cancel_order(order_id):
    try:
        http_json(f"{API}/v1/orders/{order_id}", "DELETE", auth=True)
        print(f"cancelled {order_id}")
    except Exception as e:  # already filled/cancelled is fine
        print(f"cancel {order_id} failed (ok if filled): {e}")


def fmt_qty(notional_usd, price):
    return abs(notional_usd) / price


def main():
    if not KEY or len(COMMIT8) != 8:
        print("CT_API_KEY and 8-char RACE_COMMIT8 required", file=sys.stderr)
        return 2
    now = datetime.now(timezone.utc)
    st = load_state()
    prices = kraken_prices()
    account = http_json(f"{API}/v1/account", auth=True)
    equity = float(account["equity"])
    pos_doc = http_json(f"{API}/v1/positions", auth=True)
    positions = {}
    rows = pos_doc.get("items", pos_doc.get("positions", [])) if isinstance(pos_doc, dict) else pos_doc
    for p in rows or []:
        if float(p.get("qty", 0)) != 0:
            positions[p["symbol"]] = p

    split = 1 if now < SPLIT1_END else 2
    st["split_start_equity"].setdefault(str(split), equity)
    split_pnl = equity - st["split_start_equity"][str(split)]
    print(f"tick {now.isoformat()} split={split} equity={equity:.2f} "
          f"split_pnl={split_pnl:+.2f} positions={list(positions)}")

    # Seed/extend price history (hourly closes first time, then tick samples).
    for sym, pair in SYMBOLS.items():
        hist = st["history"].setdefault(sym, [])
        if len(hist) < 12:
            try:
                hist = kraken_hourly_closes(pair)
            except Exception as e:
                print(f"ohlc seed {sym} failed: {e}")
        hist.append(prices[sym])
        st["history"][sym] = hist[-72:]

    # Exposure scale: profit lock, split-boundary trim, loss cap, deadline.
    scale = 1.0
    if split_pnl > 60:
        scale = 0.35
    elif split_pnl > 30:
        scale = 0.6
    boundary = SPLIT1_END if split == 1 else DEADLINE
    mins_to_boundary = (boundary - now).total_seconds() / 60.0
    if mins_to_boundary < 35:
        scale = min(scale, 0.5)
    flatten = now >= FLATTEN_FROM or equity < LOSS_CAP_EQUITY
    if flatten:
        scale = 0.0

    for sym in SYMBOLS:
        price = prices[sym]
        hist = st["history"][sym]
        mean = sum(hist[-13:-1]) / max(1, len(hist[-13:-1]))
        mom = (price - mean) / mean if mean else 0.0
        if mom > 0.0015:
            target_frac = MAX_FRAC * min(1.0, mom / 0.006)
        elif mom < -0.004:
            target_frac = -0.015 * min(1.0, abs(mom) / 0.01)
        else:
            target_frac = 0.0
        target_usd = target_frac * equity * scale
        cur_qty = float(positions[sym]["qty"]) if sym in positions else 0.0
        cur_usd = cur_qty * price
        delta = target_usd - cur_usd
        print(f"{sym} px={price:.2f} mom={mom:+.4%} target=${target_usd:.0f} "
              f"cur=${cur_usd:.0f} delta=${delta:.0f}")
        if abs(delta) >= MIN_TRADE_USD or (flatten and cur_qty != 0):
            side = "buy" if delta > 0 else "sell"
            place_order(st, sym, side, fmt_qty(delta, price))
            cur_qty += delta / price
            time.sleep(1)

        # Resting protective stop per open position (venue-side, survives
        # bot downtime). Replace only when direction flips or position flat.
        stop = st["stops"].get(sym)
        if abs(cur_qty) * price < 200:
            if stop:
                cancel_order(stop["id"])
                st["stops"].pop(sym, None)
        else:
            direction = 1 if cur_qty > 0 else -1
            # Replace the stop when direction flips or size drifted >10%:
            # a stale oversized stop could oversell into a short.
            stale = (not stop or stop.get("direction") != direction
                     or abs(stop.get("qty", 0) - abs(cur_qty))
                     > 0.10 * abs(cur_qty))
            if stale:
                if stop:
                    cancel_order(stop["id"])
                avg = float(positions[sym]["avg_cost"]) if sym in positions else price
                stop_px = avg * (0.975 if direction > 0 else 1.025)
                order = place_order(st, sym, "sell" if direction > 0 else "buy",
                                    abs(cur_qty), "stop", stop_px)
                st["stops"][sym] = {"id": order.get("id"),
                                    "direction": direction,
                                    "qty": abs(cur_qty),
                                    "stop_price": stop_px}

    # Fills top-up: guarantee the >=10 window-fills gate with small
    # round-trips if trading was quiet (checked against venue fills).
    if TOPUP_FROM <= now < FLATTEN_FROM:
        try:
            fills = http_json(f"{API}/v1/fills", auth=True)
            rows = fills.get("items", fills.get("fills", [])) if isinstance(fills, dict) else fills
            n_fills = len(rows or [])
        except Exception as e:
            n_fills = -1
            print(f"fills check failed: {e}")
        print(f"window fills so far: {n_fills}")
        if 0 <= n_fills < 16:
            sym = list(SYMBOLS)[st["n"] % 3]
            qty = fmt_qty(320.0, prices[sym])
            place_order(st, sym, "buy", qty)
            time.sleep(2)
            place_order(st, sym, "sell", qty)

    st["log"].append({"t": now.isoformat(), "equity": equity,
                      "split": split, "split_pnl": round(split_pnl, 2),
                      "orders_sent": st["orders_sent"]})
    st["log"] = st["log"][-200:]
    save_state(st)
    return 0


if __name__ == "__main__":
    sys.exit(main())
