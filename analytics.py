"""Analyse-Tabellen aus den Kursdateien in data/.

Erzeugt für jedes Instrument mit mindestens 10 Jahren Historie:
  data/touch_up.csv    historische Wahrscheinlichkeit, dass der Tageshöchstkurs innerhalb von
                       N Handelstagen ab Schlusskurs um mindestens X % darüber liegt
  data/touch_down.csv  dasselbe für den Tagestiefstkurs nach unten
  data/regime.csv      aktuelles Marktregime je Instrument
  data/drift.csv       Verteilung der Rendite nach 21/63/126 Handelstagen

Läuft nach fetch.py. Fehler einzelner Instrumente werden in data/errors.log angehängt.
"""

from __future__ import annotations

import time
from pathlib import Path

import numpy as np
import pandas as pd

DATA_DIR = Path(__file__).resolve().parent / "data"
SCHWELLEN = [3, 5, 7.5, 10, 12.5, 15, 20, 25, 30]
HORIZONTE = [21, 42, 63, 84, 105, 126]
DRIFT_HORIZONTE = [21, 63, 126]
PERZENTILE = [5, 25, 50, 75, 95]
MIN_JAHRE = 10
SEIT = pd.Timestamp("2010-01-01")

# Bucket-Grenzen: Abstand zum Allzeithoch (in % unter ATH) und realisierte 20-Tage-Vola (in %)
ATH_GRENZEN = [2, 5, 10, 20]
ATH_LABELS = ["0-2", "2-5", "5-10", "10-20", ">20"]
VOL_GRENZEN = [12, 18, 25]
VOL_LABELS = ["<12", "12-18", "18-25", ">25"]

ERRORS: list[str] = []


def log_error(msg: str) -> None:
    print("FEHLER:", msg)
    ERRORS.append(msg)


def bucket(values: pd.Series, grenzen: list[float], labels: list[str]) -> pd.Series:
    idx = np.searchsorted(np.asarray(grenzen, dtype=float), values.to_numpy(), side="right")
    out = pd.Series(np.asarray(labels, dtype=object)[np.clip(idx, 0, len(labels) - 1)], index=values.index)
    return out.where(values.notna())


def lade(name: str) -> pd.DataFrame:
    df = pd.read_csv(DATA_DIR / f"{name}.csv", parse_dates=["Datum"])
    df = df.dropna(subset=["Close"]).sort_values("Datum").reset_index(drop=True)
    # Fehlende oder unplausible Hoch/Tief-Werte durch den Schlusskurs ersetzen
    df["High"] = np.fmax(df["High"].where(df["High"] > 0), df["Close"])
    df["Low"] = np.fmin(df["Low"].where(df["Low"] > 0), df["Close"])
    return df


def merkmale(df: pd.DataFrame) -> pd.DataFrame:
    """Tägliche Merkmale: laufendes Allzeithoch, Abstand, Vola, Regime-Buckets."""
    out = pd.DataFrame({"Datum": df["Datum"], "Close": df["Close"]})
    ath = df["High"].cummax()
    out["abstand_ath_pct"] = (1 - df["Close"] / ath) * 100  # positiv = unter dem ATH
    logret = np.log(df["Close"] / df["Close"].shift(1))
    out["vol20"] = logret.rolling(20).std(ddof=1) * np.sqrt(252) * 100
    out["vol60"] = logret.rolling(60).std(ddof=1) * np.sqrt(252) * 100
    out["bucket_ath"] = bucket(out["abstand_ath_pct"], ATH_GRENZEN, ATH_LABELS)
    out["bucket_vol"] = bucket(out["vol20"], VOL_GRENZEN, VOL_LABELS)
    return out


def episoden(positionen: np.ndarray, n: int) -> int:
    """Anzahl nicht überlappender Fenster der Länge n unter den gegebenen Starttagen."""
    count, naechster = 0, -1
    for p in positionen:
        if p >= naechster:
            count += 1
            naechster = p + n
    return count


