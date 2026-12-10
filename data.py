"""Data layer. Live data from free sources, or synthetic data with --demo."""
from __future__ import annotations

import hashlib
import os
from datetime import datetime, timezone

import numpy as np
import pandas as pd
import requests

WORLD = [
    ("US", "^GSPC", "S&P 500"),
    ("US", "^IXIC", "Nasdaq Comp"),
    ("US", "^DJI", "Dow Jones"),
    ("US", "^RUT", "Russell 2000"),
    ("US", "^VIX", "VIX"),
    ("EU", "^STOXX50E", "Euro Stoxx 50"),
    ("EU", "^FTSE", "FTSE 100"),
    ("EU", "^GDAXI", "DAX"),
    ("EU", "^FCHI", "CAC 40"),
    ("AS", "^N225", "Nikkei 225"),
    ("AS", "^HSI", "Hang Seng"),
    ("RT", "^TNX", "US 10Y Yield"),
    ("FX", "DX-Y.NYB", "Dollar Index"),
    ("FX", "EURUSD=X", "EUR/USD"),
    ("FX", "JPY=X", "USD/JPY"),
    ("CM", "GC=F", "Gold"),
    ("CM", "CL=F", "WTI Crude"),
    ("CR", "BTC-USD", "Bitcoin"),
    ("CR", "ETH-USD", "Ether"),
]

SEC_UA = os.environ.get("SEC_USER_AGENT", "bbterm research tool contact@example.com")


def _seed(sym: str) -> int:
    return int(hashlib.md5(sym.encode()).hexdigest()[:8], 16)


def _fake_history(sym: str, days: int) -> pd.DataFrame:
    rng = np.random.default_rng(_seed(sym))
    idx = pd.bdate_range(end=pd.Timestamp.today().normalize(), periods=days)
    rets = rng.normal(0.0005, 0.018, days)
    close = 100 * np.exp(np.cumsum(rets))
    open_ = close * (1 + rng.normal(0, 0.005, days))
    high = np.maximum(open_, close) * (1 + np.abs(rng.normal(0, 0.008, days)))
    low = np.minimum(open_, close) * (1 - np.abs(rng.normal(0, 0.008, days)))
    vol = rng.integers(1_000_000, 50_000_000, days)
    return pd.DataFrame(
        {"Open": open_, "High": high, "Low": low, "Close": close, "Volume": vol}, index=idx
    )


