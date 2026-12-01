"""Push mit Wiederholung und Notnetz für den Tageslauf (Kurzplan B, PR 1, 01.12.2026).

Ersetzt im Schritt „Commit and publish report“ den Block ``git pull --rebase``
→ Konfliktlösung → ``git push``. Der Commit selbst (``git add``-Liste, ``git
commit``) bleibt im Workflow. Aufruf: ``python scripts/commit_and_push.py``.

Regeln:
- Bis zu ``MAX_ATTEMPTS`` (5) Versuche: ``git pull --rebase origin main`` →
  ggf. Konfliktlösung → ``git push origin main``. Pausen zwischen den Versuchen
  ``PAUSES_S`` (10/20/40/60 s, über ``PUSH_RETRY_SLEEP_SCALE`` skalierbar — nur
  für Tests).
- Konflikt in einer Datei, die nicht auf ``.json`` endet → laut scheitern
  (wie bisher). Unbekannt = keine Regel → laut.
- Konflikt in ``.json`` beim **ersten** Versuch → wie bisher der Stand des
  anderen Workflows (``--ours`` im Rebase), aber jetzt mit Log-Zeile und Eintrag
  in ``push_conflict_log.jsonl`` (Regel ``json_fremder_stand``). Ab dem
  **zweiten** Versuch → laut scheitern: die Wiederholung darf die stille Regel
  nie häufiger auslösen als heute (Ersatz kommt mit PR 2, Besitz-Tabelle).
- Laut scheitern heißt: Rebase abbrechen, nichts pushen, Notnetz-Ordner
  (Patch + geänderte Dateien) für das Workflow-Artefakt schreiben, ntfy-Meldung
  mit dem Tap-Weg, Exit 1. Ein erneuter Start des Tageslaufs (Phase postclose,
  bis 09:30 ET) holt den Tag vollständig nach; das Artefakt ist letzte Reserve.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone

MAX_ATTEMPTS = 5
PAUSES_S = (10, 20, 40, 60)          # Summe 130 s (Job-Timeout 10 min)
LOG_FILE = "push_conflict_log.jsonl"
NOTNETZ_DIR_ENV = "PUSH_NOTNETZ_DIR"
WORKFLOW_URL = ("https://github.com/easywebb911/Aktien-Update/actions/workflows/"
                "daily-squeeze-report.yml")


def _git(*args, check=False) -> subprocess.CompletedProcess:
    r = subprocess.run(["git", *args], capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} → {r.returncode}: {r.stderr.strip()[:300]}")
    return r


def _rebase_active() -> bool:
    gd = _git("rev-parse", "--git-dir").stdout.strip() or ".git"
    return os.path.isdir(os.path.join(gd, "rebase-merge")) or os.path.isdir(os.path.join(gd, "rebase-apply"))


def _conflicted() -> list[str]:
    out = _git("diff", "--name-only", "--diff-filter=U").stdout
    return [x for x in out.splitlines() if x.strip()]


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _log(msg: str) -> None:
    print(f"[commit_and_push] {msg}", flush=True)


def notnetz(reason: str, out_dir: str) -> str:
    """Patch der lokalen Commits + Kopien der geänderten Dateien. Raise nie."""
    try:
        os.makedirs(out_dir, exist_ok=True)
        base = _git("merge-base", "HEAD", "origin/main").stdout.strip() or "origin/main"
        _git("format-patch", f"{base}..HEAD", "-o", out_dir)
        files = [f for f in _git("diff", "--name-only", f"{base}..HEAD").stdout.splitlines() if f]
        for f in files:
            if os.path.isfile(f):
                dst = os.path.join(out_dir, "dateien", f)
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copy2(f, dst)
        with open(os.path.join(out_dir, "INFO.txt"), "w", encoding="utf-8") as fh:
            fh.write(f"Grund: {reason}\nZeit: {_now()}\nCommit: {_git('rev-parse', 'HEAD').stdout.strip()}\n"
                     f"Basis: {base}\nDateien: {len(files)}\n\nNachholen ohne Datei-Arbeit (Tageslauf neu "
                     f"starten): {tap_hint()}\n")
        return out_dir
    except Exception as exc:  # noqa: BLE001
        _log(f"Notnetz unvollständig: {type(exc).__name__}")
        return out_dir


def tap_hint() -> str:
    """Nachhol-Hinweis passend zur Phase (Guardian #769)."""
    phase = os.environ.get("RUN_PHASE", "")
    if phase == "postclose":
        return (f"Nachholen: {WORKFLOW_URL} → Run workflow → run_phase postclose "
                f"(bis 09:30 ET des Folgehandelstags)")
    return (f"Nachholen: {WORKFLOW_URL} → Run workflow → run_phase {phase or 'wie dieser Lauf'} "
            f"(Vorschau: jederzeit; Daten des Abends kommen mit dem Postclose)")


def send_ntfy(reason: str) -> None:
    topic = os.environ.get("NTFY_TOPIC", "").strip()
    if not topic:
        return
    phase = os.environ.get("RUN_PHASE", "?")
    body = (f"Tageslauf ({phase}) konnte nicht pushen: {reason}. {tap_hint()}. "
            f"Notnetz-Artefakt liegt am Lauf.")
    try:
        req = urllib.request.Request(f"https://ntfy.sh/{topic}", data=body.encode("utf-8"),
                                     headers={"Title": "Tageslauf: Push gescheitert",
                                              "Priority": "high", "Tags": "warning",
                                              "Click": WORKFLOW_URL})
        urllib.request.urlopen(req, timeout=10).read()
    except Exception as exc:  # noqa: BLE001
        _log(f"ntfy fehlgeschlagen: {type(exc).__name__}")


def _append_log(entry: dict) -> None:
    with open(LOG_FILE, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False, sort_keys=True) + "\n")