def touch_tabellen(name: str, df: pd.DataFrame, mk: pd.DataFrame) -> tuple[list[dict], list[dict]]:
    close = df["Close"].to_numpy()
    high = df["High"].to_numpy()
    low = df["Low"].to_numpy()
    n_tage = len(df)
    heute = mk.iloc[-1]
    basen = {
        "alle": np.ones(n_tage, dtype=bool),
        "seit2010": (df["Datum"] >= SEIT).to_numpy(),
        "regime": ((mk["bucket_ath"] == heute["bucket_ath"]) & (mk["bucket_vol"] == heute["bucket_vol"])).to_numpy(),
    }
    up_rows, down_rows = [], []
    for n in HORIZONTE:
        # Höchst-/Tiefstkurs der nächsten n Handelstage (t+1 … t+n)
        fwd_max = pd.Series(high[::-1]).rolling(n, min_periods=n).max().to_numpy()[::-1]
        fwd_min = pd.Series(low[::-1]).rolling(n, min_periods=n).min().to_numpy()[::-1]
        fwd_max = np.append(fwd_max[1:], np.nan)
        fwd_min = np.append(fwd_min[1:], np.nan)
        gueltig = ~np.isnan(fwd_max)
        hoch_pct = (fwd_max / close - 1) * 100
        tief_pct = (1 - fwd_min / close) * 100
        for basis, maske in basen.items():
            sel = gueltig & maske
            pos = np.flatnonzero(sel)
            anzahl = len(pos)
            unabh = episoden(pos, n)
            for s in SCHWELLEN:
                for richtung, werte, rows in (("up", hoch_pct, up_rows), ("down", tief_pct, down_rows)):
                    p = float((werte[sel] >= s).mean() * 100) if anzahl else np.nan
                    rows.append({
                        "name": name, "richtung": richtung, "schwelle_pct": s, "horizont_tage": n,
                        "basis": basis, "wahrscheinlichkeit_pct": round(p, 2) if anzahl else np.nan,
                        "anzahl_tage": anzahl, "anzahl_unabhaengige_episoden": unabh,
                    })
    return up_rows, down_rows


def rsi(close: pd.Series, n: int = 14) -> float:
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    rs = gain / loss
    wert = (100 - 100 / (1 + rs)).iloc[-1]
    return round(float(wert), 1) if pd.notna(wert) else np.nan


def perf(close: pd.Series, n: int) -> float:
    return round(float((close.iloc[-1] / close.iloc[-1 - n] - 1) * 100), 2) if len(close) > n else np.nan


def regime_zeile(name: str, df: pd.DataFrame, mk: pd.DataFrame) -> dict:
    close = df["Close"]
    last = df.iloc[-1]
    fenster_52w = df["Datum"] > last["Datum"] - pd.Timedelta(days=365)
    hoch_52w = df.loc[fenster_52w, "High"].max()
    tief_52w = df.loc[fenster_52w, "Low"].min()
    sma50 = close.rolling(50).mean().iloc[-1]
    sma200 = close.rolling(200).mean().iloc[-1]
    vol20 = mk["vol20"].iloc[-1]
    zehn_jahre = mk["Datum"] > last["Datum"] - pd.DateOffset(years=10)
    vol_hist = mk.loc[zehn_jahre, "vol20"].dropna()
    vol_perz = float((vol_hist <= vol20).mean() * 100) if len(vol_hist) and pd.notna(vol20) else np.nan
    drawdown = (close.iloc[-1] / close.cummax().iloc[-1] - 1) * 100
    r = lambda x, d=2: round(float(x), d) if pd.notna(x) else np.nan  # noqa: E731
    return {
        "name": name,
        "datum": last["Datum"].strftime("%Y-%m-%d"),
        "schluss": r(close.iloc[-1], 4),
        "abstand_ath_pct": r(-mk["abstand_ath_pct"].iloc[-1]),
        "abstand_52w_hoch_pct": r((close.iloc[-1] / hoch_52w - 1) * 100),
        "abstand_52w_tief_pct": r((close.iloc[-1] / tief_52w - 1) * 100),
        "sma50": r(sma50, 4),
        "sma200": r(sma200, 4),
        "ueber_sma200": ("ja" if close.iloc[-1] > sma200 else "nein") if pd.notna(sma200) else "",
        "rsi14": rsi(close),
        "vol_20t": r(vol20),
        "vol_60t": r(mk["vol60"].iloc[-1]),
        "vol_perzentil_10j": r(vol_perz, 1),
        "drawdown_pct": r(drawdown),
        "perf_1w_pct": perf(close, 5),
        "perf_1m_pct": perf(close, 21),
        "perf_3m_pct": perf(close, 63),
        "bucket_ath": mk["bucket_ath"].iloc[-1],
        "bucket_vol": mk["bucket_vol"].iloc[-1],
    }


