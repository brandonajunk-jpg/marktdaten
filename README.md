# marktdaten

Dieses Repository lädt **jeden Werktag automatisch** (Mo–Fr, 06:30 UTC) die komplette verfügbare
Tageshistorie von Börsenindizes, Volatilitätsindizes, Rohstoffen, Devisen, Zinsen, europäischen
Sektor-ETFs und einigen Großwerten und speichert sie als CSV-Dateien im Ordner `data/`.
Die Dateien können z. B. von einem KI-Assistenten direkt über `raw.githubusercontent.com` gelesen werden.

Quelle ist Yahoo Finance (über `yfinance`), als Fallback stooq.com. Es werden nur öffentliche Marktdaten
verwendet, keine API-Keys, keine persönlichen Daten. Keine Anlageberatung – die Daten können Lücken oder
Fehler enthalten. Yahoo stellt die Daten nach eigenen Nutzungsbedingungen nur für den persönlichen
Gebrauch bereit; das Repo dient ausschließlich privater, nicht-kommerzieller Analyse.

## Dateien

| Datei | Inhalt |
|---|---|
| `fetch.py` | Lädt alle Kurse und schreibt die CSV-Dateien (`--schnell`: nur letzte Handelstage) |
| `requirements.txt` | Benötigte Python-Bibliotheken |
| `.github/workflows/update.yml` | Automatischer Ablauf (GitHub Actions) |
| `data/<name>.csv` | Tageskurse: `Datum,Open,High,Low,Close,Volume` – Datum `YYYY-MM-DD`, aufsteigend, Dezimalpunkt |
| `data/summary.csv` | Eine Zeile pro Instrument mit Kennzahlen (siehe unten) |
| `data/instrumente.csv` | Verzeichnis aller Instrumente: Name, Kategorie, Symbol, Quelle, Status, Zeitraum |
| `data/updated.txt` | Zeitstempel (UTC) des letzten Laufs |
| `data/errors.log` | Was beim letzten Lauf nicht geladen werden konnte |

Hinweise zu den Kursdaten:

- `Volume` ist bei Indizes, Devisen und Zinsen meist 0 (Yahoo liefert dort kein Volumen).
- Aktien und ETFs: Kurse sind split-bereinigt, aber **nicht** dividendenbereinigt.
- Rohstoffe sind fortlaufende Front-Month-Futures (Rollsprünge möglich).
- `us10y` ist die Rendite in Prozent (z. B. 4.25 = 4,25 %), kein Kurs.
- **Nachzügler:** Yahoo liefert manche Tage verspätet oder zunächst ohne Schlusskurs. Solche Tage
  werden verworfen; bei jedem Lauf werden die letzten 10 Handelstage neu geladen und überschrieben,
  dadurch werden verspätete Tage automatisch nachgetragen.

## Spalten von `summary.csv`

| Spalte | Bedeutung |
|---|---|
| `name` | Kurzname = Dateiname in `data/` |
| `symbol` | Verwendetes Symbol bei der Quelle |
| `quelle` | `yahoo`, `stooq` oder `bestand` (Quelle lieferte nichts, letzter Stand der Datei) |
| `letztes_datum` | Datum des letzten Schlusskurses |
| `schluss` | Letzter Schlusskurs |
| `veraenderung_1t_pct` | Veränderung zum Vortag in % |
| `hoch_52w` | Höchster Kurs der letzten 52 Wochen (365 Kalendertage) |
| `abstand_52w_hoch_pct` | Abstand des Schlusskurses zum 52-Wochen-Hoch in % |
| `allzeithoch` | Höchster Kurs der gesamten verfügbaren Historie |
| `abstand_ath_pct` | Abstand des Schlusskurses zum Allzeithoch in % |
| `realisierte_vol_20t` / `_30t` / `_60t` | Realisierte Volatilität über die letzten 20/30/60 Handelstage, annualisiert in %: Standardabweichung der Log-Renditen der Schlusskurse × √252 × 100 |

Bei Volatilitätsindizes und Zinsen ist die realisierte Volatilität rechnerisch korrekt, aber wenig aussagekräftig.

## Analyse-Tabellen (`analytics.py`)

Läuft im Workflow direkt nach `fetch.py`, für alle Instrumente mit mindestens 10 Jahren Historie.
Alle Werte sind **historische Häufigkeiten**, keine Prognosen.

**Regime-Buckets** (gelten für alle Tabellen mit Basis `regime`): Abstand zum Allzeithoch
`0-2`, `2-5`, `5-10`, `10-20`, `>20` % **und** realisierte 20-Tage-Vola `<12`, `12-18`, `18-25`, `>25` %.
Basis `regime` = nur historische Tage, die in beiden Buckets mit dem heutigen Tag übereinstimmen.

### `touch_up.csv` / `touch_down.csv`

Anteil der historischen Tage, an denen ausgehend vom Schlusskurs der **Tageshöchstkurs** (up) bzw.
**Tagestiefstkurs** (down) innerhalb der nächsten N Handelstage die Schwelle mindestens einmal berührt hat.
Liefert die Quelle für frühe Jahre keine Hoch/Tief-Werte, wird der Schlusskurs verwendet.

