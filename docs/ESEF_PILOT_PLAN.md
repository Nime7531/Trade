# ESEF-Pilot FR/ES/NL – Wuschels Bauplan, 25.12.2026

180 Emittenten (je Land 50 größte + 10 kleine Härtetest-Werte), Ziel Pipeline, nicht Abdeckung. Deutschland ausgeklammert (Nicos Entscheidung).

## Pilotliste/LEI
Nur operative Unternehmen, regulierte Märkte (Paris, Madrid/BME, Amsterdam), keine MTFs, Typenmischung Banken/Versicherungen/Immobilien erzwingen, Liste einfrieren/versionieren.
LEI-ISIN über GLEIF-API (kostenlos, 60 Req/Min.): große Werte nahe 100 % Treffer erwartet, kleine 85–95 %. Stufenleiter mit Grundcodes, Korrekturliste, später versionierte Tabelle mit Gültigkeitszeiträumen.

## Ingest
Jahres-Indexdateien filings.xbrl.org statt API-Seiten, letzte 3 Geschäftsjahre, ca. 540 Berichte. xBRL-JSON zuerst (flache Fakten, gleiche Tabelle wie EDGAR), Arelle erst für Anker/Register. Fallen: Periodenende Mitternacht Folgetag normalisieren, Zahlen als Strings/Skalierung testen. Downloads seriell mit Pausen, Cache mit Hash, Filed-Datum aus Index oder konservativ Periodenende+4 Monate, nie Abrufdatum. Index-Lückenquote je Land messen.

## Mapping
ifrs-full-Konzepte auf dieselbe Konzeptliste (Revenue, GrossProfit, ProfitLossFromOperatingActivities, ProfitLoss/AttributableToOwners, EPS, Assets/Equity/Cash/Borrowings/LeaseLiabilities, CFO/Capex/DividendsPaid). Erweiterungen nur über passenden Anker + Qualitätsflag, nie Name raten. Dimensionale Fakten ausschließen. Grundcodes wie EDGAR plus keine LEI, Index-Lücke, nur Einzelabschluss. Konsistenz: Bilanzidentität 1 %, Bruttogewinn ≤ Umsatz, Vorjahresabgleich, Skalierungsprüfung.

## Bauplan
1. Pilotliste/LEI (½ Wochenende) – 180 Emittenten LEI oder Grundcode.
2. Index-Ingest (1 Wochenende) – ≥95 % große Werte mindestens ein Bericht, idempotent.
3. Fakten/Statements (1 Wochenende) – Kernpositionen ≥90 % große Werte, Grundcodes.
4. Anker/Arelle (1 Wochenende) – Anker-Anteile ausgewiesen, Hand-Stichprobe 10 Werte.
5. Kennzahlen/Jahres-Scoring (½–1 Wochenende) – EU-Peer-Gruppen getrennt, Datenfrische gekennzeichnet.
6. Pilotbericht/Entscheidung (½ Tag) – Register-Anbindung/EODHD ja/nein.
Gesamt 4–5 Wochenenden nebenbei. Fällt die 90-%-Abnahme, ist EODHD/Warten auf ESAP die ehrliche Alternative.
