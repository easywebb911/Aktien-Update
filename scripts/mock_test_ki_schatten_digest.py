#!/usr/bin/env python3
"""Mock-Test Digest-Zeile „KI-Schatten v2“ (Easy-Entscheid 14.12.2026).

Belegt (kein Netz, feste Testdaten, feste Uhrzeit):
  (A) Status grün / gelb / rot / „kein Postclose-Eintrag“ / vor dem Start.
  (B) Auswahl: nur letzter Berichtstag, nur Einträge mit ki_signal_ts,
      Bootstrap (source == "bootstrap") ausgeschlossen; Feiertag/Wochenende →
      letzter Handelstag.
  (C) Verbotsliste (AST): das Modul liest nur erlaubte Schlüssel — nie
      ki_signal_score_v2 / ki_signal_score_v1_agent / Kurse / Renditen.
      Gegenprobe: ein eingeschleuster Zugriff auf ki_signal_score_v2 wird
      erkannt; Laufzeit-Probe mit einem Eintrag, der beim Lesen verbotener
      Schlüssel wirft.
  (D) Digest-Einbindung (Quelltext): Zeile in eval_lines, 🟡/🔴 als Alarmzeile.
"""
from __future__ import annotations

import ast
import json
import pathlib
import sys
import tempfile
from datetime import datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import ki_schatten_digest as kd  # noqa: E402

FAILS: list[str] = []


def check(name, cond, detail=""):
    print(("OK  " if cond else "FAIL") + f"  {name}"
          + (f" — {detail}" if detail and not cond else ""))
    if not cond:
        FAILS.append(name)


# Di 15.12.2026 10:00 UTC (05:00 ET) → Berichtstag Mo 14.12.2026.
NOW = datetime(2026, 12, 15, 10, 0, tzinfo=timezone.utc)


def _e(date, quelle="haiku_json", grund=None, ts=True, **kw):
    e = {"date": date, "ticker": "T", "ki_v2_quelle": quelle, "ki_v2_grund": grund,
         "ki_signal_score_v2": 99.0, "ki_signal_score_v1_agent": 11.0,
         "return_5d": 7.7, "entry_price": 1.0}
    if ts:
        e["ki_signal_ts"] = "2026-12-14T22:00:00Z"
    e.update(kw)
    return e


def _run(entries, now=NOW):
    p = pathlib.Path(tempfile.mkdtemp()) / "bh.json"
    p.write_text(json.dumps(entries), encoding="utf-8")
    return kd.lines(p, now)


D = "14.12.2026"
# (A) Status
line, warn = _run([_e(D)] * 8 + [_e(D, "keyword", "http_401")] * 2)
check("A1 8/10 → grün, keine Alarmzeile",
      line.startswith("✅") and "8/10 aus Haiku" in line and "Abend 14.12." in line
      and "http_401" in line and warn is None, (line, warn))
line, warn = _run([_e(D)] * 10)
check("A2 10/10 → grün ohne Grund", line == "✅ KI-Schatten v2 (Abend 14.12.): 10/10 aus Haiku"
      and warn is None, line)
line, warn = _run([_e(D)] * 7 + [_e(D, "keyword", "nicht_lesbar")] * 3)
check("A3 7/10 (= 70 %) → grün", line.startswith("✅"), line)
line, warn = _run([_e(D, "haiku_teilantwort")] * 6
                  + [_e(D, "keyword", "timeout")] * 3 + [_e(D, "none", "keine_headlines")])
check("A4 6/10 → gelb + Alarmzeile, häufigster Grund timeout, Teilantwort zählt",
      line.startswith("🟡") and "6/10 aus Haiku" in line and "timeout" in line
      and warn == line, (line, warn))
line, warn = _run([_e(D, "keyword", "kein_api_key")] * 10)
check("A5 0/10 → rot + Alarmzeile mit Grund kein_api_key",
      line.startswith("🔴") and "0/10" in line and "kein_api_key" in line and warn == line,
      (line, warn))
line, warn = _run([_e(D, ts=False)] * 10)
check("A6 n = 0 (kein ki_signal_ts) an einem Postclose-Tag → rot",
      line.startswith("🔴") and "0/10" in line and warn == line, line)
line, warn = _run([_e("11.12.2026")] * 10)
check("A7 kein Eintrag des Berichtstags → gelb „kein Postclose-Eintrag“, keine Alarmzeile",
      line == "🟡 KI-Schatten v2 (Abend 14.12.): kein Postclose-Eintrag" and warn is None, line)
line, warn = _run([_e("11.12.2026")] * 10, now=datetime(2026, 12, 14, 10, 0, tzinfo=timezone.utc))
check("A8 vor dem Start (Berichtstag 11.12.) → nur Hinweis",
      line.startswith("⏳") and warn is None, line)
line, warn = _run([_e(D, "keyword", None)] * 4 + [_e(D)] * 6)
check("A9 fehlender Grund → quelle_keyword", "quelle_keyword" in line, line)
line, warn = kd.lines(pathlib.Path(tempfile.mkdtemp()) / "fehlt.json", NOW)
check("A10 Datei fehlt → gelb, keine Ausnahme", line.startswith("🟡") and "fehlt" in line, line)
bad = pathlib.Path(tempfile.mkdtemp()) / "bad.json"
bad.write_text("{kaputt", encoding="utf-8")
line, warn = kd.lines(bad, NOW)
check("A11 Datei kaputt → gelb + Alarmzeile", line.startswith("🟡") and warn, line)

