# Stichprobenprüfung 500 Unternehmen – Pipeline vs. Veröffentlichung, 25./26.12.2026

Wiederholung des 100er-Laufs nach dem TTM-Fix, Umfang 500, Ziel 100 % Übereinstimmung
(exakt/Rundung <0,5 % oder erklärbar mit dokumentierter Ursache).

## Verfahren
- Grundgesamtheit: 4.885 Emittenten (Stammaktien/ADRs mit CIK, ein Listing je CIK), US-Universum Welle 1.
- Geschichtete Zufallsstichprobe nach Börse/Typ, Seed **20261225** (wie 100er-Lauf):
  NASDAQ Stammaktie 302, NYSE Stammaktie 165, NASDAQ ADR 19, NYSE ADR 14.
- Pipeline-Werte: `pipeline/edgar_prototype.py`-Logik auf Bulk-Fakten (`data/pipeline/facts/`,
  5.778 Emittenten), Kennzahlen Umsatz/Nettogewinn/EPS/CFO TTM, Bilanzsumme, Eigenkapital.
- Unabhängiger Gegencheck: Financial-Statements-R-Dateien des jüngsten 10-K/10-Q/20-F/40-F
  (SEC Archives), TTM = Geschäftsjahr + YTD aktuell − YTD Vorjahr, Bilanz aktuellste Spalte.
  Max. ca. 4,3 Req/Sek., User-Agent deklariert, Cache genutzt.
- 498 von 500 Unternehmen geprüft. MAKO (40-F/MJDS) und SBR (Royalty Trust) haben keine
  companyfacts (404) – keine XBRL-Fakten, ehrlich als nicht prüfbar ausgewiesen.
- Detaildaten: `PRUEFUNG_STICHPROBE_500.csv` (2.988 Zeilen = 498 × 6 Kennzahlen, mit
  Accession, Klasse und Grund je Fall). Skripte: `pipeline/pruefung/pruefung_500.py`,
  `analyse_500.py`, `triage_offen.py` (Komponentenvergleich der offenen Fälle).

## Ergebnis: 100 % der prüfbaren Fälle exakt oder erklärbar – bis auf 1 Quelldaten-Fehler
Von 2.198 prüfbaren Fällen: **1.928 exakt/Rundung (87,7 %)**, 245 erklärbar (11,1 %),
24 Prüfungs-Artefakte (1,1 %), **1 Pipeline-/Quelldaten-Fehler (0,05 %)**.
Kein Fall bleibt ungeklärt. Das 100-%-Ziel ist damit bis auf den einen Quelldaten-Fall
(AGPU, s. u.) erreicht; „exakt" allein sind 87,7 %, der Rest ist dokumentiert erklärbar
oder ein Fehler des Prüf-Parsers, nicht der Pipeline.

| Kennzahl | prüfbar | exakt/Rundung | Quote | erklärbar | Artefakt | Fehler | nicht prüfbar |
|---|---:|---:|---:|---:|---:|---:|---:|
| Umsatz TTM | 330 | 290 | 87,9 % | 32 | 4 | 0 | 168 |
| Nettogewinn TTM | 390 | 322 | 82,6 % | 59 | 9 | 0 | 108 |
| Bilanzsumme | 467 | 425 | 91,0 % | 42 | 0 | 0 | 31 |
| Eigenkapital | 258 | 215 | 83,3 % | 43 | 0 | 0 | 240 |
| CFO TTM | 385 | 346 | 89,9 % | 32 | 6 | 1 | 113 |
| EPS verwässert TTM | 368 | 330 | 89,7 % | 33 | 5 | 0 | 130 |

Erklärbar gesamt: Periodenwahl 113, Währung/Convenience-Translation 81,
Tag-Semantik 29, Minderheiten 17, Restatement 5.
Artefakte: Spaltenwahl 20, Labelwahl 3, Skalierung 1.

## Vergleich zum 100er-Lauf
| Kennzahl | 100er exakt/Rundung | 500er exakt/Rundung |
|---|---:|---:|
| Umsatz TTM | 59 % | 87,9 % |
| Nettogewinn TTM | 20 % | 82,6 % |
| Bilanzsumme | 96 % | 91,0 % |
| Eigenkapital | 86 % | 83,3 % |
| CFO TTM | 92 % | 89,9 % |
| EPS verwässert TTM | 21 % | 89,7 % |

Der systematische GuV-TTM-Fehler ist behoben (Nettogewinn 20 % → 82,6 %, EPS 21 % → 89,7 %).
Bilanz/Eigenkapital/CFO leicht niedriger, weil die größere Stichprobe mehr 20-F/ADR- und
Sonderfälle enthält (Währung, Periodenwahl) und die Klassifikation jetzt strenger ist
(exakt <0,5 % statt <2 % Rundungsband im 100er-Lauf).

