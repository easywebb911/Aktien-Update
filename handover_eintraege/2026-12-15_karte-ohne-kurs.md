### 15.12.2026 — [Wächter] Karte ohne Kurs bricht die Seite nicht mehr ab
- `#802` (Branch `claude/waechter-karte-ohne-kurs`): Tageslauf 15.12. 01:46 UTC (Run 49441006507) brach beim Seitenbau ab — `_card`, Zeile „Kurs vs. MA50“, rechnete mit `price = None` (letzte Kurszeile leer, kein Screener-Kurs).
- Fix nur Anzeige (`_card`, `_build_card_ctx`, `_card_cockpit_html`): unbekannter Kurs → „—“ statt Absturz, „$0.00“ oder „−100 %“. Bekannte Kurse byte-gleich (Golden). Kein Score-/Filter-/Push-/Exit-Effekt.
- Der Postclose für den 14.12. lief um 05:09 UTC grün nach; keine Datenlücke.
- Test `scripts/mock_test_karte_ohne_kurs.py` (vor dem Fix rot). Rückweg: Revert.
