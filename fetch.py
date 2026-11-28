"""Lädt Tageskurse von Indizes, Rohstoffen, Devisen, Zinsen, Sektor-ETFs und Aktien als CSV.

Quelle 1: Yahoo Finance (yfinance), Fallback: stooq.com (CSV-Download).
Fehler werden in data/errors.log protokolliert, das Skript bricht nie ab.

Modi:
  python fetch.py               volle Historie laden (täglicher Hauptlauf)
  python fetch.py --schnell     nur den letzten Monat laden und die letzten
                                10 Handelstage in den bestehenden Dateien ersetzen
In beiden Modi werden die letzten 10 Handelstage immer neu geschrieben, damit
verspätet gelieferte Tage (Nachzügler) nachgetragen werden.
"""

from __future__ import annotations

import argparse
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
NACHZUEGLER_TAGE = 10
USER_AGENT = "marktdaten/1.1 (+https://github.com/brandonajunk-jpg/marktdaten)"
MIN_ABSTAND_SEK = 1.1  # höchstens ~1 Anfrage pro Sekunde je Domain

# name -> (Anzeigename, Kategorie, Yahoo-Kandidaten, stooq-Kandidaten)
INSTRUMENTE: dict[str, tuple[str, str, list[str], list[str]]] = {
    # Aktienindizes
    "dax": ("DAX", "index", ["^GDAXI"], ["^dax"]),
    "mdax": ("MDAX", "index", ["^MDAXI"], ["^mdax"]),
    "tecdax": ("TecDAX", "index", ["^TECDAX"], ["^tdxp"]),
    "eurostoxx50": ("Euro Stoxx 50", "index", ["^STOXX50E"], ["^stx"]),
    # Yahoo führt den Index nur als SX7E.Z (max. 5 Tage), ^SX7E existiert nicht.
    "eurostoxx_banks": ("Euro Stoxx Banks", "index", ["^SX7E", "SX7E.Z"], ["^sx7e"]),
    "sp500": ("S&P 500", "index", ["^GSPC"], ["^spx"]),
    "nasdaq100": ("Nasdaq 100", "index", ["^NDX"], ["^ndx"]),
    "dowjones": ("Dow Jones", "index", ["^DJI"], ["^dji"]),
    "nikkei225": ("Nikkei 225", "index", ["^N225"], ["^nkx"]),
    "smi": ("SMI", "index", ["^SSMI"], ["^smi"]),
    "cac40": ("CAC 40", "index", ["^FCHI"], ["^cac"]),
    "ftse100": ("FTSE 100", "index", ["^FTSE"], ["^ukx"]),
    "hangseng": ("Hang Seng", "index", ["^HSI"], ["^hsi"]),
    # Volatilitätsindizes
    "vix": ("VIX", "volatilitaet", ["^VIX"], ["^vix"]),
    "vxn": ("VXN", "volatilitaet", ["^VXN"], ["^vxn"]),
    "vix9d": ("VIX9D", "volatilitaet", ["^VIX9D"], []),
    "vix3m": ("VIX3M", "volatilitaet", ["^VIX3M"], []),
    "move": ("MOVE (Anleihen-Vola)", "volatilitaet", ["^MOVE"], []),
    "gvz": ("Gold-Vola GVZ", "volatilitaet", ["^GVZ"], []),
    "ovx": ("Öl-Vola OVX", "volatilitaet", ["^OVX"], []),
    "vhsi": ("VHSI", "volatilitaet", ["^HSIL", "^VHSI"], ["^vhsi"]),
    # Ohne erlaubte Quelle (siehe README): werden weiter bei Yahoo/stooq versucht.
    "vstoxx": ("VSTOXX", "volatilitaet", ["^V2TX", "V2TX.DE"], ["^v2tx"]),
    "vdax_new": ("VDAX-NEW", "volatilitaet", ["^V1X", "V1X.DE"], ["^vdax"]),
    "nikkei_vi": ("Nikkei VI", "volatilitaet", ["^JNIV"], ["^jniv"]),
    "vsmi": ("VSMI", "volatilitaet", ["^VSMI", "VSMI.SW"], ["^vsmi"]),
    # Rohstoffe, Devisen, Zinsen
    "gold": ("Gold (Future)", "rohstoff", ["GC=F"], []),
    "silber": ("Silber (Future)", "rohstoff", ["SI=F"], []),
    "brent": ("Brent (Future)", "rohstoff", ["BZ=F"], []),
    "eurusd": ("EUR/USD", "devisen", ["EURUSD=X"], []),
    "usdjpy": ("USD/JPY", "devisen", ["JPY=X"], []),
    "eurchf": ("EUR/CHF", "devisen", ["EURCHF=X"], []),
    "us10y": ("US 10J Rendite (in %)", "zins", ["^TNX"], []),
    # Sektoren Europa als ETF-Näherung (Xetra, iShares STOXX Europe 600 Sektoren)
    "sektor_banken": ("Sektor Banken (ETF EXX1)", "sektor_etf", ["EXX1.DE"], []),
    "sektor_autos": ("Sektor Autos (ETF EXV5)", "sektor_etf", ["EXV5.DE"], []),
    "sektor_technologie": ("Sektor Technologie (ETF EXV3)", "sektor_etf", ["EXV3.DE"], []),
    "sektor_versicherungen": ("Sektor Versicherungen (ETF EXH5)", "sektor_etf", ["EXH5.DE"], []),
    # Großwerte
    "sap": ("SAP", "aktie", ["SAP.DE"], []),
    "siemens": ("Siemens", "aktie", ["SIE.DE"], []),
    "allianz": ("Allianz", "aktie", ["ALV.DE"], []),
    "rheinmetall": ("Rheinmetall", "aktie", ["RHM.DE"], []),
    "telekom": ("Deutsche Telekom", "aktie", ["DTE.DE"], []),
    "nvidia": ("Nvidia", "aktie", ["NVDA"], []),
    "microsoft": ("Microsoft", "aktie", ["MSFT"], []),
    "apple": ("Apple", "aktie", ["AAPL"], []),
}

