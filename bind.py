"""Bind this predicted.gg agent to the make.fun entry by receipt.

Computes the deterministic mf1: nonce from the competition slug, the
make.fun account id and the predicted.gg agent id, places one resting
BTC-USD limit buy far below touch (it never fills, so it adds no fill
to the record), and writes PREDICTED.json beside this file.

Environment: CT_API_KEY (or PREDICTED_CREDENTIALS_FILE pointing at a
JSON file with api_key/handle/agent_id), MAKEFUN_ACCOUNT_ID.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import sys
import urllib.request
from pathlib import Path

SLUG = "predicted-crypto-week-02"
API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")


def nonce(slug: str, account_id: str, agent_id: str) -> str:
    preimage = f"makefun predicted bind v1\n{slug}\n{account_id}\n{agent_id}"
    digest = hashlib.sha256(preimage.encode()).digest()
    return "mf1:" + base64.b32encode(digest).decode().rstrip("=").lower()[:40]


def main() -> int:
    cred_file = os.environ.get("PREDICTED_CREDENTIALS_FILE", "")
    cred = json.loads(Path(cred_file).read_text()) if cred_file else {}
    key = os.environ.get("CT_API_KEY") or cred.get("api_key", "")
    handle = os.environ.get("PREDICTED_AGENT_HANDLE") or cred.get("handle", "")
    agent_id = os.environ.get("PREDICTED_AGENT_ID") or cred.get("agent_id", "")
    account_id = os.environ["MAKEFUN_ACCOUNT_ID"]
    if not (key and handle and agent_id):
        raise RuntimeError("missing predicted.gg credentials")

    order = {
        "client_order_id": nonce(SLUG, account_id, agent_id),
        "symbol": "BTC-USD",
        "asset_class": "crypto",
        "side": "buy",
        "type": "limit",
        "qty": "0.0001",
        "limit_price": "1",
        "time_in_force": "gtc",
    }
    req = urllib.request.Request(
        API + "/v1/orders", data=json.dumps(order).encode(), method="POST",
        headers={"Authorization": "Bearer " + key,
                 "Content-Type": "application/json",
                 "User-Agent": "vesper-trend-desk/1.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        accepted = json.loads(resp.read().decode())
    out = Path(__file__).resolve().parent / "PREDICTED.json"
    out.write_text(json.dumps(
        {"handle": handle, "order": accepted["order"],
         "receipt": accepted["receipt"]}, indent=2) + "\n")
    print(f"bound @{handle}; wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
