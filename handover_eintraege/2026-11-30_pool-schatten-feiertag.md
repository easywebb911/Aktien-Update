### 30.11.2026 — Pool-Schatten: kein Schreiben an US-Feiertagen + Doku-Vermerke (1 PR, Self-Merge)

- `#766` (Branch `claude/pool-schatten-feiertag-p4q8`, kein Merge-Hash — Regel a). Easy-Auftrag 30.11.2026.
  Befund: Postclose an Thanksgiving (Lauf 27.11. 03:46 UTC = 26.11. 22:46 ET) schrieb 32 Pool-Schatten-Zeilen
  date 2026-11-26 / bar_date 2026-11-25; der Backtest übersprang den Tag (Vintage-Guard `holiday_or_prior_bar`).
  Ursache: `pool_schatten.run()` übergab das Berichtsdatum selbst als bar_date an die Tagessperre. Fix: Tagessperre
  „feiertag“ (`trading_date.is_us_trading_day` + `config.US_MARKET_HOLIDAYS`, gleiche Quelle wie der Guard) und
  „kein_bar_des_tages“ (keine Zeile mit bar_date == Berichtstag); verkürzte Tage schreiben normal. Bestehende Zeilen
  unverändert; Vermerk „date ≠ bar_date = Feiertags-Kopie, wird übersprungen“ in `pool-schatten` und
  `auswertungs-skripte-frist`. Dazu freigegebene Vermerke: CAPR-Kurs-Vorfall 25.11. (`fenster-rollregel`),
  424B7 getrennt ausweisen (`verwaesserung-sammlung`). Andere Abend-Schreiber am 26.11. nur gemeldet.
