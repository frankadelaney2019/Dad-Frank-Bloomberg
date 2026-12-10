"""BBTERM: an amber on black market terminal built with Textual.

Run:  python terminal.py           (live free data)
      python terminal.py --demo    (synthetic data, no network)
Web:  textual serve "python terminal.py"
"""
from __future__ import annotations

import sys
import webbrowser
from datetime import datetime

import pandas as pd
from rich.table import Table
from rich.text import Text
from textual import on, work
from textual.app import App, ComposeResult
from textual.containers import Grid, Horizontal, Vertical
from textual.widgets import DataTable, Input, Static
from textual_plotext import PlotextPlot

import backtest
from data import Data

AMBER = (255, 176, 0)
GREEN = (0, 220, 90)
RED = (255, 70, 70)
GREY = (120, 120, 120)

HELP = """[b]COMMANDS[/b]  type and hit Enter (the <GO> key)
  [b]NVDA[/b]                load everything for a ticker
  [b]NVDA GP[/b]             price chart, daily candles, 50/200 day averages
  [b]NVDA GP 5Y[/b]          chart over 1Y 2Y 5Y 10Y
  [b]NVDA DES[/b]            description and key stats
  [b]NVDA N[/b]              news (Enter on a row opens it)
  [b]NVDA CF[/b]             SEC EDGAR filings
  [b]NVDA BT[/b]             backtest 50/200 cross vs buy and hold, 10 years
  [b]NVDA BT 20 100[/b]      backtest with custom fast/slow averages
  [b]WEI[/b]                 refresh world markets
  [b]FRED CPIAUCSL[/b]       macro series from FRED (needs FRED_API_KEY)
  [b]HELP[/b]                this screen
Tickers are Yahoo symbols: AAPL, BRK-B, BTC-USD, EURUSD=X, ^GSPC, SAP.DE
"US EQUITY" suffixes are ignored, so "NVDA US EQUITY GP" works too."""

FUNCS = {"GP", "DES", "N", "CF", "BT"}


def fmt(x, nd=2):
    if x is None or pd.isna(x):
        return "--"
    return f"{x:,.{nd}f}"


def big(x):
    if x is None or pd.isna(x):
        return "--"
    for unit, d in (("T", 1e12), ("B", 1e9), ("M", 1e6)):
        if abs(x) >= d:
            return f"{x / d:,.2f}{unit}"
    return f"{x:,.0f}"


def pct(x):
    return "--" if x is None or pd.isna(x) else f"{x * 100:+.1f}%"


class Panel(Vertical):
    def __init__(self, title: str, *children, **kw):
        super().__init__(*children, **kw)
        self.border_title = title