_RETRY_PUSH = ("fetch first", "non-fast-forward", "[rejected]", "failed to push some refs",
               "cannot lock ref")
_TRANSIENT = ("could not resolve host", "unable to access", "timed out", "connection reset",
              "the remote end hung up", "502", "503", "504", "500 ")


def _push_retryable(stderr: str) -> bool:
    """Nur „Ref hat sich bewegt“ wiederholen — 403/Rechte/gesperrt sofort laut
    (CLAUDE.md Merge-Disziplin c: bei 403 kein Retry-Reflex)."""
    e = stderr.lower()
    if "403" in e or "permission" in e or "denied" in e or "protected branch" in e:
        return False
    return any(k in e for k in _RETRY_PUSH) or any(k in e for k in _TRANSIENT)


def _attempt(attempt: int, resolved: list[dict]) -> tuple[str, str | None]:
    """Ein Versuch. Returnt ("ok"|"retry"|"fail", Grund)."""
    pull = _git("pull", "--rebase", "origin", "main")
    if pull.returncode != 0:
        if not _rebase_active():
            dirty = _git("status", "--porcelain").stdout.strip()
            if dirty:
                _log("git pull --rebase scheiterte vor Rebase-Start: nicht ge-add-ete Datei(en)")
                print(dirty, flush=True)
                return "fail", "pull_vor_rebase_nicht_geaddet"
            full = pull.stderr.strip()
            err = full[:160]
            if any(k in full.lower() for k in _TRANSIENT):
                _log(f"git pull: vorübergehender Fehler ({err}) — neuer Versuch")
                return "retry", f"pull_voruebergehend:{err}"
            return "fail", f"pull_fehler:{err}"
        conf = _conflicted()
        other = [f for f in conf if not f.endswith(".json")]
        if other or attempt > 1:
            why = ("konflikt_nicht_json:" + ",".join(other)) if other else \
                  ("konflikt_json_ab_versuch_2:" + ",".join(conf))
            _log(f"Abbruch ({why}) — kein stilles Überschreiben")
            _git("rebase", "--abort")
            return "fail", why
        for f in conf:
            _git("checkout", "--ours", "--", f, check=True)
            _git("add", "--", f, check=True)
            resolved.append({"datei": f, "regel": "json_fremder_stand", "versuch": attempt})
            _log(f"Konflikt gelöst: {f} → Regel json_fremder_stand (Stand des anderen Laufs)")
        cont = subprocess.run(["git", "rebase", "--continue"], capture_output=True, text=True,
                              env={**os.environ, "GIT_EDITOR": "true"})
        if cont.returncode != 0 or _rebase_active():
            _git("rebase", "--abort")
            return "fail", "rebase_continue_fehlgeschlagen"
    if resolved or attempt > 1:
        _append_log({"zeit": _now(), "lauf": os.environ.get("GITHUB_RUN_ID"),
                     "phase": os.environ.get("RUN_PHASE"), "versuch": attempt,
                     "geloest": list(resolved)})
        _git("add", LOG_FILE, check=True)
        c = _git("commit", "-m", "push_conflict_log: Konflikt/Wiederholung protokolliert")
        if c.returncode != 0:
            _log(f"Log-Commit fehlgeschlagen: {c.stderr.strip()[:160]}")
        resolved.clear()
    push = _git("push", "origin", "main")
    if push.returncode == 0:
        _log(f"gepusht (Versuch {attempt})")
        return "ok", None
    full = push.stderr.strip()
    err = full[:160]
    _log(f"Push abgelehnt (Versuch {attempt}): {err}")
    if _push_retryable(full):
        return "retry", f"push_abgelehnt:{err}"
    return "fail", f"push_fehler:{err}"


def run(*, sleep=time.sleep, scale: float | None = None) -> int:
    if scale is None:
        try:
            scale = float(os.environ.get("PUSH_RETRY_SLEEP_SCALE", "1"))
        except ValueError:
            scale = 1.0
    resolved: list[dict] = []
    reason = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            status, reason = _attempt(attempt, resolved)
        except Exception as exc:  # noqa: BLE001 — nie am Notnetz vorbei (Guardian #769)
            if _rebase_active():
                _git("rebase", "--abort")
            status, reason = "fail", f"fehler:{type(exc).__name__}"
            _log(f"Ausnahme im Versuch {attempt}: {type(exc).__name__}: {str(exc)[:160]}")
        if status == "ok":
            return 0
        if status == "fail":
            break
        if attempt < MAX_ATTEMPTS:
            sleep(PAUSES_S[attempt - 1] * scale)
    else:
        reason = f"nach_{MAX_ATTEMPTS}_versuchen:{reason}"
    out = os.environ.get(NOTNETZ_DIR_ENV) or os.path.join(os.environ.get("RUNNER_TEMP", "."), "push_notnetz")
    notnetz(reason or "unbekannt", out)
    _log(f"GESCHEITERT: {reason} — Notnetz in {out}; {tap_hint()}")
    send_ntfy(reason or "unbekannt")
    return 1


if __name__ == "__main__":
    sys.exit(run())
