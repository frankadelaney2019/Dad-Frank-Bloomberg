# Dad Frank Bloomberg

An amber on black market terminal, in two versions:

* **Web**: https://frankadelaney2019.github.io/Dad-Frank-Bloomberg/ (static page in `site/`)
* **Desktop**: a Python terminal app (`terminal.py`) that can look up any ticker live

## Web version

GitHub Pages can only serve files, so a GitHub Action (`.github/workflows/pages.yml`)
runs every 30 minutes, fetches free delayed data with `scripts/build_data.py`, and
publishes `site/` plus the fresh data. Everything else, including the backtest, runs in
your browser.

One time setup: **Settings > Pages > Build and deployment > Source: GitHub Actions**.

* **Change tickers**: edit `watchlist.txt` and commit. World market indices are always included.
* **Macro data (optional)**: get a free key at https://fred.stlouisfed.org/docs/api/api_key.html and
  add it as a repository secret named `FRED_API_KEY` (Settings > Secrets and variables > Actions).
* **Run the update now**: Actions tab > "Update data and publish site" > Run workflow.
* GitHub pauses scheduled workflows after 60 days with no commits to the repo. Any commit restarts them.

Commands: `NVDA`, `NVDA GP`, `NVDA GP 5Y`, `NVDA DES`, `NVDA N`, `NVDA CF`, `NVDA BT`,
`NVDA BT 20 100`, `WEI`, `FRED UNRATE`, `LIST`, `HELP`. Link straight to one with
`?cmd=AAPL%20BT`.

Preview locally with made up data:

```bash
pip install -r requirements.txt
python scripts/build_data.py site --demo
python -m http.server -d site 8000      # open http://localhost:8000
```

## Desktop version

```bash
pip install -r requirements.txt
python terminal.py            # live data, any ticker
python terminal.py --demo     # synthetic data, works offline
```

## Backtest rules (both versions)

Signal on the close, fill at the next bar's open, 0.1% cost on every buy and sell,
last 30% of history held out as out of sample. Trust the out of sample row.

## Credits

Charts: TradingView Lightweight Charts (Apache 2.0), vendored in `site/vendor/`.
Data: Yahoo Finance via yfinance, SEC EDGAR, FRED. Delayed, for personal use, not investment advice.