| Spalte | Bedeutung |
|---|---|
| `name` | Instrument |
| `richtung` | `up` oder `down` |
| `schwelle_pct` | 3, 5, 7.5, 10, 12.5, 15, 20, 25, 30 |
| `horizont_tage` | 21, 42, 63, 84, 105, 126 Handelstage |
| `basis` | `alle` (seit Beginn), `seit2010`, `regime` |
| `wahrscheinlichkeit_pct` | Anteil der Starttage mit Berührung in % |
| `anzahl_tage` | Anzahl ausgewerteter Starttage (überlappende Fenster) |
| `anzahl_unabhaengige_episoden` | Anzahl nicht überlappender Fenster – das ist die eigentliche Stichprobengröße; unter ca. 20 ist der Wert wenig belastbar |

### `regime.csv`

Eine Zeile pro Instrument: `datum`, `schluss`, `abstand_ath_pct`, `abstand_52w_hoch_pct`, `abstand_52w_tief_pct`,
`sma50`, `sma200`, `ueber_sma200` (ja/nein), `rsi14` (Wilder), `vol_20t`, `vol_60t` (annualisiert, %),
`vol_perzentil_10j` (Rang der heutigen 20-Tage-Vola unter allen Tagen der letzten 10 Jahre, 0–100),
`drawdown_pct` (Abstand zum höchsten Schlusskurs), `perf_1w_pct` / `perf_1m_pct` / `perf_3m_pct`
(5 / 21 / 63 Handelstage), `bucket_ath`, `bucket_vol`.

### `drift.csv`

Verteilung der Rendite (Schluss zu Schluss, in %) nach `horizont_tage` 21 / 63 / 126 für `basis` `alle`
und `regime`: `p5_pct`, `p25_pct`, `p50_pct`, `p75_pct`, `p95_pct`, `mittelwert_pct`, `anzahl_tage`,
`anzahl_unabhaengige_episoden`.

Links: [touch_up.csv](https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/touch_up.csv) ·
[touch_down.csv](https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/touch_down.csv) ·
[regime.csv](https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/regime.csv) ·
[drift.csv](https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/drift.csv)

## Instrumente und Raw-Links

Basis: `https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/` + Dateiname

- Übersicht: https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/summary.csv
- Verzeichnis: https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/instrumente.csv
- Letzter Lauf: https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/updated.txt
- Fehlerprotokoll: https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/errors.log

| Kategorie | Instrument (Symbol) | Datei |
|---|---|---|
| Index | DAX (^GDAXI) | [dax.csv](https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/dax.csv) |
| Index | MDAX (^MDAXI) | [mdax.csv](https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/mdax.csv) |
| Index | TecDAX (^TECDAX) | [tecdax.csv](https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/tecdax.csv) |
| Index | Euro Stoxx 50 (^STOXX50E, ab 2007) | [eurostoxx50.csv](https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/eurostoxx50.csv) |
| Index | S&P 500 (^GSPC) | [sp500.csv](https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/sp500.csv) |
| Index | Nasdaq 100 (^NDX) | [nasdaq100.csv](https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/nasdaq100.csv) |
| Index | Dow Jones (^DJI) | [dowjones.csv](https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/dowjones.csv) |
| Index | Nikkei 225 (^N225) | [nikkei225.csv](https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/nikkei225.csv) |
| Index | SMI (^SSMI) | [smi.csv](https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/smi.csv) |
| Index | CAC 40 (^FCHI) | [cac40.csv](https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/cac40.csv) |
| Index | FTSE 100 (^FTSE) | [ftse100.csv](https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/ftse100.csv) |
| Index | Hang Seng (^HSI) | [hangseng.csv](https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/hangseng.csv) |
| Volatilität | VIX (^VIX) | [vix.csv](https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/vix.csv) |
| Volatilität | VXN (^VXN) | [vxn.csv](https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/vxn.csv) |
| Volatilität | VIX9D (^VIX9D) | [vix9d.csv](https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/vix9d.csv) |
| Volatilität | VIX3M (^VIX3M) | [vix3m.csv](https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/vix3m.csv) |
| Volatilität | MOVE, Anleihen-Vola (^MOVE) | [move.csv](https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/move.csv) |
| Volatilität | Gold-Vola (^GVZ) | [gvz.csv](https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/gvz.csv) |
| Volatilität | Öl-Vola (^OVX) | [ovx.csv](https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/ovx.csv) |
| Volatilität | VHSI (^HSIL) | [vhsi.csv](https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/vhsi.csv) |
| Rohstoff | Gold (GC=F) | [gold.csv](https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/gold.csv) |
| Rohstoff | Silber (SI=F) | [silber.csv](https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/silber.csv) |
| Rohstoff | Brent (BZ=F) | [brent.csv](https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/brent.csv) |
| Devisen | EUR/USD (EURUSD=X) | [eurusd.csv](https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/eurusd.csv) |
| Devisen | USD/JPY (JPY=X) | [usdjpy.csv](https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/usdjpy.csv) |
| Devisen | EUR/CHF (EURCHF=X) | [eurchf.csv](https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/eurchf.csv) |
| Zins | US 10J Rendite (^TNX) | [us10y.csv](https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/us10y.csv) |
| Sektor-ETF | Banken Europa (EXX1.DE) | [sektor_banken.csv](https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/sektor_banken.csv) |
| Sektor-ETF | Autos Europa (EXV5.DE) | [sektor_autos.csv](https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/sektor_autos.csv) |
| Sektor-ETF | Technologie Europa (EXV3.DE) | [sektor_technologie.csv](https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/sektor_technologie.csv) |
| Sektor-ETF | Versicherungen Europa (EXH5.DE) | [sektor_versicherungen.csv](https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/sektor_versicherungen.csv) |
| Aktie | SAP (SAP.DE) | [sap.csv](https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/sap.csv) |
| Aktie | Siemens (SIE.DE) | [siemens.csv](https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/siemens.csv) |
| Aktie | Allianz (ALV.DE) | [allianz.csv](https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/allianz.csv) |
| Aktie | Rheinmetall (RHM.DE) | [rheinmetall.csv](https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/rheinmetall.csv) |
| Aktie | Deutsche Telekom (DTE.DE) | [telekom.csv](https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/telekom.csv) |
| Aktie | Nvidia (NVDA) | [nvidia.csv](https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/nvidia.csv) |
| Aktie | Microsoft (MSFT) | [microsoft.csv](https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/microsoft.csv) |
| Aktie | Apple (AAPL) | [apple.csv](https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/apple.csv) |

