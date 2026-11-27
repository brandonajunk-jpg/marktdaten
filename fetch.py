"""Lädt Tageskurse von Börsen- und Volatilitätsindizes und speichert sie als CSV.

Quelle 1: Yahoo Finance (yfinance), Fallback: stooq.com (CSV-Download).
Fehler werden in data/errors.log protokolliert, das Skript bricht nie ab.
"""

from __future__ import annotations

import io
import logging
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import requests
import yfinance as yf

DATA_DIR = Path(__file__).resolve().parent / "data"
COLUMNS = ["Date", "Open", "High", "Low", "Close", "Volume"]
MIN_ROWS = 30  # weniger Zeilen gelten als "keine brauchbare Historie"

# name -> (Anzeigename, Yahoo-Kandidaten, stooq-Kandidaten)
INDICES: dict[str, tuple[str, list[str], list[str]]] = {
    "dax": ("DAX", ["^GDAXI"], ["^dax"]),
    "mdax": ("MDAX", ["^MDAXI"], ["^mdax"]),
    "tecdax": ("TecDAX", ["^TECDAX"], ["^tdxp"]),
    "eurostoxx50": ("Euro Stoxx 50", ["^STOXX50E"], ["^stx"]),
    # Yahoo führt den Index nur als SX7E.Z (ohne Historie), ^SX7E existiert nicht.
    "eurostoxx_banks": ("Euro Stoxx Banks", ["^SX7E", "SX7E.Z"], ["^sx7e"]),
    "sp500": ("S&P 500", ["^GSPC"], ["^spx"]),
    "nasdaq100": ("Nasdaq 100", ["^NDX"], ["^ndx"]),
    "dowjones": ("Dow Jones", ["^DJI"], ["^dji"]),
    "nikkei225": ("Nikkei 225", ["^N225"], ["^nkx"]),
    "smi": ("SMI", ["^SSMI"], ["^smi"]),
    "cac40": ("CAC 40", ["^FCHI"], ["^cac"]),
    "ftse100": ("FTSE 100", ["^FTSE"], ["^ukx"]),
    "hangseng": ("Hang Seng", ["^HSI"], ["^hsi"]),
    # Volatilitätsindizes
    "vix": ("VIX", ["^VIX"], ["^vix"]),
    "vxn": ("VXN", ["^VXN"], ["^vxn"]),
    "vstoxx": ("VSTOXX", ["^V2TX", "V2TX.DE"], ["^v2tx"]),
    "vdax_new": ("VDAX-NEW", ["^V1X", "V1X.DE"], ["^vdax"]),
    "nikkei_vi": ("Nikkei VI", ["^JNIV"], ["^jniv"]),
    "vhsi": ("VHSI", ["^HSIL", "^VHSI"], ["^vhsi"]),
    "vsmi": ("VSMI", ["^VSMI", "VSMI.SW"], ["^vsmi"]),
}

ERRORS: list[str] = []


def log_error(msg: str) -> None:
    print("FEHLER:", msg)
    ERRORS.append(msg)


def clean(df: pd.DataFrame) -> pd.DataFrame:
    """Vereinheitlicht Spalten, Datum, Sortierung; entfernt Zeilen ohne Schlusskurs."""
    df = df.copy()
    for col in COLUMNS[1:]:
        if col not in df.columns:
            df[col] = np.nan
    df["Date"] = pd.to_datetime(df["Date"], utc=False, errors="coerce")
    if getattr(df["Date"].dt, "tz", None) is not None:
        df["Date"] = df["Date"].dt.tz_localize(None)
    df["Date"] = df["Date"].dt.normalize()
    for col in COLUMNS[1:]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=["Date", "Close"])
    df = df[df["Close"] > 0]
    df = df.drop_duplicates(subset="Date", keep="last").sort_values("Date")
    df["Volume"] = df["Volume"].fillna(0).round().astype("int64")
    return df[COLUMNS].reset_index(drop=True)


def from_yahoo(symbol: str) -> pd.DataFrame | None:
    for attempt in range(3):
        try:
            hist = yf.Ticker(symbol).history(
                period="max", interval="1d", auto_adjust=False, actions=False
            )
            if hist is None or hist.empty:
                return None
            return clean(hist.reset_index().rename(columns={"index": "Date"}))
        except Exception as exc:  # noqa: BLE001 – Netzwerk-/Parserfehler aller Art
            last = exc
            time.sleep(2 * (attempt + 1))
    log_error(f"Yahoo {symbol}: {last}")
    return None