class BBTerm(App):
    TITLE = "BBTERM"
    CSS = """
    Screen { background: #000000; color: #ffb000; }
    #top { height: 3; dock: top; }
    #cmd { width: 1fr; background: #000000; color: #ffb000; border: tall #ffb000; }
    #cmd:focus { border: tall #ffd060; }
    #cmd > .input--placeholder { color: #806020; }
    #clock { width: 30; content-align: right middle; color: #ffb000; padding: 0 1; }
    #status { dock: bottom; height: 1; background: #ffb000; color: #000000; padding: 0 1; }
    Grid { grid-size: 2 2; grid-columns: 2fr 3fr; grid-rows: 1fr 1fr; }
    Panel { border: round #ffb000; border-title-color: #000000; border-title-background: #ffb000;
            border-title-style: bold; background: #000000; }
    DataTable { background: #000000; color: #ffb000; height: 1fr; scrollbar-size-vertical: 1; }
    DataTable > .datatable--header { background: #000000; color: #ffd060; text-style: bold; }
    DataTable > .datatable--cursor { background: #ffb000; color: #000000; }
    PlotextPlot { background: #000000; height: 1fr; }
    #bt_stats { height: auto; }
    #desc { height: auto; max-height: 50%; overflow-y: auto; }
    """
    BINDINGS = [("ctrl+q", "quit", "Quit"), ("escape", "focus_cmd", "Command")]

    def __init__(self, demo: bool = False):
        super().__init__()
        self.data = Data(demo=demo)
        self.ticker = "NVDA"
        self.news_links: list[str] = []
        self.chart_title = ""

    # ---- layout -------------------------------------------------------
    def compose(self) -> ComposeResult:
        with Horizontal(id="top"):
            yield Input(placeholder="NVDA GP <GO>    type HELP for commands", id="cmd")
            yield Static(id="clock")
        with Grid():
            yield Panel("WORLD MARKETS  WEI", DataTable(id="wei", cursor_type="row"), id="p_wei")
            yield Panel("CHART  GP", Static(id="desc"), PlotextPlot(id="chart"), id="p_chart")
            yield Panel("NEWS  N", DataTable(id="news", cursor_type="row"), id="p_news")
            yield Panel("BACKTEST  BT", Static(id="bt_stats"), PlotextPlot(id="bt_chart"), id="p_bt")
        yield Static("", id="status")

    def on_mount(self) -> None:
        wei = self.query_one("#wei", DataTable)
        wei.add_columns("RGN", "INDEX", "LAST", "CHG", "%CHG")
        news = self.query_one("#news", DataTable)
        news.add_columns("TIME", "SOURCE", "HEADLINE")
        for pid in ("#chart", "#bt_chart"):
            self._style_plot(self.query_one(pid, PlotextPlot).plt)
        self.query_one("#desc", Static).display = False
        self.tick()
        self.set_interval(1, self.tick)
        self.set_interval(60, self.load_world)
        self.status("DEMO MODE  synthetic data" if self.data.demo else "Loading live data ...")
        self.load_world()
        self.run_command(self.ticker)
        self.query_one("#cmd").focus()

    def _style_plot(self, plt) -> None:
        plt.clear_figure()
        plt.canvas_color("black")
        plt.axes_color("black")
        plt.ticks_color(AMBER)
        plt.date_form("Y-m-d")

    def tick(self) -> None:
        now = datetime.now()
        self.query_one("#clock", Static).update(now.strftime("%a %d %b %Y  %H:%M:%S"))

    def status(self, msg: str) -> None:
        self.query_one("#status", Static).update(msg)

    def action_focus_cmd(self) -> None:
        self.query_one("#cmd").focus()

    # ---- command line -------------------------------------------------
    @on(Input.Submitted, "#cmd")
    def submitted(self, event: Input.Submitted) -> None:
        text = event.value.strip()
        event.input.value = ""
        if text:
            self.run_command(text)

    def run_command(self, text: str) -> None:
        toks = [t for t in text.upper().replace("<GO>", "").split() if t not in ("US", "EQUITY")]
        if not toks:
            return
        head = toks[0]
        if head == "HELP" or head == "?":
            return self.show_help()
        if head == "WEI":
            return self.load_world()
        if head == "FRED":
            return self.load_fred(toks[1] if len(toks) > 1 else "CPIAUCSL")
        sym, func, args = head, (toks[1] if len(toks) > 1 else None), toks[2:]
        if func and func not in FUNCS:
            self.status(f"Unknown function {func}. Type HELP.")
            return
        self.ticker = sym
        if func in (None, "GP"):
            period = args[0].lower() if args and args[0].lower() in ("1y", "2y", "5y", "10y") else "1y"
            self.load_chart(sym, period)
        if func in (None, "N"):
            self.load_news(sym)
        if func is None:
            self.load_bt(sym, 50, 200)
        if func == "DES":
            self.load_des(sym)
        if func == "CF":
            self.load_filings(sym)
        if func == "BT":
            nums = [int(a) for a in args if a.isdigit()]
            fast, slow = (nums + [50, 200])[:2] if len(nums) != 1 else (nums[0], 200)
            self.load_bt(sym, fast, slow)

    def show_help(self) -> None:
        d = self.query_one("#desc", Static)
        d.update(Text.from_markup(HELP))
        d.display = True
        self.query_one("#p_chart").border_title = "HELP"

    # ---- workers ------------------------------------------------------
    @work(thread=True, exclusive=True, group="wei")
    def load_world(self) -> None:
        try:
            rows = self.data.world()
        except Exception as e:  # noqa: BLE001
            self.call_from_thread(self.status, f"WEI error: {e}")
            return
        self.call_from_thread(self._fill_world, rows)

    def _fill_world(self, rows) -> None:
        t = self.query_one("#wei", DataTable)
        t.clear()
        for r in rows:
            col = "#00dc5a" if (r["chg"] or 0) >= 0 else "#ff4646"
            t.add_row(
                r["region"], r["name"], fmt(r["last"]),
                Text(fmt(r["chg"]), style=col), Text(f"{fmt(r['pct'])}%", style=col), key=r["sym"],
            )
        self.status(f"World markets updated {datetime.now():%H:%M:%S}   {'DEMO' if self.data.demo else 'Yahoo, delayed'}")

    @on(DataTable.RowSelected, "#wei")
    def wei_pick(self, event: DataTable.RowSelected) -> None:
        self.run_command(f"{event.row_key.value} GP")

    @work(thread=True, exclusive=True, group="chart")
    def load_chart(self, sym: str, period: str) -> None:
        self.call_from_thread(self.status, f"Loading {sym} GP ...")
        try:
            # pull extra history so the 200 day average exists at the left edge
            extra = {"1y": "2y", "2y": "5y", "5y": "10y", "10y": "max"}[period]
            df = self.data.history(sym, extra)
        except Exception as e:  # noqa: BLE001
            self.call_from_thread(self.status, f"GP error {sym}: {e}")
            return
        self.call_from_thread(self._draw_chart, sym, period, df)

    def _draw_chart(self, sym: str, period: str, df: pd.DataFrame) -> None:
        df = df.copy()
        df["SMA50"] = df.Close.rolling(50).mean()
        df["SMA200"] = df.Close.rolling(200).mean()
        n = {"1y": 252, "2y": 504, "5y": 1260, "10y": 2520}[period]
        view = df.tail(n)
        w = self.query_one("#chart", PlotextPlot)
        plt = w.plt
        self._style_plot(plt)
        dates = [d.strftime("%Y-%m-%d") for d in view.index]
        if period in ("1y", "2y"):
            plt.candlestick(dates, {k: list(view[k]) for k in ("Open", "Close", "High", "Low")},
                            colors=[GREEN, RED])
        else:
            plt.plot(dates, list(view.Close), color=AMBER, label="Close")
        plt.plot(dates, list(view.SMA50), color=(0, 170, 255), label="50D")
        plt.plot(dates, list(view.SMA200), color=(220, 90, 255), label="200D")
        last, prev = view.Close.iloc[-1], view.Close.iloc[-2]
        chg = (last / prev - 1) * 100
        self.query_one("#desc", Static).display = False
        self.query_one("#p_chart").border_title = (
            f"{sym} GP  {period.upper()}   LAST {fmt(last)}  {chg:+.2f}%   "
            f"50D {fmt(view.SMA50.iloc[-1])}  200D {fmt(view.SMA200.iloc[-1])}"
        )
        w.refresh()
        self.status(f"{sym} GP loaded   {len(view)} bars   {'DEMO' if self.data.demo else 'Yahoo, delayed'}")

    @work(thread=True, exclusive=True, group="chart")
    def load_fred(self, series: str) -> None:
        self.call_from_thread(self.status, f"Loading FRED {series} ...")
        try:
            s = self.data.fred(series)
        except Exception as e:  # noqa: BLE001
            self.call_from_thread(self.status, f"FRED error: {e}")
            return

        def draw():
            w = self.query_one("#chart", PlotextPlot)
            self._style_plot(w.plt)
            v = s.tail(240)
            w.plt.plot([d.strftime("%Y-%m-%d") for d in v.index], list(v), color=AMBER)
            self.query_one("#desc", Static).display = False
            self.query_one("#p_chart").border_title = f"FRED {series}   LAST {fmt(v.iloc[-1])}  {v.index[-1]:%Y-%m-%d}"
            w.refresh()
            self.status(f"FRED {series} loaded")

        self.call_from_thread(draw)

    @work(thread=True, exclusive=True, group="desc")
    def load_des(self, sym: str) -> None:
        self.call_from_thread(self.status, f"Loading {sym} DES ...")
        try:
            i = self.data.profile(sym)
        except Exception as e:  # noqa: BLE001
            self.call_from_thread(self.status, f"DES error {sym}: {e}")
            return
        t = Table.grid(padding=(0, 2))
        t.add_column(style="bold #ffd060")
        t.add_column()
        t.add_column(style="bold #ffd060")
        t.add_column()
        price = i.get("regularMarketPrice") or i.get("currentPrice")
        t.add_row("NAME", str(i.get("longName") or i.get("shortName") or sym), "PRICE", fmt(price))
        t.add_row("SECTOR", str(i.get("sector", "--")), "MKT CAP", big(i.get("marketCap")))
        t.add_row("INDUSTRY", str(i.get("industry", "--")), "P/E", fmt(i.get("trailingPE")))
        t.add_row("52W HIGH", fmt(i.get("fiftyTwoWeekHigh")), "52W LOW", fmt(i.get("fiftyTwoWeekLow")))
        t.add_row("DIV YLD", fmt(i.get("dividendYield")), "BETA", fmt(i.get("beta")))
        summary = (i.get("longBusinessSummary") or "")[:600]

        def show():
            d = self.query_one("#desc", Static)
            d.update(_group(t, Text(summary, style="#c08400")))
            d.display = True
            self.query_one("#p_chart").border_title = f"{sym} DES"
            self.status(f"{sym} DES loaded   Esc to return to command line")

        self.call_from_thread(show)

    @work(thread=True, exclusive=True, group="news")
    def load_news(self, sym: str) -> None:
        try:
            items = self.data.news(sym)
        except Exception as e:  # noqa: BLE001
            self.call_from_thread(self.status, f"N error {sym}: {e}")
            return

        def fill():
            t = self.query_one("#news", DataTable)
            t.clear()
            self.news_links = []
            for it in items:
                t.add_row(it["time"], it["source"][:14], it["title"])
                self.news_links.append(it["link"])
            self.query_one("#p_news").border_title = f"{sym} N   {len(items)} stories   Enter opens"

        self.call_from_thread(fill)

    @work(thread=True, exclusive=True, group="news")
    def load_filings(self, sym: str) -> None:
        self.call_from_thread(self.status, f"Loading {sym} CF from SEC EDGAR ...")
        try:
            items = self.data.filings(sym)
        except Exception as e:  # noqa: BLE001
            self.call_from_thread(self.status, f"CF error {sym}: {e}")
            return

        def fill():
            t = self.query_one("#news", DataTable)
            t.clear()
            self.news_links = []
            for it in items:
                t.add_row(it["date"], it["form"], it["desc"])
                self.news_links.append(it["link"])
            self.query_one("#p_news").border_title = f"{sym} CF   SEC EDGAR filings   Enter opens"
            self.status(f"{sym} CF loaded")

        self.call_from_thread(fill)

    @on(DataTable.RowSelected, "#news")
    def open_link(self, event: DataTable.RowSelected) -> None:
        i = event.cursor_row
        if 0 <= i < len(self.news_links) and self.news_links[i]:
            webbrowser.open(self.news_links[i])

    @work(thread=True, exclusive=True, group="bt")
    def load_bt(self, sym: str, fast: int, slow: int) -> None:
        self.call_from_thread(self.status, f"Running {sym} BT {fast}/{slow} over 10 years ...")
        try:
            df = self.data.history(sym, "10y")
            if len(df) < slow + 50:
                raise ValueError("not enough history")
            res = backtest.run(df, fast, slow)
        except Exception as e:  # noqa: BLE001
            self.call_from_thread(self.status, f"BT error {sym}: {e}")
            return
        self.call_from_thread(self._draw_bt, sym, res)

    def _draw_bt(self, sym: str, res: dict) -> None:
        t = Table(box=None, padding=(0, 1), header_style="bold #ffd060", expand=True)
        for col in ("PERIOD", "", "RETURN", "CAGR", "SHARPE", "MAX DD"):
            t.add_column(col, justify="right" if col not in ("PERIOD", "") else "left")
        for label, (s, b) in res["rows"].items():
            win = s["cagr"] > b["cagr"]
            t.add_row(label, Text("RULE", style="#00dc5a" if win else "#ff4646"),
                      pct(s["ret"]), pct(s["cagr"]), fmt(s["sharpe"]), pct(s["mdd"]))
            t.add_row("", Text("B&H", style=GREY_STYLE), pct(b["ret"]), pct(b["cagr"]),
                      fmt(b["sharpe"]), pct(b["mdd"]), style="#c08400")
        self.query_one("#bt_stats", Static).update(t)
        self.query_one("#p_bt").border_title = (
            f"{sym} BT  SMA {res['fast']}/{res['slow']} vs B&H   {res['trades']} trades   "
            f"{res['exposure'] * 100:.0f}% invested   0.1% cost/trade, next bar fills   OOS from {res['split']}"
        )
        w = self.query_one("#bt_chart", PlotextPlot)
        plt = w.plt
        self._style_plot(plt)
        eq, bh = res["equity"], res["bh_equity"]
        dates = [d.strftime("%Y-%m-%d") for d in eq.index]
        plt.plot(dates, list(bh), color=GREY, label="Buy & hold")
        plt.plot(dates, list(eq), color=AMBER, label="Rule")
        plt.vline(res["split"].strftime("%Y-%m-%d"), color=RED)
        w.refresh()
        self.status(f"{sym} BT done   red line marks start of out of sample test")


GREY_STYLE = "#787878"


def _group(*renderables):
    from rich.console import Group
    return Group(*renderables)


if __name__ == "__main__":
    BBTerm(demo="--demo" in sys.argv).run()
