### 11.12.2026 — Technische Notiz „Doppellauf-Einträge ausgeschlossen“ in den laufenden Freeze-Blöcken
- `#789` (Branch `claude/notiz-doppellauf-n4x8`): datierte Notiz (Easy-Entscheid 11.12.2026, protected-ok genau für diese Notiz): Einträge aus einem zweiten Postclose-Lauf desselben Berichtstags (FUBO 07.12.2026, CCCC und DFH 09.12.2026) werden von jeder Auswertung ausgeschlossen; Kriterium nur Schreibzeitpunkt.
- Angehängt am Ende der ungepinnten Blöcke Exit-B.1-Nachfolger, Paper C Replikation, H-I Rendite, Landkarte K1/K2 und H5.
- Für die per MD5 gepinnten Blöcke (Paper C handelbar, Hypothesen-Runde November 2026, SUW) je ein eigener Abschnitt „ERRATUM 11.12.2026 — Technische Notiz …“ dahinter; die Blöcke bleiben byte-gleich, alle vier Pins geprüft.
- Nicht berührt: bereits ausgewertete Blöcke (§4 05.08., Setup-Edge, KI-Score, Paper C 07.11.) und Holm-Familie November (keine eigene Population). `freeze_eval.py` unverändert: alle drei Familien dort sind ausgewertet.
