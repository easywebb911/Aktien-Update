#!/usr/bin/env python3
"""Regressionstest: eine Karte ohne Kurs darf die Seite nicht abbrechen.

Anlass: Tageslauf 15.12.2026 01:46 UTC (Run 49441006507) brach in ``_card`` ab
(``TypeError: NoneType - float``, Zeile „Kurs vs. MA50“): letzte Kurszeile leer
und kein Screener-Kurs → ``s["price"] = None``, ``ma50`` aber vorhanden.
Unbekannt wird als „—“ gezeigt, nie als $0.00 oder −100 %.
"""
from __future__ import annotations

import re
import sys

import mock_test_outer_page_golden as golden  # stubbt yfinance & Co.

gr = golden.gr
_MA50 = r"Kurs vs\. MA50</td><td><span[^>]*>([^<]*)<"
_KURS = r'class="cockpit-price">([^<]*)<'


def _stock(price):
    s = golden._fixture_stock("NOPX", score=50.0, price=5.0, change=1.0)
    s["price"] = price          # ma50 bleibt 4.75 — genau die Absturz-Lage
    return s


def _v1(price) -> str:
    return gr._card(1, _stock(price))


def _v2(price) -> str:
    ctx = gr._build_card_ctx(1, _stock(price))
    return "".join(v for v in ctx.values() if isinstance(v, str))


def test_unbekannter_kurs_bricht_nicht_ab():
    for price in (None, float("nan"), float("inf"), 0.0):
        for render in (_v1, _v2):
            html = render(price)
            assert re.findall(_MA50, html) == ["—"], (price, render.__name__)
            assert set(re.findall(_KURS, html)) == {"—"}, (price, render.__name__)


def test_kein_erfundener_betrag_und_leeres_data_price():
    for price in (None, 0.0):
        assert 'data-price=""' in _v1(price)
        assert gr._build_card_ctx(1, _stock(price))["price_str"] == ""
        for render in (_v1, _v2):
            assert "+1.00%</span>" in render(price) and "+0.00 (" not in render(price)


def test_rueckfall_ohne_cockpit_bricht_nicht_ab():
    alt = gr.CARD_COCKPIT_ENABLED
    gr.CARD_COCKPIT_ENABLED = False
    try:
        assert _v1(None) and _v2(None)
    finally:
        gr.CARD_COCKPIT_ENABLED = alt


def test_bekannter_kurs_unveraendert():
    for render in (_v1, _v2):
        html = render(5.0)
        assert re.findall(_MA50, html) == ["(+5.3%)"]
        assert set(re.findall(_KURS, html)) == {"$5.00"}
        assert re.findall(_MA50, render(4.0)) == ["(-15.8%)"]


def test_ganze_seite_mit_einer_karte_ohne_kurs():
    html = gr.generate_html([_stock(None), _stock(5.0)], "01.06.2026")
    assert "</html>" in html
    assert 'class="cockpit-price">—<' in html


def main() -> int:
    failed = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            try:
                fn()
                print(f"  OK   {name}")
            except Exception as exc:  # noqa: BLE001
                failed += 1
                print(f"  FAIL {name}: {type(exc).__name__}: {exc}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
