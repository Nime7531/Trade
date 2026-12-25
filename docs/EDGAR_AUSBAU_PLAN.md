# EDGAR-Ausbau auf alle Phase-1-Unternehmen – Wuschels Plan, 25.12.2026

Sprung 50 Anker → ca. 5.500–6.000 operative Emittenten mit CIK ist kein Mengen-, sondern ein Datenqualitätsproblem.

## Skalierung
Erstlauf Bulk-Archiv (ca. 1,4 GB, Download/Filter 10–30 Min.), Einzelabrufe nur Nachzügler. Cache: Roharchiv mit Datum+Hash (letzte 4 Stichtage), Fakten Parquet, Statements/Kennzahlen DuckDB, gesamt unter 10 GB. 12h-Läufe inkrementell über Tagesindex/Atom, nur betroffene Emittenten; wöchentlich Bulk-Diff als Sicherheitsnetz. Max. 5 Req/Sek., Backoff, Obergrenze 2.000 Einzelabrufe/Lauf. Ziele: Erstlauf <1h, 12h-Lauf <15 Min., Wochenabgleich <30 Min. Parallel nur Parsen, nicht Abrufen.

## Datenqualität
Tag-Divergenz: priorisierte Tag-Listen, Divergenz-Bericht je Lauf (neue Tags erst nach Prüfung), Konsistenzregeln (Bilanzidentität 1 %, Bruttogewinn ≤ Umsatz, EPS×Aktien plausibel). Währung je Fakt behalten, Umrechnung erst Kennzahlen-Schicht (Bilanz Stichtag, GuV Durchschnitt, EZB). Dual-Class: Marktkap. Summe aller Klassen. ADR-Ratio Pflichtfeld, ohne Ratio kein KGV je ADS.
Sondertypen eigene Sets: Banken (kein EV, tangible Book), Versicherungen (Prämien, Combined Ratio nur wo getaggt), REITs FFO nur belastbar sonst getrennt. Typisierung SIC+Heuristik+Korrekturliste versioniert.
Grundcodes verbindlich, jeder Fehlwert genau einer. Coverage-Ziele: Umsatz+Nettogewinn ≥95 %, CFO/Schulden+Cash/EPS ≥90 %, Aktienzahl ≥95 %.
Qualitäts-Gates (nicht publizieren bei Verstoß): Coverage-Einbruch >2 Punkte, >1 % Bilanzidentitäts-Verstöße, >50 neue Konsistenz-Flags ohne neues Filing, Kursabdeckung <99 %, neuer Tag >100 Emittenten ungeprüft.

## Bauplan
1. Universum/Typisierung (1 Wochenende)
2. Bulk-Ingest (1 Wochenende)
3. Statements/TTM alle (1–2 Wochenenden, schwierigster Schritt)
4. Sondertypen/ADR-Ratios/Dual-Class (1 Wochenende)
5. Kennzahlen/Scoring v1 (1 Wochenende)
6. 12h-Lauf/Gates + 2 Wochen Probebetrieb (1 Wochenende)
Gesamt 6–8 Wochenenden nebenbei oder 3–4 Wochen konzentriert. Härtetest-Anker mit Erwartungswerten, Eigenschaftstests (TTM, negative Nenner, kein Look-ahead, Idempotenz).

## Konfigurations-Prüfliste
Typ-Dimension je Kennzahl, Peer-Gruppen-Regel, Grundcodes je Kennzahl, Währung/Einheit, Aktienzahl-Quelle je Kennzahl, Leasing-Schalter, Zeitlogik/Aktualitätsgrenzen, Formelversion, Coverage-/Gate-Schwellen, Red-Flag-Liste. Konfiguration typ-/quellenneutral halten, damit EU-Emittenten später mit eigener Filing-Quelle dieselben Konzepte/Gates nutzen.
