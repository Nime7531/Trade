# ISIN-Quellen für US-Titel – Recherche-Ergebnis

Stand: 25.12.2026, recherchiert von Wuschel (Nico Meyers Muse) im Auftrag von Nico/Muse.

## Kurzfazit
Keine einzelne kostenlose Quelle liefert für alle US-notierten Stammaktien, ETFs, Vorzugsaktien und ADRs zuverlässig Ticker+Börse → ISIN (Lizenzgründe: ISIN/CUSIP sind Drittidentifikatoren). Praktikabelste günstige Kombination:
1. Nasdaq Trader Symbol Directory als tägliches Universum (haben wir bereits)
2. EODHD ID-Mapping-API als ISIN-Quelle (Plan-Endpunkt im Trial verifizieren)
3. OpenFIGI kostenlos als Validierung/stabiler Schlüssel (gibt selbst keine ISIN zurück)
4. SEC EDGAR für CIK/Emittentenabgleich (läuft bereits)

## Kostenlose Quellen
- **OpenFIGI:** ISIN/CUSIP/Ticker → FIGI, Ticker, MIC, Typ; keine ISIN-Ausgabe. Kostenlos, mit Key 250 Req/Min à 100 Jobs. FIGI offener Standard (MIT).
- **Nasdaq Trader:** keine ISIN, täglich, kostenlos, Nutzungsbedingungen eher persönlich.
- **SEC EDGAR:** keine ISIN; 13F-Liste hat CUSIP ohne Ticker, quartalsweise.
- **GLEIF ISIN-LEI:** nur ISIN→LEI, kein Ticker.
- **ESMA FIRDS / Deutsche Börse:** ISIN nur für EU-/Xetra-Teilmenge, nur Validierung.
- **Wikidata:** CC0, aber sporadisch, unzureichend.

## Günstige kommerzielle Quellen
- **EODHD ID Mapping:** Symbol ↔ ISIN/CUSIP/FIGI/LEI/CIK, paginiert (max. 1.000/Request). Personal ab 19,99 €/Monat; welcher Plan den Endpunkt enthält, ist nicht dokumentiert – im Trial prüfen.
- **Financial Modeling Prep:** Profil mit ISIN/CUSIP/CIK/Börse, Starter 29 $/Monat (19 $ bei Jahreszahlung), Personal Use.
- **Twelve Data:** ISIN-Werte nur mit Add-on, voraussichtlich zu teuer.
- **Cboe BZX / Interactive Brokers:** zu schmal bzw. keine Bulk-Liste.

## Wichtiger Baustein
US-ISIN = Ländercode + CUSIP (Positionen 3–11) + Luhn-Prüfziffer. Mit verlässlicher CUSIP ist die ISIN berechenbar; Ländercode darf aber nicht blind als „US“ angenommen werden (ADRs i. d. R. US-ISIN, ausländische Stammaktien mit US-Listing ggf. Heimat-ISIN). Rückprüfung per OpenFIGI.

## Empfehlung
- Stufe 1 kostenlos: Nasdaq-Universum + OpenFIGI (Ticker+MIC → FIGI/Typ) + SEC-CIK.
- Stufe 2 günstig bezahlt: EODHD ID Mapping paginiert abrufen und joinen; vorher im Trial Plan, Trefferquote je Wertpapiertyp und Call-Kosten prüfen. Alternative: FMP Starter.
- Validierung: Prüfziffer + eingebettete CUSIP, Stichproben per OpenFIGI, Konflikte in manuelle Queue.
- Lizenzwarnung: günstige Pläne = persönliche Nutzung; kommerzielle Nutzung/Weitergabe braucht kommerzielle Lizenz (ggf. auch CUSIP-Lizenz).