def from_stooq(symbol: str) -> pd.DataFrame | None:
    url = f"https://stooq.com/q/d/l/?s={symbol}&i=d"
    try:
        r = requests.get(url, timeout=30, headers={"User-Agent": "Mozilla/5.0 (marktdaten)"})
        text = r.text.strip()
        if r.status_code != 200 or not text.lower().startswith("date"):
            # stooq liefert bei Fehlern/Sperren HTML oder "No data" statt CSV
            log_error(f"stooq {symbol}: keine CSV erhalten (HTTP {r.status_code}, Beginn: {text[:40]!r})")
            return None
        df = pd.read_csv(io.StringIO(text))
        return clean(df)
    except Exception as exc:  # noqa: BLE001
        log_error(f"stooq {symbol}: {exc}")
        return None


def load(name: str, yahoo: list[str], stooq: list[str]) -> tuple[pd.DataFrame, str, str] | None:
    tried = []
    for sym in yahoo:
        df = from_yahoo(sym)
        rows = 0 if df is None else len(df)
        tried.append(f"Yahoo {sym} ({rows} Zeilen)")
        if rows >= MIN_ROWS:
            return df, sym, "yahoo"
    for sym in stooq:
        df = from_stooq(sym)
        rows = 0 if df is None else len(df)
        tried.append(f"stooq {sym} ({rows} Zeilen)")
        if rows >= MIN_ROWS:
            return df, sym, "stooq"
    log_error(f"{name}: übersprungen, keine brauchbare Historie – versucht: {', '.join(tried)}")
    return None


def pct(a: float, b: float) -> float:
    return round((a / b - 1) * 100, 2) if b and not np.isnan(b) else np.nan


def realized_vol(close: pd.Series, days: int) -> float:
    rets = np.log(close / close.shift(1)).dropna()
    if len(rets) < days:
        return np.nan
    return round(float(rets.iloc[-days:].std(ddof=1) * np.sqrt(252) * 100), 2)


def summarize(name: str, symbol: str, source: str, df: pd.DataFrame) -> dict:
    last = df.iloc[-1]
    close = df["Close"]
    high = df["High"].where(df["High"].notna(), df["Close"])
    window = df["Date"] > last["Date"] - timedelta(days=365)
    hoch_52w = float(max(high[window].max(), close[window].max()))
    ath = float(max(high.max(), close.max()))
    return {
        "name": name,
        "symbol": symbol,
        "quelle": source,
        "letztes_datum": last["Date"].strftime("%Y-%m-%d"),
        "schluss": round(float(last["Close"]), 4),
        "veraenderung_1t_pct": pct(close.iloc[-1], close.iloc[-2]) if len(close) > 1 else np.nan,
        "hoch_52w": round(hoch_52w, 4),
        "abstand_52w_hoch_pct": pct(close.iloc[-1], hoch_52w),
        "allzeithoch": round(ath, 4),
        "abstand_ath_pct": pct(close.iloc[-1], ath),
        "realisierte_vol_20t": realized_vol(close, 20),
        "realisierte_vol_30t": realized_vol(close, 30),
        "realisierte_vol_60t": realized_vol(close, 60),
    }


def main() -> None:
    logging.getLogger("yfinance").setLevel(logging.CRITICAL)
    DATA_DIR.mkdir(exist_ok=True)
    started = datetime.now(timezone.utc)
    rows = []
    for name, (label, yahoo, stooq) in INDICES.items():
        try:
            result = load(name, yahoo, stooq)
            if result is None:
                continue
            df, symbol, source = result
            out = df.copy()
            out["Date"] = out["Date"].dt.strftime("%Y-%m-%d")
            out = out.rename(columns={"Date": "Datum"})
            out.to_csv(DATA_DIR / f"{name}.csv", index=False, float_format="%.4f", lineterminator="\n")
            rows.append(summarize(name, symbol, source, df))
            print(f"OK   {label:<18} {symbol:<10} {source:<6} {len(df):>6} Zeilen "
                  f"{out['Datum'].iloc[0]} bis {out['Datum'].iloc[-1]}")
        except Exception as exc:  # noqa: BLE001 – ein Index darf den Lauf nie beenden
            log_error(f"{name}: unerwarteter Fehler: {exc}")

    if rows:
        pd.DataFrame(rows).to_csv(DATA_DIR / "summary.csv", index=False, lineterminator="\n")
    stamp = started.strftime("%Y-%m-%d %H:%M:%S UTC")
    (DATA_DIR / "updated.txt").write_text(stamp + "\n", encoding="utf-8")
    log_text = f"Lauf: {stamp}\n" + ("".join(f"{e}\n" for e in ERRORS) if ERRORS else "Keine Fehler.\n")
    (DATA_DIR / "errors.log").write_text(log_text, encoding="utf-8")
    print(f"\n{len(rows)} von {len(INDICES)} Indizes gespeichert, {len(ERRORS)} Fehlermeldungen.")


if __name__ == "__main__":
    main()
