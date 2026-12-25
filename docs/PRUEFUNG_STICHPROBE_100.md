# Stichprobenprüfung 100 Unternehmen – Pipeline vs. Veröffentlichung, 25.12.2026

## Verfahren
- Grundgesamtheit: 4.885 Emittenten (Stammaktien/ADRs mit CIK, ein Listing je CIK) aus dem US-Universum Welle 1.
- Geschichtete Zufallsstichprobe nach Börse/Typ, Seed **20261225**, reproduzierbar: NASDAQ Stammaktie 60, NYSE Stammaktie 33, NASDAQ ADR 4, NYSE ADR 3.
- Pipeline-Werte: `pipeline/edgar_prototype.py`-Logik (companyfacts, dominante Berichtswährung, TTM), Kennzahlen Umsatz/Nettogewinn/EPS/CFO TTM, Bilanzsumme, Eigenkapital.
- Unabhängiger Gegencheck: Werte direkt aus den Financial-Statements-R-Dateien des jüngsten 10-K/10-Q/20-F/40-F (SEC Archives). TTM aus Filing-Spalten konstruiert: Geschäftsjahr + YTD aktuell − YTD Vorjahr; Bilanz aktuellste Spalte. Nicht dieselbe Extraktion wie die Pipeline.
- Bulk-Ingest (`data/pipeline/facts/`) war noch leer, daher Cache + Einzelabrufe, max. ca. 4–5 Req/Sek., User-Agent deklariert.
- Detaildaten: `PRUEFUNG_STICHPROBE_100.csv` (600 Zeilen = 100 Unternehmen × 6 Kennzahlen, mit Accession je Filing).

## Übereinstimmungsquoten (exakt <0,5 % plus Rundung <2 %, an prüfbaren Fällen)
| Kennzahl | prüfbar | exakt | Rundung | Quote | Pipeline-Fehler | erklärbar | Prüfungs-Artefakt | ungeklärt | nicht prüfbar |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Umsatz TTM | 66 | 21 | 18 | 59 % | 23 | 4 | 0 | 0 | 34 |
| Nettogewinn TTM | 71 | 5 | 9 | 20 % | 50 | 3 | 1 | 3 | 29 |
| Bilanzsumme | 89 | 84 | 1 | 96 % | 0 | 3 | 0 | 1 | 11 |
| Eigenkapital | 44 | 37 | 1 | 86 % | 0 | 6 | 0 | 0 | 56 |
| CFO TTM | 73 | 66 | 1 | 92 % | 0 | 1 | 1 | 4 | 27 |
| EPS verwässert TTM | 33 | 3 | 4 | 21 % | 22 | 2 | 2 | 0 | 67 |

„Nicht prüfbar“ heißt überwiegend: Filing-Wert per Label-Parser nicht gefunden (v. a. Eigenkapital/EPS-Labels) oder Pipeline ohne Wert. Das ist eine Grenze des Prüfungsverfahrens, kein Pipeline-Fehler – aber auch keine Bestätigung.

## Hauptbefund: systematischer TTM-Fehler bei GuV-Größen
Die Pipeline summiert für nicht-kumulative Flussgrößen (Umsatz, Nettogewinn, EPS) die letzten vier Quartalsfakten. Unternehmen taggen Q4 aber nicht als eigenes Quartal – es gibt nur Q1/Q2/Q3 plus Geschäftsjahr. Die letzten vier Quartale sind daher Q3 Vorjahr + Q1 + Q2 + Q3 laufendes Jahr statt Q4 Vorjahr + Q1–Q3. Betroffen: 58 von 60 Umsatz-TTM, 72 von 74 Nettogewinn-TTM, 65 von 68 EPS-TTM in der Stichprobe (Quartalslücke >120 Tage zwischen erstem und zweitem Quartal).
- Beim Umsatz ist der Fehler oft klein (stabile Quartale), 23 Fälle ≥2 % Abweichung.
- Beim Nettogewinn/EPS ist er oft groß bis vorzeichenverkehrend, z. B. DOCN Pipeline 167,0 Mio. vs. Filing 34,3 Mio.; CAR +294 Mio. vs. −828 Mio.; OIS +12,0 Mio. vs. −107,1 Mio.; HTZ +31 Mio. vs. −347 Mio.
- CFO ist nicht betroffen (kumulative Logik FY+YTD−YTD Vorjahr, 92 % Quote), Bilanzsumme/Eigenkapital auch nicht (Stichtagswerte, 96 %/86 %).

Fix: GuV-TTM wie Cashflow über Geschäftsjahr + YTD aktuell − YTD Vorjahr rechnen (oder Q4 = GJ − 9M ableiten und Quartale auf Lückenlosigkeit prüfen: Abstand der Quartalsenden ≤120 Tage, sonst Grundcode). Danach Stichprobe wiederholen; erwartete Quote dann im Bereich CFO/Bilanz.

## Weitere Ursachen
- Erklärbar Währung: 20-F-Werte, bei denen die Pipeline die USD-Convenience-Translation nimmt, das Filing aber Berichtswährung zeigt (LX, MAAS, NCI; Verhältnis ca. 0,13). Kein Rechenfehler, aber Währung muss je Wert mitgeführt und im Dashboard angezeigt werden.
- Erklärbar Tag-Semantik Eigenkapital: Pipeline inkl. Minderheiten, Filing-Zeile nur Muttergesellschaft (SPG, REG, TCI, XE, UNM). Entscheidung nötig, welche Definition ins Scoring geht – einheitlich, nicht gemischt.
- Erklärbar Periodenwahl: Pipeline Jahreswert vs. Filing TTM bei Banken/Sonderfällen (HFBL Umsatz = Zinsertrag-Tag vs. Gesamtertrag im Filing).
- Prüfungs-Artefakte: Skalierung „in thousands/millions“ und EPS-Label traf Aktienzahl (je 1–2 Fälle) – Fehler des Prüfungs-Parsers, nicht der Pipeline.
- Ungeklärt (8 Fälle, manuell prüfen): SSM/PEW/REG/PPL CFO, MAAS/CSIQ/SPG Nettogewinn, PPL Bilanzsumme 2,2 % (Periodenwahl 2026-03-31 vs. jüngstes Filing).

## Empfehlungen
1. TTM-Fix wie oben, plus Lücken-Guard als Quality-Gate; Anker-Ergebnisse danach neu erzeugen (Umsatz/Nettogewinn/EPS der 50 Anker sind betroffen).
2. Eigenkapital-Definition festlegen (mit/ohne Minderheiten) und in `metric_definitions_v1.yaml` verankern.
3. Berichtswährung je Kennzahl ausgeben, USD-Convenience-Translation bei 20-F kennzeichnen.
4. Banken-Umsatz-Tag prüfen (Zinsertrag ≠ Gesamtertrag).
5. Nach Fix: Stichprobe mit gleichem Seed wiederholen und Quoten vergleichen; EPS/Eigenkapital-Prüfbarkeit über bessere Label-Listen erhöhen.