## Technischer Abgleich
- Interne Instrument-ID als Primärschlüssel, niemals Ticker; Listings und Identifikatoren getrennt, je mit Quelle und Zeitpunkt.
- Matching: exakte ISIN > CUSIP > Composite-FIGI > Ticker+MIC+Typ; Namen nur als Vorschlag.
- Ticker roh + normalisiert speichern; Suffixe nie blind abschneiden.
- Mehrfachnotierungen: ein Instrument, mehrere Listings; ADR ≠ Heimataktie; Aktienklassen = verschiedene ISINs unter einer CIK.
- Ticker-Wechsel per Tages-Diff, Gültigkeitszeiträume pflegen, alte ISINs historisch markieren.

## Entscheidungen von Nico (25.12.2026)
- Persönliche Nutzung, keine kommerzielle Nutzung.
- Keine OTC-Werte, nur börsennotierte US-Werte.
- Wuschel konkretisiert daraufhin die Empfehlung auf eine konkrete Quelle mit Testplan.

## Quellen
- https://www.openfigi.com/api/documentation
- https://www.openfigi.com/about/faq
- https://www.sec.gov/rules-regulations/staff-guidance/official-list-section-13f-securities
- https://eodhd.com/pricing?period=year
- https://site.financialmodelingprep.com/how-to/how-to-map-public-company-identifiers-cik-isin-cusip-using-a-free-api
- https://twelvedata.com/docs/market-data

## Konkretisierung (Wuschel, 25.12.2026, persönliche Nutzung, keine OTC-Werte)

**Empfohlene Quelle: EODHD ID Mapping.** Zielplan Fundamentals Data Feed 59,99 €/Monat bzw. 599,90 €/Jahr, 100.000 Calls/Tag. Einzige günstige Quelle mit ISIN/CUSIP/FIGI/LEI/CIK in beiden Richtungen und Bulk-Abruf über US-Exchange-Filter (max. 1.000/Request, ~50 Seiten).

Unsicherheiten, die der Test klären muss: Doku nennt nicht, welcher Plan den Endpunkt enthält (evtl. reicht EOD Historical 19,99 €/Monat oder sogar Free mit 20 Calls/Tag + 500 Welcome-Bonus); Call-Preis nicht dokumentiert; Trefferquote je Wertpapiertyp unbekannt; Doku-Inkonsistenz bei Antwortfeldern; Billing-Hinweis, Daten nach Abo-Ende zu löschen (AGB prüfen) – Mapping hängt an laufendem Abo.

Reihenfolge: erst EODHD-Support schriftlich fragen (Plan + Call-Preis), dann kostenlos testen, dann ggf. ein Monat EOD Historical, nur bei 403 ein Monat Fundamentals. Kein Jahresabo vor bestandenem Test. Testkosten 0–79,98 €.

**Testplan:** Stichprobe 300 Werte mit festem Seed (100 Stammaktien, 50 ADRs, 50 ETFs, 50 Vorzüge, 30 SPACs, 20 Units/Warrants) inkl. Anker mit bekannter ISIN (Apple, Alphabet A/C, Berkshire B, Alibaba, TSMC, ASML, SPY, QQQ). Call-Preis per Verbrauchsmessung ermitteln, dann Bulk ziehen und Stichprobe joinen, OpenFIGI-Rückprüfung. Erfolgskriterien: Trefferquote ≥98 % Stammaktien/ETFs, ≥95 % ADRs, ≥90 % Vorzüge/SPACs; Prüfziffer 100 %; Anker 100 %.

**Vollabruf:** US-Filter paginieren, Rohdaten mit Zeitstempel, Join aufs Nasdaq-Universum, Treffer/Nicht-Treffer/Konflikte getrennt, Konflikte nie still überschreiben. Refresh: Universum täglich, EODHD-Vollabruf wöchentlich.

**Alternative:** Financial Modeling Prep Starter (29 $/Monat, 19 $ jährlich), gleicher Testplan mit Pro-Symbol-Calls. Entscheidungsregel: EODHD besteht → Jahresabo im günstigsten nachgewiesenen Plan; sonst FMP einen Monat testen.

Nico hat am 25.12.2026 entschieden, die EODHD-Testphase erst mal zurückzustellen – ISIN ist nicht dringend.
