"""Digest-Zeile „Externer Auslöser“ (Easy-Entscheid 04.12.2026).

Ein Cloudflare-Worker (``cloudflare/waechter-trigger/worker.js``) startet
``nachhol_waechter.yml`` per workflow_dispatch mit ``quelle=cloudflare``. Der
Laufname ist dann ``Nachhol-Wächter (quelle cloudflare)``. Diese Datei liest die
Lauf-Liste des Workflows (nur lesend, ``actions: read``) und meldet, wann der
letzte extern ausgelöste Lauf war.

- ``digest_line`` (immer): „🛰 Externer Auslöser: letzter extern ausgelöster
  Wächter-Lauf vor X h (TT.MM. HH:MM UTC, Ergebnis)“.
- ``warn_line`` (Alarmzeile, rot): ab ``ROT_AB_H`` (26) Stunden ohne externen
  Lauf — z. B. Schlüssel abgelaufen/widerrufen (GitHub antwortet 401/403, der
  Worker kann nichts starten), Worker-Zeitplan gelöscht oder Cloudflare aus.
  Gelb, wenn die Lauf-Liste nicht lesbar ist (nie still).
- Vor dem ersten externen Lauf: Hinweis „noch kein extern ausgelöster Lauf“; ab
  ``NOCH_NIE_WARN_AB`` (11.12.2026) als gelbe Alarmzeile (Guardian #778: sonst
  bliebe ein nie eingerichteter Worker oder ein scheiternder erster Start still).

``classify`` ist pure (Tests ohne Netz); ``fetch_runs`` ruft ``gh api`` (kein Retry).
Kein Effekt auf Score, Filter, Auswahl, Anzeige oder Push.
"""
from __future__ import annotations

import json
import os
import subprocess
from datetime import datetime, timezone

WORKFLOW = "nachhol_waechter.yml"
MARKER = "Nachhol-Wächter (quelle cloudflare)"
ROT_AB_H = 26
# Guardian #778: „noch nie“ darf nicht dauerhaft still bleiben (Worker nie
# eingerichtet oder allererster Dispatch scheitert mit 401/422). Ab diesem Tag
# (UTC) wird „noch kein extern ausgelöster Lauf“ zur gelben Alarmzeile. Bei
# bewusstem Verzicht auf den Worker: Digest-Zeile per PR entfernen.
NOCH_NIE_WARN_AB = "2026-12-11"
PREFIX = "🛰 Externer Auslöser"


def _parse(ts) -> datetime | None:
    try:
        t = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
    except Exception:  # noqa: BLE001
        return None


def classify(runs: list[dict] | None, now_utc: datetime, *, error: str | None = None) -> dict:
    """Pure. ``runs`` = workflow_runs aus der API (beliebige Reihenfolge);
    None + ``error`` = Liste nicht lesbar. Rückgabe: {zustand, alter_h, zeit,
    ergebnis} mit zustand ∈ ok / rot / noch_nie / unlesbar."""
    if runs is None:
        return {"zustand": "unlesbar", "grund": (error or "unbekannt")[:160]}
    ext = []
    for r in runs:
        if not isinstance(r, dict):
            continue
        if (r.get("display_title") or r.get("name") or "") != MARKER:
            continue
        if r.get("event") != "workflow_dispatch":
            continue
        t = _parse(r.get("created_at"))
        if t is not None:
            ext.append((t, r))
    if not ext:
        return {"zustand": "noch_nie",
                "warn_noch_nie": now_utc.date().isoformat() >= NOCH_NIE_WARN_AB}
    t, r = max(ext, key=lambda x: x[0])
    age_h = max(0.0, (now_utc - t).total_seconds() / 3600.0)
    ergebnis = r.get("conclusion") or r.get("status") or "?"
    return {"zustand": "rot" if age_h >= ROT_AB_H else "ok", "alter_h": age_h,
            "zeit": t.strftime("%d.%m. %H:%M UTC"), "ergebnis": ergebnis}


def digest_line(info: dict) -> str:
    z = info.get("zustand")
    if z == "unlesbar":
        return f"{PREFIX}: Lauf-Liste nicht lesbar ({info.get('grund')})"
    if z == "noch_nie":
        return f"{PREFIX}: noch kein extern ausgelöster Wächter-Lauf"
    return (f"{PREFIX}: letzter extern ausgelöster Wächter-Lauf vor {info['alter_h']:.0f} h "
            f"({info['zeit']}, {info['ergebnis']})")


def warn_line(info: dict) -> str | None:
    z = info.get("zustand")
    if z == "rot":
        return (f"🔴 Externer Auslöser: letzter extern ausgelöster Wächter-Lauf vor "
                f"{info['alter_h']:.0f} h (Grenze {ROT_AB_H} h) — Schlüssel abgelaufen/"
                f"widerrufen (401/403) oder Cloudflare-Zeitplan aus? Cloudflare: Worker → "
                f"Settings → Trigger Events → View events")
    if z == "unlesbar":
        return f"🟡 Externer Auslöser: Lauf-Liste nicht lesbar ({info.get('grund')})"
    if z == "noch_nie" and info.get("warn_noch_nie"):
        return ("🟡 Externer Auslöser: noch kein extern ausgelöster Wächter-Lauf — Worker "
                "eingerichtet? Cloudflare: Worker → Settings → Trigger Events → View events")
    return None


def fetch_runs(repo: str) -> tuple[list[dict] | None, str | None]:
    """Letzte 100 workflow_dispatch-Läufe des Wächters. Kein Retry."""
    try:
        r = subprocess.run(["gh", "api", f"repos/{repo}/actions/workflows/{WORKFLOW}/runs"
                            f"?event=workflow_dispatch&per_page=100"],
                           capture_output=True, text=True, timeout=30)
        if r.returncode != 0:
            return None, (r.stderr.strip() or r.stdout.strip() or f"exit {r.returncode}")[:160]
        return list(json.loads(r.stdout).get("workflow_runs") or []), None
    except Exception as exc:  # noqa: BLE001
        return None, type(exc).__name__


def lines(now_utc: datetime, repo: str | None = None) -> tuple[str, str | None]:
    """(Digest-Zeile, Alarmzeile oder None). Raise-frei."""
    try:
        repo = repo or os.environ.get("GITHUB_REPOSITORY", "easywebb911/Aktien-Update")
        runs, err = fetch_runs(repo)
        info = classify(runs, now_utc, error=err)
        return digest_line(info), warn_line(info)
    except Exception as exc:  # noqa: BLE001
        info = {"zustand": "unlesbar", "grund": f"interner_fehler: {type(exc).__name__}"}
        return digest_line(info), warn_line(info)
