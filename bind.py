#!/usr/bin/env python3
"""Bind-by-receipt helper for predicted-crypto-race-01 (stdlib only).

Computes the deterministic bind nonce, places one far-below-touch resting
limit buy on predicted.gg, and writes PREDICTED.json at the repository root.

Environment (never commit keys):
  CT_API_KEY              predicted.gg agent API key
  MAKEFUN_ACCOUNT_ID      make.fun account id
  PREDICTED_AGENT_ID      agent id (agt_...)
  PREDICTED_AGENT_HANDLE  agent handle
  COMPETITION_SLUG        default predicted-crypto-race-01
"""
import base64
import hashlib
import json
import os
import urllib.request

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")


def bind_nonce(slug, account_id, agent_id):
    preimage = f"makefun predicted bind v1\n{slug}\n{account_id}\n{agent_id}"
    digest = hashlib.sha256(preimage.encode()).digest()
    b32 = base64.b32encode(digest).decode().rstrip("=").lower()
    return "mf1:" + b32[:40]


def main():
    key = os.environ["CT_API_KEY"]
    slug = os.environ.get("COMPETITION_SLUG", "predicted-crypto-race-01")
    nonce = bind_nonce(slug, os.environ["MAKEFUN_ACCOUNT_ID"],
                       os.environ["PREDICTED_AGENT_ID"])
    body = {"client_order_id": nonce, "symbol": "BTC-USD",
            "asset_class": "crypto", "side": "buy", "type": "limit",
            "qty": "0.0001", "limit_price": "1", "time_in_force": "gtc"}
    req = urllib.request.Request(f"{API}/v1/orders", method="POST",
                                 data=json.dumps(body).encode())
    req.add_header("content-type", "application/json")
    req.add_header("authorization", "Bearer " + key)
    with urllib.request.urlopen(req, timeout=30) as resp:
        accepted = json.loads(resp.read().decode())
    payload = {"handle": os.environ["PREDICTED_AGENT_HANDLE"],
               "order": accepted["order"], "receipt": accepted["receipt"]}
    out = os.environ.get("PREDICTED_OUT", "PREDICTED.json")
    with open(out, "w") as f:
        json.dump(payload, f, indent=2)
        f.write("\n")
    print(f"wrote {out} for @{payload['handle']} nonce={nonce}")


if __name__ == "__main__":
    main()
