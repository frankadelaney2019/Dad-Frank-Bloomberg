"""Fetch free market data and write JSON for the static web terminal.

Usage:
  python scripts/build_data.py OUT_DIR          live data (Yahoo, SEC EDGAR, FRED)
  python scripts/build_data.py OUT_DIR --demo   synthetic data, no network

If a live fetch for one ticker fails and PAGES_URL is set, the copy from the
currently published site is reused so one bad request does not blank a ticker.
"""
from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from data import WORLD, Data  # noqa: E402

FRED_SERIES = [
    ("CPIAUCSL", "CPI, all items"),
    ("UNRATE", "Unemployment rate"),
    ("FEDFUNDS", "Fed funds rate"),
    ("DGS10", "10 year Treasury"),
    ("T10Y2Y", "10y minus 2y spread"),
    ("GDPC1", "Real GDP"),
]


def r(x, nd=4):
    if x is None:
        return None
    try:
        if pd.isna(x):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(x, (np.floating, float)):
        return round(float(x), nd)
    if isinstance(x, np.integer):
        return int(x)
    return x


def watchlist() -> list[str]:
    out = []
    for line in (ROOT / "watchlist.txt").read_text().splitlines():
        line = line.split("#")[0].strip().upper()
        if line and line not in out:
            out.append(line)
    return out


def write(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, separators=(",", ":")))


def fallback(rel: str):
    base = os.environ.get("PAGES_URL")
    if not base:
        return None
    try:
        resp = requests.get(base.rstrip("/") + "/" + rel, timeout=20)
        if resp.ok:
            print(f"  reused published {rel}")
            return resp.json()
    except Exception:  # noqa: BLE001
        pass
    return None


PROFILE_KEYS = [
    "longName", "shortName", "sector", "industry", "currency", "marketCap", "trailingPE",
    "forwardPE", "fiftyTwoWeekHigh", "fiftyTwoWeekLow", "dividendYield", "beta",
    "regularMarketPrice", "longBusinessSummary", "website", "fullTimeEmployees",
]


def ticker_payload(d: Data, sym: str, bars_only: bool = False) -> dict:
    df = d.history(sym, "10y")
    bars = [
        [ix.strftime("%Y-%m-%d"), r(o), r(h), r(lo), r(c), r(v, 0)]
        for ix, o, h, lo, c, v in zip(df.index, df.Open, df.High, df.Low, df.Close, df.Volume)
    ]
    out = {"sym": sym, "bars": bars, "profile": {}, "news": [], "filings": []}
    if bars_only:
        return out
    try:
        p = d.profile(sym)
        out["profile"] = {k: r(p.get(k)) for k in PROFILE_KEYS if p.get(k) is not None}
    except Exception as e:  # noqa: BLE001
        print(f"  profile {sym}: {e}")
    try:
        out["news"] = d.news(sym)[:20]
    except Exception as e:  # noqa: BLE001
        print(f"  news {sym}: {e}")
    if "^" not in sym and "=" not in sym and not sym.endswith("-USD"):
        try:
            out["filings"] = d.filings(sym, 25)
        except Exception as e:  # noqa: BLE001
            print(f"  filings {sym}: {e}")
    return out


def main() -> int:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "site"
    demo = "--demo" in sys.argv
    d = Data(demo=demo)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")

    world = d.world()
    write(out / "data/world.json", {"updated": now, "rows": [{k: r(v) for k, v in row.items()} for row in world]})
    print(f"world: {sum(1 for w in world if w['last'] is not None)}/{len(world)}")

    ok = []
    watch = watchlist()
    world_syms = [s for _, s, _ in WORLD if s not in watch]
    for sym in watch + world_syms:
        rel = f"data/tickers/{sym}.json"
        try:
            payload = ticker_payload(d, sym, bars_only=sym in world_syms)
            payload["updated"] = now
        except Exception as e:  # noqa: BLE001
            print(f"  {sym} failed: {e}")
            payload = fallback(rel)
            if payload is None:
                continue
        write(out / rel, payload)
        ok.append(sym)
        print(f"{sym}: {len(payload['bars'])} bars, {len(payload['news'])} news")
        if not demo:
            time.sleep(0.5)

    macro = []
    if demo or d.fred_key:
        for sid, name in FRED_SERIES:
            try:
                s = d.fred(sid).tail(400)
                macro.append({"id": sid, "name": name,
                              "points": [[ix.strftime("%Y-%m-%d"), r(v)] for ix, v in s.items()]})
            except Exception as e:  # noqa: BLE001
                print(f"  FRED {sid}: {e}")
    write(out / "data/macro.json", {"updated": now, "series": macro})

    write(out / "data/index.json", {"updated": now, "demo": demo, "tickers": ok, "watchlist": [s for s in ok if s in watch],
                                     "macro": [m["id"] for m in macro]})
    print(f"done: {len(ok)} tickers, {len(macro)} macro series")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
