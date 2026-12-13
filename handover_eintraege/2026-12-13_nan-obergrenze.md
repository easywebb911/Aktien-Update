### 13.12.2026 — NaN-Lücke Gruppe 1: Obergrenze gezählt, Ausweich-Datum 31.03.2027

- `#795` (Branch `claude/nan-obergrenze-v7`): reine Doku in `open_items.json` (Easy-Entscheid 13.12.2026). `nan-bypass-baseline-70`: Obergrenze aus dem Repo — 0 von 1005 Top-10-Einträgen seit 21.07.2026 mit null-Eingabefeld der Gruppe 1, auch 0 in laufenden Freeze-Populationen; in `score()` wirkt ein NaN wie 0 (Wirkung 0) → kein früherer Fix. `pr532-or0-sibling-bugs`: Zählung (zwei Szenarien) wird Teil des Reparatur-PR zum Stichtag 1. Ausweich-Datum 31.03.2027 für die drei geparkten Fixes.