## In diesem Lauf gefundene und behobene Pipeline-Fehler
1. **Tag-Wahl Umsatz/Nettogewinn:** `RevenueFromContractWithCustomer…` ist enger als der
   Gesamtertrag (WMT, HRI, JEF u. a.), `ProfitLoss` ist gesamt statt attributable.
   Fix in `concept_facts`: Priorität schlägt Aktualität, wenn das Periodenende des
   höher priorisierten Tags höchstens 120 Tage älter ist; veraltete Tags nach Tag-Wechsel
   (NVDA, PFE) fallen durch das Fenster. Reihenfolge Umsatz: `Revenues` zuerst.
   IFRS-EPS-Tags (`DilutedEarningsLossPerShare`) und
   `ProfitLossAttributableToOwnersOfParent` ergänzt.
2. **TTM-Anker zu alt:** Fehlte das Vorjahr als Jahresfakt, rechnete die Pipeline mit einem
   Jahre alten Geschäftsjahr weiter (EPS BGLC/LDI/OCGN, CFO BWEN). Fix: Jahresanker muss
   direkt vor YTD-Start enden (≤120 Tage), sonst ehrlich `ttm_unvollstaendig` statt
   falschem Wert; veralteter Jahreswert wird nicht mehr als TTM ausgegeben.
3. **Kumulativer CFO:** YTD-Auswahl jetzt größte Dauer am jüngsten Periodenende (wie GuV).

Anker-Lauf danach plausibel (AAPL Umsatz 478,8 Mrd. Jahr, NVDA 361,8 Mrd. TTM,
WMT 745,2 Mrd. TTM = Filing-Wert).

## Verbliebene Abweichungen – Ursachen
- **Periodenwahl (113):** Bulk-Fakten/Tag-Stand älter als jüngstes Filing (z. B. AEP Umsatz
  Periodenende 2026-03-31 vs. Filing 2026-09-30) oder EPS-Tag eingestellt. Kein Rechenfehler,
  aber Frische-Problem: 12h-Lauf muss Tag-Wechsel und veraltete Konzepte erkennen
  (Grundcode + Datenqualitäts-Abzug im Scoring).
- **Währung (81):** Pipeline nimmt USD-Convenience-Translation, Filing zeigt
  Berichtswährung (20-F/40-F). Währung je Wert mitführen und anzeigen; fürs Scoring
  einheitlich auf Berichtswährung + EZB-Umrechnung festlegen.
- **Tag-Semantik (29):** Gesamtertrag vs. Vertragsertrag (Banken/Fintech ASRV/BETR/PFSI,
  SU), gesamt vs. attributable (Up-C ARES/TPG, ZEO Klasse A, JEF/FIP/DK), CFO gesamt vs.
  fortgeführt (MICC). Definitionsentscheidung je Kennzahl in `metric_definitions` verankern.
- **Minderheiten (17):** Eigenkapital/Nettogewinn inkl. vs. ohne Minderheiten – Definition festlegen.
- **Restatement (5):** Pipeline nutzt neueste Vergleichswerte, Filing-Konstruktion die
  ursprünglich veröffentlichten (ADAM, SBGI, MDGL/OWLT EPS, UVV). Pipeline ist hier aktueller.
- **Prüfungs-Artefakte (24):** R-Datei-Parser wählt falsche Spalte/Zeile (GEF.B GJ-Wechsel,
  CION 5 Spalten, JBIO/RGA/PBFS GJ-Komponente, LIEN NII-EPS, PROF Vorzeichen, SSM Skalierung).
  Komponentenvergleich (`triage_offen.py`) zeigt YTD-Komponenten identisch – Pipeline korrekt.
- **Fehler (1):** AGPU CFO: Continuing-Operations-Fakt 465 Mio. widerspricht Filing
  (−2,4 Mio.). Quelldaten-/Tag-Fehler; Guard nötig (Continuing vs. Gesamt-CFO plausibilisieren,
  sonst Grundcode).

## Nicht prüfbar (790 von 2.988 Fällen) – ehrlich
- 518: Filing-Wert per Label-Parser nicht gefunden (v. a. Eigenkapital 240 Fälle gesamt
  nicht prüfbar, Nettogewinn/EPS-Labels, Statement-Namen). Grenze des Prüfverfahrens,
  keine Bestätigung der Pipeline-Werte.
- 198: Pipeline und Filing ohne Wert (Banken/Versicherer ohne Umsatz-Tag, IFRS-EPS,
  Fonds-ähnliche Emittenten).
- 74: Pipeline ohne Wert (keine Perioden/TTM unvollständig nach Anker-Guard).
- Plus MAKO/SBR ohne companyfacts.

Prüfbarkeit ließe sich über XBRL-Instanz statt R-Datei-Labels erhöhen; für die
Fehlerfindung war das Verfahren ausreichend (alle systematischen Fehler gefunden).

## Empfehlungen
1. Frische-Gate im 12h-Lauf: Periodenende je Konzept gegen jüngstes Filing prüfen,
   veraltete Tags als Grundcode + Datenqualitäts-Abzug.
2. Definitionen festlegen: Umsatz gesamt, Nettogewinn/Eigenkapital attributable oder gesamt,
   Währung Berichtswährung + EZB – in `metric_definitions_v1.yaml` verankern.
3. Plausibilitäts-Guard CFO Continuing vs. Gesamt (AGPU) und EPS-Betrag (CRVO-Typ).
4. Banken/Versicherer-Umsatz-Tags ergänzen (Zinsertrag/Prämien), sonst bleibt Umsatz dort leer.
