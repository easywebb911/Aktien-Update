### 30.11.2026 — FINRA-Split-Liste + SUW-Vermerk + Regel-Entwurf Nr. 4 + open_item Finviz (1 PR, Easy-Merge)

- `#767` (Branch `claude/split-liste-vermerke-r8t3`, kein Merge-Hash — Regel a). Easy-Entscheide E1–E4 zum RETO-Bericht 30.11.2026.
  E4: `scripts/finra_split_liste.py` + Tageslauf-Schritt „FINRA-Split-Liste sammeln“ (fail-soft, continue-on-error,
  timeout 3 min) → `finra_split_liste.jsonl` (append-only, je veröffentlichtem FINRA-Stichtag ein gefilterter Abruf,
  Nachholen ab 15.10.2026). E1: SUW-Vermerk „Split im Fenster“ als eigener Abschnitt `### ERRATUM 30.11.2026` direkt
  nach dem SUW-Block (der Block selbst ist per MD5 in `suw_eval.py` festgenagelt; MD5 unverändert, protected-ok von Easy).
  E2: Regel-Entwurf Nr. 4 im open_item `fenster-rollregel` (Entwurf, keine Rechnung). E3: open_item
  `finviz-screener-ausfall` (Screener seit 26.05.2026 ohne Kandidaten, kein Alarm). Rückweg: Revert.