def drift_zeilen(name: str, df: pd.DataFrame, mk: pd.DataFrame) -> list[dict]:
    close = df["Close"].to_numpy()
    heute = mk.iloc[-1]
    regime = ((mk["bucket_ath"] == heute["bucket_ath"]) & (mk["bucket_vol"] == heute["bucket_vol"])).to_numpy()
    rows = []
    for n in DRIFT_HORIZONTE:
        ret = np.full(len(close), np.nan)
        ret[:-n] = (close[n:] / close[:-n] - 1) * 100
        for basis, maske in (("alle", np.ones(len(close), dtype=bool)), ("regime", regime)):
            werte = ret[maske & ~np.isnan(ret)]
            row = {"name": name, "horizont_tage": n, "basis": basis, "anzahl_tage": len(werte),
                   "anzahl_unabhaengige_episoden": episoden(np.flatnonzero(maske & ~np.isnan(ret)), n)}
            for p in PERZENTILE:
                row[f"p{p}_pct"] = round(float(np.percentile(werte, p)), 2) if len(werte) else np.nan
            row["mittelwert_pct"] = round(float(werte.mean()), 2) if len(werte) else np.nan
            rows.append(row)
    return rows


def main() -> None:
    t0 = time.monotonic()
    inv_path = DATA_DIR / "instrumente.csv"
    if inv_path.exists():
        inv = pd.read_csv(inv_path)
        namen = inv.loc[inv["status"].isin(["ok", "veraltet"]), "name"].tolist()
    else:
        namen = [p.stem for p in DATA_DIR.glob("*.csv")]
    up, down, regime, drift = [], [], [], []
    uebersprungen = []
    for name in namen:
        try:
            df = lade(name)
            if len(df) < 300 or df["Datum"].iloc[0] > df["Datum"].iloc[-1] - pd.DateOffset(years=MIN_JAHRE):
                uebersprungen.append(name)
                continue
            mk = merkmale(df)
            u, d = touch_tabellen(name, df, mk)
            up += u
            down += d
            regime.append(regime_zeile(name, df, mk))
            drift += drift_zeilen(name, df, mk)
        except Exception as exc:  # noqa: BLE001 – ein Instrument darf den Lauf nie beenden
            log_error(f"analytics {name}: {exc}")

    def schreibe(rows: list[dict], datei: str) -> None:
        if rows:
            pd.DataFrame(rows).to_csv(DATA_DIR / datei, index=False, lineterminator="\n")

    schreibe(up, "touch_up.csv")
    schreibe(down, "touch_down.csv")
    schreibe(regime, "regime.csv")
    schreibe(drift, "drift.csv")
    if uebersprungen:
        print("Unter 10 Jahre Historie, übersprungen:", ", ".join(uebersprungen))
    if ERRORS:
        with open(DATA_DIR / "errors.log", "a", encoding="utf-8") as fh:
            fh.writelines(f"{e}\n" for e in ERRORS)
    print(f"analytics: {len(regime)} Instrumente ausgewertet, {len(ERRORS)} Fehler, "
          f"Laufzeit {time.monotonic() - t0:.0f} s.")


if __name__ == "__main__":
    main()