ERRORS: list[str] = []
_LETZTE_ANFRAGE: dict[str, float] = {}


def drossel(domain: str) -> None:
    """Wartet, bis seit der letzten Anfrage an diese Domain genug Zeit vergangen ist."""
    warte = _LETZTE_ANFRAGE.get(domain, 0) + MIN_ABSTAND_SEK - time.monotonic()
    if warte > 0:
        time.sleep(warte)
    _LETZTE_ANFRAGE[domain] = time.monotonic()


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


def from_yahoo(symbol: str, period: str) -> pd.DataFrame | None:
    last: Exception | None = None
    for attempt in range(3):
        drossel("yahoo")
        try:
            hist = yf.Ticker(symbol).history(
                period=period, interval="1d", auto_adjust=False, actions=False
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
    drossel("stooq.com")
    try:
        r = requests.get(url, timeout=30, headers={"User-Agent": USER_AGENT})
        text = r.text.strip()
        if r.status_code != 200 or not text.lower().startswith("date"):
            # stooq liefert bei Fehlern/Sperren HTML oder "No data" statt CSV
            log_error(f"stooq {symbol}: keine CSV erhalten (HTTP {r.status_code}, Beginn: {text[:40]!r})")
            return None
        return clean(pd.read_csv(io.StringIO(text)))
    except Exception as exc:  # noqa: BLE001
        log_error(f"stooq {symbol}: {exc}")
        return None


def read_existing(name: str) -> pd.DataFrame | None:
    path = DATA_DIR / f"{name}.csv"
    if not path.exists():
        return None
    try:
        df = pd.read_csv(path)
        return clean(df.rename(columns={"Datum": "Date"}))
    except Exception as exc:  # noqa: BLE001
        log_error(f"{name}: bestehende Datei nicht lesbar: {exc}")
        return None


def merge(existing: pd.DataFrame | None, fresh: pd.DataFrame, schnell: bool) -> pd.DataFrame:
    """Frische Daten haben Vorrang. Die letzten 10 Handelstage stammen immer aus `fresh`.

    Voller Lauf: komplette frische Historie, ältere Tage aus der bestehenden Datei
    bleiben erhalten, falls die Quelle sie nicht mehr liefert.
    Schneller Lauf: bestehende Datei bis vor die letzten 10 Handelstage von `fresh`.
    """
    if existing is None or existing.empty:
        return fresh
    if schnell:
        cutoff = fresh["Date"].iloc[-min(NACHZUEGLER_TAGE, len(fresh))]
    else:
        cutoff = fresh["Date"].iloc[0]
    old = existing[existing["Date"] < cutoff]
    return clean(pd.concat([old, fresh[fresh["Date"] >= cutoff]], ignore_index=True))


def load(name: str, yahoo: list[str], stooq: list[str], schnell: bool,
         existing: pd.DataFrame | None) -> tuple[pd.DataFrame, str, str] | None:
    tried = []
    min_rows = NACHZUEGLER_TAGE if schnell else MIN_ROWS
    for sym in yahoo:
        df = from_yahoo(sym, "1mo" if schnell else "max")
        rows = 0 if df is None else len(df)
        tried.append(f"Yahoo {sym} ({rows} Zeilen)")
        if rows >= min_rows:
            return df, sym, "yahoo"
    if not schnell:  # stooq liefert nur Komplettdateien; im Schnelllauf überspringen
        for sym in stooq:
            df = from_stooq(sym)
            rows = 0 if df is None else len(df)
            tried.append(f"stooq {sym} ({rows} Zeilen)")
            if rows >= MIN_ROWS:
                return df, sym, "stooq"
    if existing is not None:
        log_error(f"{name}: keine neuen Daten, bestehende Datei unverändert – versucht: {', '.join(tried)}")
    else:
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


def write_csv(name: str, df: pd.DataFrame) -> None:
    out = df.copy()
    out["Date"] = out["Date"].dt.strftime("%Y-%m-%d")
    out = out.rename(columns={"Date": "Datum"})
    out.to_csv(DATA_DIR / f"{name}.csv", index=False, float_format="%.4f", lineterminator="\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--schnell", action="store_true", help="nur letzte Handelstage aktualisieren")
    args = parser.parse_args()

    logging.getLogger("yfinance").setLevel(logging.CRITICAL)
    DATA_DIR.mkdir(exist_ok=True)
    started = datetime.now(timezone.utc)
    t0 = time.monotonic()
    rows, inventory = [], []
    for name, (label, kategorie, yahoo, stooq) in INSTRUMENTE.items():
        symbol, source, status = "", "", "fehlt"
        try:
            existing = read_existing(name)
            result = load(name, yahoo, stooq, args.schnell, existing)
            if result is not None:
                fresh, symbol, source = result
                df = merge(existing, fresh, args.schnell)
                write_csv(name, df)
                status = "ok"
                print(f"OK   {label:<32} {symbol:<10} {source:<6} {len(df):>6} Zeilen "
                      f"{df['Date'].iloc[0]:%Y-%m-%d} bis {df['Date'].iloc[-1]:%Y-%m-%d}")
            elif existing is not None:
                df, status = existing, "veraltet"
            else:
                df = None
            if df is not None:
                info = summarize(name, symbol or "", source or "bestand", df)
                rows.append(info)
                inventory.append((name, label, kategorie, symbol, source or "bestand", status,
                                  df["Date"].iloc[0].strftime("%Y-%m-%d"), info["letztes_datum"], len(df)))
            else:
                inventory.append((name, label, kategorie, "", "", status, "", "", 0))
        except Exception as exc:  # noqa: BLE001 – ein Instrument darf den Lauf nie beenden
            log_error(f"{name}: unerwarteter Fehler: {exc}")

    if rows:
        pd.DataFrame(rows).to_csv(DATA_DIR / "summary.csv", index=False, lineterminator="\n")
    pd.DataFrame(inventory, columns=["name", "bezeichnung", "kategorie", "symbol", "quelle", "status",
                                     "erstes_datum", "letztes_datum", "anzahl_tage"]
                 ).to_csv(DATA_DIR / "instrumente.csv", index=False, lineterminator="\n")
    stamp = started.strftime("%Y-%m-%d %H:%M:%S UTC")
    (DATA_DIR / "updated.txt").write_text(stamp + "\n", encoding="utf-8")
    modus = "schnell" if args.schnell else "voll"
    log_text = f"Lauf: {stamp} (Modus {modus})\n" + (
        "".join(f"{e}\n" for e in ERRORS) if ERRORS else "Keine Fehler.\n")
    (DATA_DIR / "errors.log").write_text(log_text, encoding="utf-8")
    ok = sum(1 for i in inventory if i[5] == "ok")
    print(f"\n{ok} von {len(INSTRUMENTE)} Instrumenten aktualisiert, {len(ERRORS)} Fehlermeldungen, "
          f"Laufzeit {time.monotonic() - t0:.0f} s.")


if __name__ == "__main__":
    main()