## Bekannte Lücken

Diese Indizes fehlen, weil es keine kostenlose Quelle gibt, die automatischen Abruf **und** öffentliche
Weitergabe erlaubt (geprüft am 28.11.2026). Das Skript versucht sie bei jedem Lauf weiter bei Yahoo/stooq;
sobald dort Daten erscheinen, entstehen `eurostoxx_banks.csv`, `vstoxx.csv`, `vdax_new.csv`, `nikkei_vi.csv`, `vsmi.csv`.

| Index | Yahoo | Offizielle Quelle | Ergebnis |
|---|---|---|---|
| Euro Stoxx Banks (SX7E) | nur `SX7E.Z` mit max. 5 Tagen | STOXX: Historie nur mit Lizenz | weggelassen; Näherung: `sektor_banken.csv` (STOXX Europe 600 Banks ETF, nicht Euro Stoxx Banks) |
| VSTOXX (V2TX) | nicht vorhanden | STOXX bietet eine Textdatei an, die Nutzungsbedingungen (Stand 07.07.2026) verbieten aber automatischen Abruf, Speichern, Weitergabe und Nutzung in KI-Systemen | weggelassen |
| VDAX-NEW (V1X) | nicht vorhanden | wie VSTOXX (STOXX) | weggelassen |
| Nikkei VI | nicht vorhanden | Nikkei bietet CSV (ab 2023) an; Bedingungen verbieten Veröffentlichung auf Websites ohne Erlaubnis | weggelassen |
| VSMI | nicht vorhanden | SIX: nur mit Lizenz, Weitergabe untersagt | weggelassen |

stooq.com liefert derzeit für alle Symbole eine HTML-Seite statt CSV (vermutlich gesperrt oder nur mit Key);
der Fallback bleibt im Skript, greift aber aktuell nicht.

## Anleitung für Einsteiger: Workflow einmal manuell starten

1. Öffne das Repository auf GitHub (angemeldet als **brandonajunk-jpg**): https://github.com/brandonajunk-jpg/marktdaten
2. Klicke oben auf den Reiter **Actions**.
3. Wähle links den Workflow **Daten-Update** aus.
4. Rechts erscheint **Run workflow** → Branch `main` lassen → grünen Button **Run workflow** klicken.
5. Nach einigen Sekunden erscheint ein neuer Lauf in der Liste (gelber Punkt = läuft). Nach 1–3 Minuten:
   - **grüner Haken** = erfolgreich,
   - **rotes X** = Fehler: Lauf anklicken → Schritt aufklappen und die Meldung lesen.

So prüfst du, ob es geklappt hat:

- Auf der Startseite des Repos steht oben ein neuer Commit **„Daten-Update JJJJ-MM-TT“** (gibt es keine neuen Kurse,
  wird bewusst nicht committet – der Lauf ist trotzdem grün).
- Öffne https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/updated.txt – dort steht der Zeitpunkt
  des letzten Laufs mit Commit. Hinweis: raw-Links werden einige Minuten zwischengespeichert.
- In `data/errors.log` steht, was übersprungen wurde.

## Lokal ausführen

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt   # Windows: .venv\Scripts\pip install -r requirements.txt
.venv/bin/python fetch.py                   # voller Lauf
.venv/bin/python fetch.py --schnell         # nur letzte Handelstage
```

Technik: höchstens etwa eine Anfrage pro Sekunde je Domain. Eigene Anfragen (stooq) senden den
User-Agent `marktdaten/1.1 (+https://github.com/brandonajunk-jpg/marktdaten)`; `yfinance` verwendet seine
eigene Browser-Kennung, ohne die Yahoo nicht antwortet.
