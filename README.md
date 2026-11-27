# marktdaten

Dieses Repository lädt **jeden Werktag automatisch** (Mo–Fr, 06:30 UTC) die komplette verfügbare
Tageshistorie wichtiger Börsen- und Volatilitätsindizes und speichert sie als CSV-Dateien im Ordner `data/`.
Die Dateien sind öffentlich und können z. B. von einem KI-Assistenten direkt über `raw.githubusercontent.com` gelesen werden.

Quelle ist Yahoo Finance (über `yfinance`), als Fallback stooq.com. Es werden nur öffentliche Marktdaten verwendet,
keine API-Keys, keine persönlichen Daten. Keine Anlageberatung – die Daten können Lücken oder Fehler enthalten.

## Dateien

| Datei | Inhalt |
|---|---|
| `fetch.py` | Python-Skript, das alle Kurse lädt und die CSV-Dateien schreibt |
| `requirements.txt` | Benötigte Python-Bibliotheken |
| `.github/workflows/update.yml` | Automatischer Ablauf (GitHub Actions) |
| `data/<name>.csv` | Tageskurse je Index: `Datum,Open,High,Low,Close,Volume` – Datum `YYYY-MM-DD`, aufsteigend, Dezimalpunkt |
| `data/summary.csv` | Eine Zeile pro Index mit Kennzahlen (siehe unten) |
| `data/updated.txt` | Zeitstempel (UTC) des letzten Laufs |
| `data/errors.log` | Symbole, die beim letzten Lauf nicht geladen werden konnten |

Bei vielen Indizes ist `Volume` 0, weil Yahoo für Indizes kein Volumen liefert.

## Spalten von `summary.csv`

| Spalte | Bedeutung |
|---|---|
| `name` | Kurzname = Dateiname in `data/` |
| `symbol` | Verwendetes Symbol bei der Quelle |
| `quelle` | `yahoo` oder `stooq` |
| `letztes_datum` | Datum des letzten Schlusskurses |
| `schluss` | Letzter Schlusskurs |
| `veraenderung_1t_pct` | Veränderung zum Vortag in % |
| `hoch_52w` | Höchster Kurs der letzten 52 Wochen (365 Kalendertage) |
| `abstand_52w_hoch_pct` | Abstand des Schlusskurses zum 52-Wochen-Hoch in % |
| `allzeithoch` | Höchster Kurs der gesamten verfügbaren Historie |
| `abstand_ath_pct` | Abstand des Schlusskurses zum Allzeithoch in % |
| `realisierte_vol_20t` / `_30t` / `_60t` | Realisierte Volatilität über die letzten 20/30/60 Handelstage, annualisiert in %: Standardabweichung der Log-Renditen der Schlusskurse × √252 × 100 |

## Raw-Links

Basis: `https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/`

- Übersicht: https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/summary.csv
- Letzter Lauf: https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/updated.txt
- Fehlerprotokoll: https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/errors.log

Aktienindizes:

- DAX (^GDAXI): https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/dax.csv
- MDAX (^MDAXI): https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/mdax.csv
- TecDAX (^TECDAX): https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/tecdax.csv
- Euro Stoxx 50 (^STOXX50E): https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/eurostoxx50.csv
- Euro Stoxx Banks (^SX7E): https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/eurostoxx_banks.csv *(derzeit nicht verfügbar)*
- S&P 500 (^GSPC): https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/sp500.csv
- Nasdaq 100 (^NDX): https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/nasdaq100.csv
- Dow Jones (^DJI): https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/dowjones.csv
- Nikkei 225 (^N225): https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/nikkei225.csv
- SMI (^SSMI): https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/smi.csv
- CAC 40 (^FCHI): https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/cac40.csv
- FTSE 100 (^FTSE): https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/ftse100.csv
- Hang Seng (^HSI): https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/hangseng.csv

Volatilitätsindizes:

- VIX (^VIX): https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/vix.csv
- VXN (^VXN): https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/vxn.csv
- VHSI (^HSIL): https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/vhsi.csv
- VSTOXX, VDAX-NEW, Nikkei VI, VSMI: *derzeit weder bei Yahoo noch bei stooq abrufbar* – das Skript versucht sie
  bei jedem Lauf erneut; sobald eine Quelle Daten liefert, erscheinen `vstoxx.csv`, `vdax_new.csv`, `nikkei_vi.csv`, `vsmi.csv`.

## Anleitung für Einsteiger: Workflow einmal manuell starten

1. Öffne das Repository auf GitHub: https://github.com/brandonajunk-jpg/marktdaten
2. Klicke oben auf den Reiter **Actions**.
3. Wähle links den Workflow **Daten-Update** aus.
4. Rechts erscheint **Run workflow** → Branch `main` lassen → grünen Button **Run workflow** klicken.
5. Nach einigen Sekunden erscheint ein neuer Lauf in der Liste (gelber Punkt = läuft). Nach 1–3 Minuten:
   - **grüner Haken** = erfolgreich,
   - **rotes X** = Fehler: Lauf anklicken → Schritt aufklappen und die Meldung lesen.

So prüfst du, ob es geklappt hat:

- Auf der Startseite des Repos steht oben ein neuer Commit **„Daten-Update JJJJ-MM-TT“** (gibt es keine neuen Kurse,
  wird bewusst nicht committet – der Lauf ist trotzdem grün).
- Öffne https://raw.githubusercontent.com/brandonajunk-jpg/marktdaten/main/data/updated.txt – dort steht der Zeitpunkt des
  letzten Laufs mit Commit. Hinweis: raw-Links werden einige Minuten zwischengespeichert.
- In `data/errors.log` steht, welche Symbole übersprungen wurden.

## Lokal ausführen

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt   # Windows: .venv\Scripts\pip install -r requirements.txt
.venv/bin/python fetch.py                   # Windows: .venv\Scripts\python fetch.py
```
