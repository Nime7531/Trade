# Scoring-System Markt-Scanner – Wuschels Entwurf, 25.12.2026

Score ist ein Sieb, kein Orakel: sortiert 13.266 US- + 5.613 Xetra-Einträge auf eine Kandidatenliste, die Nico selbst prüft. Jede Zahl erklärbar (Kennzahl, Rohwert, Perzentil, Gewicht).

## Kategorien 1–100
1. Bewertung: EV/EBITDA, EV/Umsatz, KGV, FCF-Rendite, Dividendenrendite, Abstand eigene 5J-Spanne.
2. Qualität: ROIC, ROE, Margen, Cash Conversion, Accruals, Capex-Intensität.
3. Wachstum: Umsatz/EPS YoY + CAGR 3J, FCF-Wachstum, Aktienzahl-Veränderung.
4. Stabilität/Bilanz: Nettoverschuldung/EBITDA, Zinsdeckung, Current Ratio, Gewinnstabilität, positive Quartale, EK-Quote.
5. Momentum/Technik: Rendite 3/6/12M ohne letzten Monat, Abstand 200-Tage-Linie, Abstand 52W-Hoch, relative Stärke Sektor. Moderat gewichtet.
6. Kapitalallokation: Dividendenwachstum/Payout-Disziplin, Rückkaufbilanz, Aktienzahl-Veränderung. Keine Dividende wird nicht bestraft.
Risiko/Red Flags: Abzug + Veto, keine Kategorie.
Normierung: Perzentil innerhalb Sektor+Typ, winsorisieren 1./99., Kategorie = Median der Kennzahlen-Scores, Peer-Gruppe mind. 30. Absolute Schwellen und Rohwerte immer daneben anzeigen; Score ist relativ zum Markt am Stichtag.

## Gewichtung, Flags, Fehlwerte, Spezialtypen
Gesamt: Bewertung 25, Qualität 25, Wachstum 15, Stabilität 15, Momentum 10, Kapitalallokation 10. Profile: Value-Qualität (30/30) und Wachstum (Wachstum 30, Bewertung 15).
Red Flags Abzug (z. B. −5 Nettoverschuldung >4×, −5 negatives EK, −10 8-K 4.02), Veto (kein Filing >180 Tage, Kurs <1 $ bei Mini-Marktkap., Delisting, Going Concern).
Fehlwerte: Kategorie braucht ≥ Hälfte Kennzahlen, Unternehmen ≥4 von 6 Kategorien, nie Null/Mittelwert füllen, Datenqualitäts-Score anzeigen.
Banken/Versicherungen eigenes Kennzahlen-Set; REITs/BDCs/CEFs/MLPs getrennt; ETFs kein Unternehmens-Scoring; SPACs/Warrants/Vorzüge/Units Scanner-Ausschluss; ADRs wie Stammaktien mit Datenqualitäts-Abzug bei nur Jahresdaten.

## Code + AI
Code rechnet alles Zahlige reproduzierbar/versioniert. AI nur: Erklärung, Filing-Zusammenfassung, Anomalie-Prüfung, Kontext – immer mit Quelle, nie Zahlenlieferant, verändert nie Scores. Dashboard ohne AI vollständig funktionsfähig.

## Einstiegs-Logik, Alerts, Overview
Kernkandidat: Gesamt ≥75, Bewertung ≥70, Qualität ≥60, kein Veto, Datenqualität ≥70. Qualitäts-Rücksetzer: Qualität ≥80, Bewertung ≥60, ≥15 % unter 52W-Hoch, Momentum dreht. Günstig mit Katalysator: Bewertung ≥85, Stabilität ≥50, Ereignis 30 Tage. Momentum-Qualität: Qualität+Wachstum ≥70, Momentum ≥70, Bewertung ≥40.
Alerts nur Veränderungen je 12h-Lauf, eine Zusammenfassung, keine Auto-Trades.
Overview: eigenes Overview Standard (Index-Tageskurse EODHD + Marktbreite/Score-Verteilung), TradingView-Widget optional zweiter Tab.

## Validierung und Start
Nur point-in-time testen (Filed-Datum vor Stichtag), Benchmark, Kosten, Survivorship behandeln oder als Obergrenze kennzeichnen, Overfitting vermeiden (runde Gewichte, Regeln vorher festschreiben, zwei Testhälften, Out-of-Sample ab heute).
Scoring v1 sofort: 4 Kategorien Bewertung/Qualität/Stabilität/Momentum, Gewichte 35/35/20/10, nur Stammaktien/ADRs, Banken/Versicherungen eigenes Set, Red Flags/Veto/Datenqualität von Anfang an. Stufe 2: Wachstum/Kapitalallokation, Profile, REIT/BDC, AI-Erklärungen, historischer Test. Stufe 3: Xetra-Scoring, Schätzungen, Sektor-KPIs, Insider/Short Interest.
Merksätze: Scores sind relativ und erklärbar oder sie sind nichts. AI kommentiert, Code rechnet. Kein Backtest ohne Point-in-Time und Survivorship-Behandlung ist Beweis, sondern Werbung.
