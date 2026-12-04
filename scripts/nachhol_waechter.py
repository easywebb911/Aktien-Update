"""Nachhol-Wächter für den Postclose (Kurzplan 01.12.2026, Easy-Entscheid).

GitHub startet den Postclose-Zeitplan (21:37 UTC) teils um viele Stunden zu spät
(27.10.–01.12.2026: Median 4,9 h, Maximum 12,5 h; 01.12. gar nicht bis zum
Hand-Start). Fehlt der Postclose für den letzten Handelstag D noch kurz vor der
Grenze (09:30 ET des Folgehandelstags, ``trading_date.postclose_window_end``),
startet der Wächter den Tageslauf mit ``run_phase=postclose`` per
``workflow_dispatch``.

Aufruf: ``python scripts/nachhol_waechter.py`` — am Ende des KI-Laufs und im
eigenen Workflow ``nachhol_waechter.yml``. Endet mit 0, außer der Dispatch
scheitert (dann 1, Schritt rot, ntfy-Meldung).

Regeln (``decide`` ist pure und deterministisch):
- D = letzter US-Handelstag STRIKT vor dem ET-Kalenderdatum (Feiertage aus
  ``config.US_MARKET_HOLIDAYS``, dieselbe Quelle wie der Backtest; verkürzte Tage
  sind Handelstage). Der Wächter greift also frühestens ab 00:00 ET nach D.
- nur bis ``postclose_window_end(D)`` minus ``PUFFER_MIN`` (30 min) UND nur, solange
  die ET-Uhrzeit des Kalendertags vor 09:30 − ``PUFFER_MIN`` liegt (Guardian #773:
  am Wochenende/Feiertag nach 09:30 ET wäre der Berichtstag eines Postclose-Laufs
  der Kalendertag selbst und ``resolve_run_phase`` machte daraus ``premarket``) —
  damit gilt ``report_trading_date(now) == D``;
- nur wenn ``backtest_history.json`` auf main KEINEN Nicht-Bootstrap-Eintrag mit
  Datum D hat;
- nicht, wenn ein Tageslauf läuft oder wartet;
- höchstens ``MAX_DISPATCH`` (2) Starts je D, gezählt über die Lauf-Liste:
  workflow_dispatch durch ``github-actions[bot]`` seit 16:20 ET D. Mitgezählt wird
  auch ein Start durch ``redeploy-on-source-change.yml`` (derselbe Bot, nur Hand-Start)
  — Richtung konservativ (eher ein Start weniger).
Rechte: ``GITHUB_TOKEN`` (``actions: write``), kein neues Secret im Repo.
GitHub-Rate-Limit / 403: kein Retry, Grund im Log.

Externer Auslöser (Easy-Entscheid 04.12.2026): ein Cloudflare-Worker startet
``nachhol_waechter.yml`` mit ``quelle=cloudflare`` (Env ``QUELLE``). Hängt ein
Tageslauf länger als ``QUEUE_ALERT_MIN`` (30) Minuten in der Warteschlange, meldet
der Wächter das per ntfy — nur im Lauf mit ``quelle=cloudflare`` (höchstens 3×
am Tag, keine Push-Flut aus KI-Lauf und Zeitplan); sonst nur eine Log-Zeile.
Ein zweiter Start erfolgt dabei nie (er stünde ebenfalls in der Schlange).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import urllib.request
from datetime import date, datetime, timedelta, timezone

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import config  # noqa: E402
import trading_date as td  # noqa: E402

PUFFER_MIN = 30
MAX_DISPATCH = 2
WORKFLOW = "daily-squeeze-report.yml"
WAITING = ("queued", "in_progress", "waiting", "requested", "pending")
QUEUED = ("queued", "waiting", "requested", "pending")
QUEUE_ALERT_MIN = 30
QUEUE_ALERT_QUELLE = "cloudflare"
BOT = "github-actions[bot]"


def _log(msg: str) -> None:
    print(f"[nachhol_waechter] {msg}", flush=True)


def last_trading_day_before(et_day: date, holidays) -> date:
    d = et_day - timedelta(days=1)
    while not td.is_us_trading_day(d, holidays):
        d -= timedelta(days=1)
    return d


def decide(now_utc: datetime, *, holidays, backtest_dates: set[str] | None,
           running: int | None, dispatched: int | None) -> dict:
    """Entscheidung ohne Ein-/Ausgabe. ``backtest_dates`` = Menge der D-Strings
    (TT.MM.JJJJ) auf main; None = unbekannt. ``running``/``dispatched`` = Zahl
    laufender/wartender Tagesläufe bzw. bisheriger Wächter-Starts für D; None =
    unbekannt. Unbekannt → nie starten (lieber kein Doppellauf)."""
    if now_utc.tzinfo is None:
        now_utc = now_utc.replace(tzinfo=timezone.utc)
    et = now_utc.astimezone(td._NY)
    d = last_trading_day_before(et.date(), holidays)
    end = td.postclose_window_end(d, holidays)
    out = {"D": d.isoformat(), "grenze_et": end.isoformat(), "aktion": "nichts"}
    cut = (datetime.combine(et.date(), td.US_SESSION_OPEN_ET, tzinfo=td._NY)
           - timedelta(minutes=PUFFER_MIN))
    if (now_utc >= (end - timedelta(minutes=PUFFER_MIN)).astimezone(timezone.utc)
            or et >= cut
            or td.report_trading_date(now_utc, holidays) != d):
        out["grund"] = "ausserhalb_fenster"
        return out
    if backtest_dates is None:
        out["grund"] = "backtest_unbekannt"
        return out
    if d.strftime("%d.%m.%Y") in backtest_dates:
        out["grund"] = "postclose_vorhanden"
        return out
    if running is None or dispatched is None:
        out["grund"] = "laufliste_unbekannt"
        return out
    if running > 0:
        out["grund"] = "tageslauf_laeuft"
        return out
    if dispatched >= MAX_DISPATCH:
        out["grund"] = "schon_zweimal_gestartet"
        return out
    out["aktion"] = "starten"
    out["grund"] = "postclose_fehlt"
    return out


# ── Ein-/Ausgabe ────────────────────────────────────────────────────────────
def backtest_dates_on_main() -> set[str] | None:
    """Datumswerte (Nicht-Bootstrap) aus ``backtest_history.json`` auf origin/main."""
    try:
        f = subprocess.run(["git", "fetch", "-q", "origin", "main"], capture_output=True, text=True)
        if f.returncode != 0:
            _log(f"git fetch fehlgeschlagen: {f.stderr.strip()[:160]}")
            return None
        r = subprocess.run(["git", "show", "origin/main:backtest_history.json"],
                           capture_output=True, text=True)
        if r.returncode != 0:
            _log(f"backtest_history.json nicht lesbar: {r.stderr.strip()[:160]}")
            return None
        data = json.loads(r.stdout)
        return {str(e.get("date")) for e in data if isinstance(e, dict) and not e.get("bootstrap")}
    except Exception as exc:  # noqa: BLE001
        _log(f"backtest_history.json: {type(exc).__name__}")
        return None


def _gh_json(path: str):
    r = subprocess.run(["gh", "api", path], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip()[:200])
    return json.loads(r.stdout)


def run_counts(repo: str, d: date) -> tuple[int | None, int | None]:
    """(laufende/wartende Tagesläufe, Wächter-Starts seit 16:20 ET D). Kein Retry."""
    try:
        running = 0
        for st in WAITING:
            js = _gh_json(f"repos/{repo}/actions/workflows/{WORKFLOW}/runs?status={st}&per_page=20")
            running += int(js.get("total_count") or 0)
        since = datetime(d.year, d.month, d.day, td.US_CLOSE_FINAL_ET.hour,
                         td.US_CLOSE_FINAL_ET.minute, tzinfo=td._NY).astimezone(timezone.utc)
        js = _gh_json(f"repos/{repo}/actions/workflows/{WORKFLOW}/runs?event=workflow_dispatch"
                      f"&created=>={since.strftime('%Y-%m-%dT%H:%M:%SZ')}&per_page=50")
        dispatched = sum(1 for w in js.get("workflow_runs", [])
                         if ((w.get("triggering_actor") or {}).get("login") == BOT))
        return running, dispatched
    except Exception as exc:  # noqa: BLE001
        _log(f"Lauf-Liste nicht lesbar ({str(exc)[:160]}) — kein Retry, kein Start")
        return None, None


def quelle_from_env() -> str:
    """Auslöser aus ``QUELLE`` (Workflow-Input), bereinigt auf [a-z0-9-], max. 20
    Zeichen; leer → ``ki-lauf`` (Schritt am Ende des KI-Laufs setzt keine Quelle)."""
    raw = (os.environ.get("QUELLE") or "").strip().lower()
    clean = "".join(ch for ch in raw if ch.isalnum() or ch == "-")[:20]
    return clean or "ki-lauf"


def queue_alert(age_min: float | None, quelle: str) -> bool:
    """Pure: ntfy „Tageslauf hängt in der Warteschlange“? Nur mit bekanntem Alter
    ≥ ``QUEUE_ALERT_MIN`` UND im Lauf des externen Auslösers."""
    return (age_min is not None and age_min >= QUEUE_ALERT_MIN
            and quelle == QUEUE_ALERT_QUELLE)


def oldest_queued_age_min(repo: str, now_utc: datetime) -> float | None:
    """Alter (Minuten) des ältesten wartenden Tageslaufs; None = keiner/unbekannt.
    Kein Retry."""
    try:
        oldest = None
        for st in QUEUED:
            js = _gh_json(f"repos/{repo}/actions/workflows/{WORKFLOW}/runs?status={st}&per_page=20")
            for w in js.get("workflow_runs", []) or []:
                c = w.get("created_at")
                if not c:
                    continue
                t = datetime.fromisoformat(str(c).replace("Z", "+00:00"))
                oldest = t if oldest is None or t < oldest else oldest
        if oldest is None:
            return None
        return max(0.0, (now_utc - oldest).total_seconds() / 60.0)
    except Exception as exc:  # noqa: BLE001
        _log(f"Warteschlange nicht lesbar ({str(exc)[:160]}) — kein Retry")
        return None


def dispatch(repo: str) -> tuple[bool, str]:
    r = subprocess.run(["gh", "api", "-X", "POST",
                        f"repos/{repo}/actions/workflows/{WORKFLOW}/dispatches",
                        "-f", "ref=main", "-f", "inputs[run_phase]=postclose"],
                       capture_output=True, text=True)
    if r.returncode != 0:
        return False, (r.stderr.strip() or r.stdout.strip())[:200]
    return True, ""


def send_ntfy(title: str, body: str, repo: str, *, priority: str = "default") -> None:
    topic = os.environ.get("NTFY_TOPIC", "").strip()
    if not topic:
        return
    url = f"https://github.com/{repo}/actions/workflows/{WORKFLOW}"
    try:
        req = urllib.request.Request(f"https://ntfy.sh/{topic}", data=body.encode("utf-8"),
                                     headers={"Title": title.encode("ascii", "ignore").decode("ascii"),
                                              "Priority": priority, "Tags": "repeat",
                                              "Click": url})
        urllib.request.urlopen(req, timeout=10).read()
    except Exception as exc:  # noqa: BLE001
        _log(f"ntfy fehlgeschlagen: {type(exc).__name__}")


def _de(iso: str) -> str:
    y, m, d = iso.split("-")
    return f"{d}.{m}."


def main(now_utc: datetime | None = None) -> int:
    now = now_utc or datetime.now(timezone.utc)
    repo = os.environ.get("GITHUB_REPOSITORY", "easywebb911/Aktien-Update")
    quelle = quelle_from_env()
    _log(f"quelle={quelle}")
    holidays = frozenset(getattr(config, "US_MARKET_HOLIDAYS", ()))
    pre = decide(now, holidays=holidays, backtest_dates=set(), running=0, dispatched=0)
    if pre["grund"] == "ausserhalb_fenster":
        _log(f"D={pre['D']}: außerhalb des Nachhol-Fensters — nichts zu tun")
        return 0
    dates = backtest_dates_on_main()
    d = date.fromisoformat(pre["D"])
    running = dispatched = None
    if dates is not None and d.strftime("%d.%m.%Y") not in dates:
        running, dispatched = run_counts(repo, d)
    res = decide(now, holidays=holidays, backtest_dates=dates, running=running, dispatched=dispatched)
    _log(f"D={res['D']} Grenze {res['grenze_et']} → {res['aktion']} ({res['grund']}; "
         f"laufend={running}, wächter_starts={dispatched})")
    if res["grund"] == "tageslauf_laeuft":
        age = oldest_queued_age_min(repo, now)
        if age is not None:
            _log(f"ältester wartender Tageslauf: {age:.0f} min in der Warteschlange")
        if queue_alert(age, quelle):
            send_ntfy(f"Tageslauf haengt in der Warteschlange ({age:.0f} min)",
                      f"Der Postclose für {_de(res['D'])} fehlt, ein Tageslauf wartet seit "
                      f"{age:.0f} min auf einen Runner. Kein zweiter Start (er stünde ebenfalls "
                      f"in der Schlange). Grenze 09:30 ET.", repo, priority="high")
    if res["aktion"] != "starten":
        return 0
    ok, err = dispatch(repo)
    if ok:
        _log(f"Tageslauf mit run_phase=postclose für D={res['D']} gestartet")
        send_ntfy(f"Postclose {_de(res['D'])} nachgeholt",
                  f"Wächter hat den Tageslauf (postclose) für {_de(res['D'])} gestartet, "
                  f"weil der Zeitplan-Lauf fehlte. Grenze 09:30 ET.", repo)
        return 0
    _log(f"Start fehlgeschlagen: {err} — kein Retry")
    send_ntfy(f"Postclose {_de(res['D'])}: Wächter-Start gescheitert",
              f"Wächter konnte den Tageslauf nicht starten ({err[:120]}). "
              f"Bitte per Hand: Run workflow → run_phase postclose (bis 09:30 ET).",
              repo, priority="high")
    return 1


if __name__ == "__main__":
    sys.exit(main())
