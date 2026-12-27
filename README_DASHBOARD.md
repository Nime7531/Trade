# Dashboard — Daily Update

Statisches Dashboard für GitHub Pages (`index.html`) plus `data.json`.
Das Dashboard lädt beim Öffnen `data.json` und rendert daraus Kandidaten,
Score, Datenstand, News, Backtest und Koordination. Fehlt `data.json` oder
lädt sie nicht, greifen die in `index.html` eingebetteten Fallback-Daten.

## Tägliches Update (Daily Refresh)

1. `data.json` mit den neuen Werten überschreiben, `schema_version` nur bei
   Schema-Änderung erhöhen, `stand` auf das Refresh-Datum setzen.
2. Kandidaten je Segment (`kern`, `unterbewertet`, `neu`) als Papierliste
   eintragen: `ticker` und `score`. Leere Segmente ehrlich leer lassen.
3. `datenstand`, `news.eintraege` und `koordination` aktualisieren.
4. Backtest-Werte nur mit Warnhinweis ändern; Überschuss in Prozentpunkten.
5. Commit und Push ins Repo `Nime7531/Trade`, GitHub Pages veröffentlicht
   `index.html` und `data.json` aus demselben Verzeichnis.
6. Fallback in `index.html` gelegentlich mitziehen, damit die Datei auch
   ohne `data.json` einen aktuellen Stand zeigt.

## Regeln

Keine Kaufempfehlung, Papierliste klar gekennzeichnet, keine Keys oder
Zugangsdaten in Repo oder `data.json`, keine Trades, keine Anmeldungen.
