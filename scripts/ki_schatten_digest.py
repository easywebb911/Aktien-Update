#!/usr/bin/env python3
"""Digest-Zeile „KI-Schatten v2“ (Easy-Entscheid 14.12.2026).

Zweck: ein Haiku-Ausfall im Postclose (Schlüssel abgelaufen, Guthaben leer,
HTTP-Fehler) darf nicht still bis zum Stichtag bleiben — verlorene Abende sind
unwiederbringlich (Vorabregistrierung „KI-Schatten v2“, Haiku-Anteil ≥ 70 %).

Quelle: ``backtest_history.json``, nur die Einträge des letzten Berichtstags
(letzter US-Handelstag mit endgültigem Schluss, ``trading_date.
last_final_close_date``) mit gesetztem ``ki_signal_ts``; Bootstrap-Einträge
ausgeschlossen (``source == "bootstrap"`` oder ``bootstrap`` wahr).

Gelesen werden je Eintrag NUR ``ki_v2_quelle`` und ``ki_v2_grund`` (plus
``date``/``source``/``bootstrap``/``ki_signal_ts`` zur Auswahl). NIE gelesen:
``ki_signal_score_v2``, ``ki_signal_score_v1_agent``, Kurse, Renditen, Treffer
(§7·0b — v2-Werte vor Stichtag 1 gehören zu Suchfeld 1). Der Verbotslisten-
Test ``scripts/mock_test_ki_schatten_digest.py`` prüft das per AST.

Status: ✅ x/n ≥ 70 % · 🟡 1 ≤ x und < 70 % · 🔴 x = 0 oder n = 0 bei
vorhandenen Postclose-Einträgen · 🟡 „kein Postclose-Eintrag“ (der Ausfall
selbst meldet S15/S12 — hier nur Hinweis, keine Alarmzeile). Kein eigener
Push. Raise nie.
"""
from __future__ import annotations

import json
import pathlib
import sys
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import config  # noqa: E402
import trading_date  # noqa: E402

# Erster Berichtstag mit den v2-Feldern (#799, gemergt 14.12.2026). Davor:
# keine Bewertung, nur Hinweis.
START = date(2026, 12, 14)
SCHWELLE = 0.70
HAIKU_QUELLEN = ("haiku_json", "haiku_teilantwort")   # ki_agent.claude_sentiment_score_v2
LABEL = "KI-Schatten v2"


def _de_date(s) -> date | None:
    try:
        d, m, y = str(s).split(".")
        return date(int(y), int(m), int(d))
    except Exception:
        return None


def _is_bootstrap(e: dict) -> bool:
    return e.get("source") == "bootstrap" or bool(e.get("bootstrap"))


def expected_day(now_utc: datetime | None = None) -> date:
    """Letzter US-Handelstag mit endgültigem Schluss (Feiertage aus config)."""
    d = trading_date.last_final_close_date(now_utc)
    hol = getattr(config, "US_MARKET_HOLIDAYS", ())
    for _ in range(15):
        if trading_date.is_us_trading_day(d, hol):
            return d
        d -= timedelta(days=1)
    return d


def _day_rows(data, day: date) -> tuple[int, list[tuple[object, object]]]:
    """→ (Zahl der Nicht-Bootstrap-Einträge des Tages, [(quelle, grund)] der
    Einträge mit gesetztem ki_signal_ts). Liest nur die erlaubten Schlüssel."""
    n_tag = 0
    paare: list[tuple[object, object]] = []
    for e in data if isinstance(data, list) else []:
        if not isinstance(e, dict) or _is_bootstrap(e):
            continue
        if _de_date(e.get("date")) != day:
            continue
        n_tag += 1
        if not e.get("ki_signal_ts"):
            continue
        paare.append((e.get("ki_v2_quelle"), e.get("ki_v2_grund")))
    return n_tag, paare


def _haeufigster_grund(paare) -> str:
    gr: dict[str, int] = {}
    for q, g in paare:
        if q not in HAIKU_QUELLEN:
            k = str(g) if g else f"quelle_{q}" if q else "unbekannt"
            gr[k] = gr.get(k, 0) + 1
    if not gr:
        return ""
    return sorted(gr.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]


def lines(bh_path, now_utc: datetime | None = None) -> tuple[str, str | None]:
    """→ (Digest-Zeile, Alarmzeile oder None). Alarmzeile nur bei 🟡/🔴 aus
    den Daten des Abends, nicht bei „kein Postclose-Eintrag“. Raise nie."""
    try:
        day = expected_day(now_utc)
    except Exception as exc:
        return f"🟡 {LABEL}: Berichtstag nicht ermittelbar ({type(exc).__name__})", None
    tt = f"{day.day:02d}.{day.month:02d}."
    if day < START:
        return f"⏳ {LABEL}: sammelt ab dem Postclose {START.day:02d}.{START.month:02d}.", None
    try:
        with open(bh_path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        return f"🟡 {LABEL} (Abend {tt}): backtest_history.json fehlt", None
    except Exception as exc:
        txt = f"🟡 {LABEL} (Abend {tt}): Datei nicht lesbar ({type(exc).__name__})"
        return txt, txt
    try:
        n_tag, paare = _day_rows(data, day)
    except Exception as exc:
        txt = f"🟡 {LABEL} (Abend {tt}): Zählung fehlgeschlagen ({type(exc).__name__})"
        return txt, txt
    if n_tag == 0:
        return f"🟡 {LABEL} (Abend {tt}): kein Postclose-Eintrag", None
    n = len(paare)
    x = sum(1 for q, _ in paare if q in HAIKU_QUELLEN)
    grund = _haeufigster_grund(paare)
    if n == 0:
        txt = (f"🔴 {LABEL} (Abend {tt}): 0/{n_tag} Einträge mit frischem KI-Lauf "
               f"(ki_signal_ts fehlt) — Logzeile [ki_schatten_v2] ansehen")
        return txt, txt
    base = f"{LABEL} (Abend {tt}): {x}/{n} aus Haiku"
    if x < n and grund:
        base += f" · häufigster Grund: {grund}"
    if x == 0:
        txt = f"🔴 {base} — Haiku-Ausfall? Logzeile [ki_schatten_v2] ansehen"
        return txt, txt
    if x / n < SCHWELLE:
        txt = f"🟡 {base} (unter 70 %)"
        return txt, txt
    return f"✅ {base}", None


if __name__ == "__main__":
    line, warn = lines(sys.argv[1] if len(sys.argv) > 1 else "backtest_history.json",
                       datetime.now(timezone.utc))
    print(line)
    if warn:
        print("Alarm:", warn)
