# EU-Fundamentaldaten-Quellen – Wuschels Recherche, 25.12.2026

Europa hat kein EDGAR, aber ESEF: maschinenlesbar, verstreut, nur jährlich getaggt, keine zentrale API bis ESAP 2027. EU-Scoring = Jahresdaten-Basis, Halbjahre Lücke oder kommerziell zukaufen.

## ESEF
Seit GJ 2020/21: Jahresfinanzbericht XHTML, IFRS-Konzernabschluss Inline XBRL, vier Primärabschlüsse detailliert getaggt, Anhang nur blockgetaggt. Pflicht nur regulierte Märkte, nicht MTFs (Scale, Euronext Growth, First North). Nur IFRS-Konzernabschluss wird getaggt.
Zugriff: nationale OAMs, kein zentraler ESMA-Download. filings.xbrl.org als Index: öffentliche JSON-API ohne Schlüssel, ca. 16.000 ESEF-Filings, 19 Länder, xBRL-JSON-Fakten. Hinkt hinterher, Deutschland praktisch fehlend.
Qualität: ifrs-full-Taxonomie (wie ADRs), Erweiterungselemente über Ankerkonzept abbilden + Flag, Konsistenzregeln/Grundcodes wie EDGAR. Point-in-time: Veröffentlichung ≤4 Monate nach GJ-Ende, konservatives Verfügbarkeitsdatum Periodenende+4 Monate.

## Nationale Register
Kostenlos ja, bulk fast nirgends. Deutschland schwierigster Markt: keine API, Captchas, Auslesen untersagt. Frankreich AMF BDIF und Spanien CNMV brauchbar. Rest Suche/Einzeldownload. Register = Wahrheit/Notnagel, keine Skalierungsstrategie.
ESAP: zentrale EU-Plattform ab 10. Juli 2027, stufenweise bis 2030. Pipeline quellen-austauschbar bauen.

## Kommerziell
EODHD Fundamentals: 60+ Börsen inkl. Xetra/Euronext/Madrid/Warschau, 59,99 €/Monat bzw. 49,99 Jahreszahlung, kein belastbares Filed-Datum dokumentiert. FMP global erst Ultimate 139/99 $ – teuer. SimFin EU praktisch nicht vorhanden. LSEG/FactSet/Capital IQ außerhalb Rahmen.
ESEF = Wahrheit/Prüfung, EODHD = Lückenfüller.

## Empfehlung/Pilot
Reihenfolge: ESEF via filings.xbrl.org → Frankreich/Spanien Register → EODHD falls ohnehin gebucht → ESAP ab 2027.
Pilot: Frankreich/Spanien/Niederlande, je 50 größte + 10 kleine Werte. Arelle-Parser oder xBRL-JSON, ifrs-full-Mapping wie ADRs, LEI-ISIN-Zuordnung via GLEIF. Abnahme ≥90 % Kernpositionen bei großen Werten, Grundcodes, Hand-Stichprobe. Aufwand je ein Wochenende Ingest und Mapping.
EU-Scores als Jahres-Scoring kennzeichnen, Peer-Gruppen EU getrennt.
Lücken: Halbjahre ohne XBRL, keine Quartale, MTFs ohne ESEF, Deutschland blinder Fleck bis ESAP/kommerziell, Anhang blockgetaggt, Nicht-Euro-Währungen via EZB.