# (B) Auswahl
line, _ = _run([_e(D)] * 9 + [_e(D, "keyword", "http_500", source="bootstrap")] * 5
               + [_e("11.12.2026", "keyword", "x")] * 5)
check("B1 Bootstrap und Vortag ausgeschlossen", "9/9 aus Haiku" in line, line)
line, _ = _run([_e(D)] * 9 + [_e(D, ts=False, ki_v2_quelle="keyword")])
check("B2 nur Einträge mit ki_signal_ts gezählt", "9/9" in line, line)
# Sa 19.12.2026 → Berichtstag Fr 18.12.; Do 24.12. abends (verkürzt) → 24.12.;
# Fr 25.12. (Feiertag) morgens → 24.12.
for now, soll in ((datetime(2026, 12, 19, 15, 0, tzinfo=timezone.utc), "18.12."),
                  (datetime(2026, 12, 25, 15, 0, tzinfo=timezone.utc), "24.12."),
                  (datetime(2026, 12, 14, 22, 30, tzinfo=timezone.utc), "14.12.")):
    d = kd.expected_day(now)
    check(f"B3 Berichtstag zu {now:%d.%m. %H:%M} UTC = {soll}",
          f"{d.day:02d}.{d.month:02d}." == soll, d)

# (C) Verbotsliste
ERLAUBT = {"date", "source", "bootstrap", "ki_signal_ts", "ki_v2_quelle", "ki_v2_grund"}
VERBOTEN_TEILE = ("score", "return", "price", "close", "gain", "drawdown", "forward",
                  "treffer", "max_", "v1_agent")


def _keys_read(src: str) -> set[str]:
    """Alle Schlüssel, die per .get("…") oder ["…"] gelesen werden."""
    out: set[str] = set()
    for node in ast.walk(ast.parse(src)):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr == "get" and node.args
                and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)):
            out.add(node.args[0].value)
        if (isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant)
                and isinstance(node.slice.value, str)):
            out.add(node.slice.value)
    return out


src = (ROOT / "scripts/ki_schatten_digest.py").read_text(encoding="utf-8")
gelesen = _keys_read(src)
gelesen_daten = {k for k in gelesen if k != "US_MARKET_HOLIDAYS"}
check("C1 Modul liest nur erlaubte Schlüssel", gelesen_daten <= ERLAUBT, gelesen_daten - ERLAUBT)
_tree = ast.parse(src)
_docs = {id(n.body[0].value) for n in ast.walk(_tree)
         if isinstance(n, (ast.Module, ast.FunctionDef)) and n.body
         and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}
check("C2 kein verbotener Feldname als Text im Code (ohne Docstrings)",
      not [n.value for n in ast.walk(_tree)
           if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in _docs
           and any(t in n.value for t in ("ki_signal_score", "return_", "max_gain"))])
gegen = src.replace('e.get("ki_v2_quelle")', 'e.get("ki_signal_score_v2")')
check("C3 Gegenprobe: eingeschleuster Zugriff auf ki_signal_score_v2 wird erkannt",
      gegen != src and not (_keys_read(gegen) - {"US_MARKET_HOLIDAYS"} <= ERLAUBT))


class _Wache(dict):
    """Eintrag, der beim Lesen eines verbotenen Schlüssels wirft."""
    def _pruef(self, k):
        if any(t in str(k) for t in VERBOTEN_TEILE) and k not in ERLAUBT:
            raise AssertionError(f"verbotener Zugriff: {k}")

    def get(self, k, d=None):
        self._pruef(k)
        return super().get(k, d)

    def __getitem__(self, k):
        self._pruef(k)
        return super().__getitem__(k)


wachen = [_Wache(_e(D)) for _ in range(8)] + [_Wache(_e(D, "keyword", "http_401"))] * 2
try:
    n_tag, paare = kd._day_rows(wachen, kd.expected_day(NOW))
    ok = n_tag == 10 and len(paare) == 10
except AssertionError as exc:
    ok = False
    print("   ", exc)
check("C4 Laufzeit-Probe: kein Zugriff auf Score/Kurs/Rendite-Felder", ok)
try:
    _Wache(_e(D)).get("ki_signal_score_v2")
    probe = False
except AssertionError:
    probe = True
check("C5 Gegenprobe Laufzeit: Wache schlägt bei ki_signal_score_v2 an", probe)

# (D) Einbindung
dg = (ROOT / "scripts/health_check_digest.py").read_text(encoding="utf-8")
check("D1 Digest ruft ki_schatten_digest.lines mit BACKTEST_FILE",
      "ki_schatten_digest.lines(ROOT / hc.BACKTEST_FILE, now_ts)" in dg)
check("D2 Alarmzeile wird an watchdog_lines gehängt",
      "watchdog_lines = list(watchdog_lines or []) + [_kis_warn]" in dg)

print()
if FAILS:
    print(f"FEHLGESCHLAGEN: {len(FAILS)}")
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
print("ALLE TESTS GRÜN")
