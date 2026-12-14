#!/usr/bin/env python3
"""Leck-Sperre vor dem Commit des Tageslaufs (Easy-Entscheid 14.12.2026,
Auflage 2 zum KI-Schatten v2, Weg A).

Seit Weg A liegt ``ANTHROPIC_API_KEY`` im Schritt „Generate squeeze report“
des Tageslaufs. Kein Code schreibt ihn in eine Datei — diese Sperre ist die
zweite Sicherung dafür: Sie prüft jede geänderte, neue oder umbenannte Datei
im Arbeitsbaum (``git status``, inkl. nicht verfolgter Dateien) auf
Schlüssel-Muster. ``.gz``-Dateien werden entpackt geprüft.

Treffer → Exit 1 (Lauf rot, der Commit-Schritt danach läuft nicht, nichts
wird gepusht) + ntfy-Meldung. Ausgabe nennt nur Dateinamen und Anzahl, NIE
den Treffer-Inhalt. Nicht lesbare Datei → ebenfalls rot (lieber ein
Fehlalarm als ein unbemerktes Leck).

Muster: Anthropic-Schlüssel (Präfix „sk“ + „-ant-“). Der Präfix steht hier
bewusst nie am Stück, damit diese Datei selbst nicht anschlägt.
"""
from __future__ import annotations

import gzip
import os
import re
import subprocess
import sys
import urllib.request

_PREFIX = "sk" + "-ant-"
PATTERNS: tuple[re.Pattern[bytes], ...] = (
    # Form echter Schlüssel: Präfix + Art + zwei Ziffern + "-" + langer Rest
    # (z. B. api03-…). Kein Buchstabe/Ziffer direkt davor (keine Wortmitte).
    # Der Platzhalter mit „…“ im Hilfetext von index.html trifft nicht.
    re.compile(rb"(?<![A-Za-z0-9])" + re.escape(_PREFIX).encode()
               + rb"[a-z]+[0-9]{2}-[A-Za-z0-9_\-]{20,}"),
)
GZ_MAX_BYTES = 200 * 1024 * 1024   # Schutz gegen sehr große Archive


def changed_files(repo: str = ".") -> list[str]:
    """Pfade aller geänderten/neuen/umbenannten Dateien (ohne gelöschte)."""
    out = subprocess.run(
        ["git", "status", "--porcelain=v1", "-z", "--untracked-files=all"],
        cwd=repo, capture_output=True, check=True).stdout
    parts = out.split(b"\0")
    paths: list[str] = []
    i = 0
    while i < len(parts):
        rec = parts[i]
        i += 1
        if len(rec) < 4:
            continue
        xy, path = rec[:2].decode(), rec[3:].decode("utf-8", "surrogateescape")
        if "R" in xy or "C" in xy:
            i += 1   # nächster Eintrag ist der alte Pfad
        if xy.strip() == "D" or (xy[0] == "D" and xy[1] in " D"):
            continue
        paths.append(path)
    return paths


def _read(path: str) -> bytes:
    with open(path, "rb") as fh:
        data = fh.read()
    if path.endswith(".gz"):
        with gzip.open(path, "rb") as gz:
            data = data + b"\n" + gz.read(GZ_MAX_BYTES)
    return data


def scan(paths: list[str], repo: str = ".") -> tuple[list[str], list[str]]:
    """→ (Dateien mit Treffer, nicht lesbare Dateien)."""
    hits: list[str] = []
    unreadable: list[str] = []
    for p in paths:
        full = os.path.join(repo, p)
        if os.path.islink(full) or os.path.isdir(full) or not os.path.exists(full):
            continue
        try:
            data = _read(full)
        except Exception:
            unreadable.append(p)
            continue
        if any(pat.search(data) for pat in PATTERNS):
            hits.append(p)
    return hits, unreadable


def send_ntfy(text: str) -> None:
    topic = os.environ.get("NTFY_TOPIC", "").strip()
    if not topic:
        return
    try:
        req = urllib.request.Request(
            f"https://ntfy.sh/{topic}", data=text.encode("utf-8"),
            headers={"Title": "Leck-Sperre: Tageslauf gestoppt",
                     "Priority": "urgent", "Tags": "rotating_light"},
            method="POST")
        urllib.request.urlopen(req, timeout=10).read()
    except Exception as exc:
        print(f"[leak_check] ntfy fehlgeschlagen: {type(exc).__name__}")


def main(repo: str = ".", notify=send_ntfy) -> int:
    try:
        paths = changed_files(repo)
    except Exception as exc:
        msg = f"git status nicht lesbar ({type(exc).__name__}) — Lauf gestoppt."
        print(f"[leak_check] ROT: {msg}")
        notify(f"Leck-Sperre: {msg} Nichts gepusht.")
        return 1
    hits, unreadable = scan(paths, repo)
    if hits or unreadable:
        teile = []
        if hits:
            teile.append(f"Schlüssel-Muster in {len(hits)} Datei(en): "
                         + ", ".join(sorted(hits)))
        if unreadable:
            teile.append(f"{len(unreadable)} Datei(en) nicht lesbar: "
                         + ", ".join(sorted(unreadable)))
        msg = " · ".join(teile)
        print(f"[leak_check] ROT: {msg} — nichts committet, nichts gepusht.")
        notify(f"Leck-Sperre hat den Tageslauf gestoppt: {msg}. Nichts gepusht. "
               "Schlüssel sofort widerrufen und neu anlegen, dann Ursache prüfen.")
        return 1
    print(f"[leak_check] OK: {len(paths)} geänderte Datei(en) geprüft, kein Schlüssel-Muster.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