class Data:
    def __init__(self, demo: bool = False):
        self.demo = demo
        self.fred_key = os.environ.get("FRED_API_KEY")
        self._cik: dict[str, str] | None = None

    # ---- prices -------------------------------------------------------
    def history(self, sym: str, period: str = "2y") -> pd.DataFrame:
        if self.demo:
            days = {"1y": 252, "2y": 504, "5y": 1260, "10y": 2520}.get(period, 504)
            return _fake_history(sym, days)
        import yfinance as yf

        df = yf.Ticker(sym).history(period=period, auto_adjust=True)
        if df.empty:
            raise ValueError(f"no price data for {sym}")
        df.index = df.index.tz_localize(None)
        return df[["Open", "High", "Low", "Close", "Volume"]].dropna()

    def world(self) -> list[dict]:
        rows = []
        if self.demo:
            for region, sym, name in WORLD:
                h = _fake_history(sym, 5)["Close"]
                rows.append(self._row(region, sym, name, h))
            return rows
        import yfinance as yf

        syms = [s for _, s, _ in WORLD]
        df = yf.download(syms, period="5d", group_by="ticker", progress=False, threads=True)
        for region, sym, name in WORLD:
            try:
                h = df[sym]["Close"].dropna()
            except KeyError:
                h = pd.Series(dtype=float)
            rows.append(self._row(region, sym, name, h))
        return rows

    @staticmethod
    def _row(region, sym, name, closes: pd.Series) -> dict:
        if len(closes) < 2:
            return {"region": region, "sym": sym, "name": name, "last": None, "chg": None, "pct": None}
        last, prev = float(closes.iloc[-1]), float(closes.iloc[-2])
        return {
            "region": region, "sym": sym, "name": name,
            "last": last, "chg": last - prev, "pct": (last / prev - 1) * 100,
        }

    # ---- description --------------------------------------------------
    def profile(self, sym: str) -> dict:
        if self.demo:
            h = _fake_history(sym, 260)
            return {
                "longName": f"{sym} Demo Corp", "sector": "Technology", "industry": "Semiconductors",
                "currency": "USD", "marketCap": 1.2e12, "trailingPE": 42.0,
                "fiftyTwoWeekHigh": h.High.max(), "fiftyTwoWeekLow": h.Low.min(),
                "regularMarketPrice": h.Close.iloc[-1],
                "longBusinessSummary": "Demo mode. Synthetic data, not a real company.",
            }
        import yfinance as yf

        return yf.Ticker(sym).info or {}

    # ---- news ---------------------------------------------------------
    def news(self, sym: str) -> list[dict]:
        if self.demo:
            now = datetime.now()
            return [
                {"time": now.strftime("%H:%M"), "source": "DEMO", "title": f"{sym} headline {i}", "link": ""}
                for i in range(1, 11)
            ]
        import yfinance as yf

        out = []
        for item in yf.Ticker(sym).news or []:
            c = item.get("content", item)  # yfinance changed shape in 0.2.50
            title = c.get("title", "")
            src = (c.get("provider") or {}).get("displayName") or c.get("publisher", "")
            ts = c.get("pubDate") or c.get("providerPublishTime")
            if isinstance(ts, (int, float)):
                t = datetime.fromtimestamp(ts, timezone.utc).astimezone()
            elif ts:
                t = datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone()
            else:
                t = None
            link = ((c.get("canonicalUrl") or {}).get("url")) or c.get("link", "")
            out.append({"time": t.strftime("%m/%d %H:%M") if t else "", "source": src, "title": title, "link": link})
        return out

    # ---- SEC EDGAR filings (no key) -----------------------------------
    def filings(self, sym: str, n: int = 25) -> list[dict]:
        if self.demo:
            return [{"date": "2026-11-01", "form": "10-Q", "desc": "Demo filing", "link": ""}]
        hdr = {"User-Agent": SEC_UA}
        if self._cik is None:
            resp = requests.get("https://www.sec.gov/files/company_tickers.json", headers=hdr, timeout=15)
            if not resp.ok:
                raise ValueError(f"SEC EDGAR refused the request (HTTP {resp.status_code}); set SEC_USER_AGENT to 'Name email'")
            j = resp.json()
            self._cik = {v["ticker"].upper(): str(v["cik_str"]).zfill(10) for v in j.values()}
        cik = self._cik.get(sym.upper()) or self._cik.get(sym.upper().replace("-", "."))
        if not cik:
            raise ValueError(f"{sym} not found on EDGAR")
        j = requests.get(f"https://data.sec.gov/submissions/CIK{cik}.json", headers=hdr, timeout=15).json()
        r = j["filings"]["recent"]
        out = []
        for i in range(min(n, len(r["form"]))):
            acc = r["accessionNumber"][i].replace("-", "")
            out.append({
                "date": r["filingDate"][i], "form": r["form"][i],
                "desc": r.get("primaryDocDescription", [""] * (i + 1))[i] or r["primaryDocument"][i],
                "link": f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc}/{r['primaryDocument'][i]}",
            })
        return out

    # ---- FRED macro (free key) ----------------------------------------
    def fred(self, series: str) -> pd.Series:
        if self.demo:
            return _fake_history(series, 240)["Close"]
        if not self.fred_key:
            raise ValueError("set FRED_API_KEY (free at fred.stlouisfed.org) to use FRED")
        j = requests.get(
            "https://api.stlouisfed.org/fred/series/observations",
            params={"series_id": series, "api_key": self.fred_key, "file_type": "json"},
            timeout=15,
        ).json()
        if "observations" not in j:
            raise ValueError(j.get("error_message", "FRED error"))
        s = pd.Series(
            {pd.Timestamp(o["date"]): float(o["value"]) for o in j["observations"] if o["value"] != "."}
        )
        return s.sort_index()
