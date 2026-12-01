#!/usr/bin/env python3
"""Mock-Test scripts/commit_and_push.py (Kurzplan B, PR 1). Wegwerf-Repos, kein Netz.

Stellt Tageslauf (Klon A, ruft das Skript) und einen zweiten Schreiber (Klon B,
z. B. KI-Lauf) gegen ein lokales Bare-Repo nach."""
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "commit_and_push.py"
FAILS: list[str] = []


def check(cond, msg):
    print(("OK   " if cond else "FAIL ") + msg)
    if not cond:
        FAILS.append(msg)


def git(cwd, *a, check_=True):
    r = subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True)
    if check_ and r.returncode != 0:
        raise RuntimeError(f"git {a}: {r.stderr}")
    return r


def setup(tmp):
    bare = os.path.join(tmp, "remote.git")
    git(tmp, "init", "--bare", "-b", "main", bare)
    seed = os.path.join(tmp, "seed")
    git(tmp, "clone", bare, seed)
    for c in (("user.email", "t@example.invalid"), ("user.name", "t")):
        git(seed, "config", *c)
    with open(os.path.join(seed, ".gitattributes"), "w") as fh:
        fh.write("coverage_history.jsonl merge=union\npush_conflict_log.jsonl merge=union\n")
    with open(os.path.join(seed, "coverage_history.jsonl"), "w") as fh:
        fh.write('{"run":"alt"}\n')
    with open(os.path.join(seed, "app_data.json"), "w") as fh:
        fh.write('{"a":1}')
    with open(os.path.join(seed, "index.html"), "w") as fh:
        fh.write("<p>alt</p>\n")
    git(seed, "add", "-A")
    git(seed, "commit", "-m", "seed")
    git(seed, "push", "origin", "main")
    clones = {}
    for n in ("A", "B", "C"):
        d = os.path.join(tmp, n)
        git(tmp, "clone", bare, d)
        for c in (("user.email", f"{n}@example.invalid"), ("user.name", n)):
            git(d, "config", *c)
        clones[n] = d
    return bare, clones


def write(d, name, txt, append=False):
    with open(os.path.join(d, name), "a" if append else "w") as fh:
        fh.write(txt)


def commit_push(d, msg):
    git(d, "add", "-A")
    git(d, "commit", "-m", msg)
    git(d, "push", "origin", "main")


def run_script(d, tmp):
    env = {**os.environ, "PUSH_RETRY_SLEEP_SCALE": "0", "NTFY_TOPIC": "",
           "PUSH_NOTNETZ_DIR": os.path.join(tmp, "notnetz"), "RUN_PHASE": "postclose",
           "GITHUB_RUN_ID": "123"}
    return subprocess.run([sys.executable, str(SCRIPT)], cwd=d, capture_output=True, text=True, env=env)


def remote_file(bare, tmp, name):
    v = os.path.join(tmp, "verify")
    if os.path.exists(v):
        git(v, "pull", "-q", "origin", "main")
    else:
        git(tmp, "clone", "-q", bare, v)
    p = os.path.join(v, name)
    return open(p).read() if os.path.exists(p) else None


# 1) Fall 24.11.: beide hängen an coverage an und ändern app_data.json
with tempfile.TemporaryDirectory() as t:
    bare, c = setup(t)
    write(c["B"], "coverage_history.jsonl", '{"run":"ki"}\n', append=True)
    write(c["B"], "app_data.json", '{"a":1,"ki":2}')
    commit_push(c["B"], "KI")
    write(c["A"], "coverage_history.jsonl", '{"run":"daily"}\n', append=True)
    write(c["A"], "app_data.json", '{"a":1,"daily":3}')
    write(c["A"], "index.html", "<p>neu</p>\n")
    git(c["A"], "add", "-A"); git(c["A"], "commit", "-m", "Daily")
    r = run_script(c["A"], t)
    cov = remote_file(bare, t, "coverage_history.jsonl") or ""
    log = remote_file(bare, t, "push_conflict_log.jsonl") or ""
    check(r.returncode == 0, f"Fall 24.11.: grün (rc {r.returncode})")
    check('"ki"' in cov and '"daily"' in cov and cov.count("\n") == 3, "coverage: Zeilen BEIDER Seiten (union)")
    check(remote_file(bare, t, "index.html") == "<p>neu</p>\n", "index.html des Tageslaufs gepusht")
    check(remote_file(bare, t, "app_data.json") == '{"a":1,"ki":2}'
          and "json_fremder_stand" in log and "app_data.json" in log,
          "app_data.json: heutige Regel (fremder Stand) — jetzt protokolliert in push_conflict_log.jsonl")
    check("Konflikt gelöst: app_data.json" in r.stdout, "Log-Zeile mit Datei und Regel")

# 2) dritter Commit zwischen Rebase und Push (pre-push-Hook) → zweiter Versuch grün
with tempfile.TemporaryDirectory() as t:
    bare, c = setup(t)
    hook = os.path.join(c["A"], ".git", "hooks", "pre-push")
    flag = os.path.join(t, "hook_done")
    with open(hook, "w") as fh:
        fh.write(f"""#!/bin/sh
if [ ! -f "{flag}" ]; then
  touch "{flag}"
  cd "{c['C']}" && echo '{{"run":"dritter"}}' >> coverage_history.jsonl && git add -A && git commit -qm dritter && git push -q origin main
fi
exit 0
""")
    os.chmod(hook, 0o755)
    write(c["A"], "coverage_history.jsonl", '{"run":"daily"}\n', append=True)
    git(c["A"], "add", "-A"); git(c["A"], "commit", "-m", "Daily")
    r = run_script(c["A"], t)
    cov = remote_file(bare, t, "coverage_history.jsonl") or ""
    log = remote_file(bare, t, "push_conflict_log.jsonl") or ""
    check(r.returncode == 0 and "gepusht (Versuch 2)" in r.stdout,
          f"dritter Commit dazwischen: Versuch 1 abgelehnt, Versuch 2 grün ({r.stdout.strip()[-80:]})")
    check('"dritter"' in cov and '"daily"' in cov, "Zeilen beider Seiten nach Wiederholung")
    check('"versuch": 2' in log, "Wiederholung protokolliert (Versuch 2)")

# 3) unbekannte/nicht-JSON-Datei im Konflikt → rot, nichts gepusht, Notnetz da
with tempfile.TemporaryDirectory() as t:
    bare, c = setup(t)
    write(c["B"], "index.html", "<p>fremd</p>\n")
    commit_push(c["B"], "fremd")
    head_before = git(c["B"], "rev-parse", "HEAD").stdout.strip()
    write(c["A"], "index.html", "<p>daily</p>\n")
    git(c["A"], "add", "-A"); git(c["A"], "commit", "-m", "Daily")
    r = run_script(c["A"], t)
    nn = os.path.join(t, "notnetz")
    patches = [f for f in os.listdir(nn) if f.endswith(".patch")] if os.path.isdir(nn) else []
    check(r.returncode == 1 and "konflikt_nicht_json:index.html" in r.stdout, f"nicht-JSON-Konflikt: rot ({r.returncode})")
    check(git(c["B"], "ls-remote", "origin", "main").stdout.split()[0] == head_before, "nichts gepusht")
    check(bool(patches) and os.path.isfile(os.path.join(nn, "dateien", "index.html"))
          and "postclose" in open(os.path.join(nn, "INFO.txt")).read(),
          "Notnetz: Patch, geänderte Dateien, INFO mit Tap-Weg")
    check("daily-squeeze-report.yml" in r.stdout, "Log nennt den Tap-Weg (Workflow-Link)")

# 4) JSON-Konflikt erst ab Versuch 2 → laut statt still (Wiederholung darf die stille Regel nicht vermehren)
with tempfile.TemporaryDirectory() as t:
    bare, c = setup(t)
    hook = os.path.join(c["A"], ".git", "hooks", "pre-push")
    flag = os.path.join(t, "hook_done")
    with open(hook, "w") as fh:
        fh.write(f"""#!/bin/sh
if [ ! -f "{flag}" ]; then
  touch "{flag}"
  cd "{c['C']}" && echo '{{"a":1,"c":9}}' > app_data.json && git add -A && git commit -qm c && git push -q origin main
fi
exit 0
""")
    os.chmod(hook, 0o755)
    write(c["A"], "app_data.json", '{"a":1,"daily":3}')
    git(c["A"], "add", "-A"); git(c["A"], "commit", "-m", "Daily")
    r = run_script(c["A"], t)
    check(r.returncode == 1 and "konflikt_json_ab_versuch_2:app_data.json" in r.stdout,
          "JSON-Konflikt ab Versuch 2 → rot (keine zusätzliche stille Lösung)")
    check((remote_file(bare, t, "app_data.json") or "").strip() == '{"a":1,"c":9}', "nichts vom Tageslauf gepusht")

# 5) ohne Konflikt: ein Versuch, kein Log-Eintrag
with tempfile.TemporaryDirectory() as t:
    bare, c = setup(t)
    write(c["A"], "index.html", "<p>x</p>\n")
    git(c["A"], "add", "-A"); git(c["A"], "commit", "-m", "Daily")
    r = run_script(c["A"], t)
    check(r.returncode == 0 and "gepusht (Versuch 1)" in r.stdout
          and remote_file(bare, t, "push_conflict_log.jsonl") is None,
          "ohne Konflikt: Versuch 1, kein Log-Eintrag, unverändertes Verhalten")

# 5b) 403/Rechte → kein Retry-Reflex, sofort laut (CLAUDE.md Merge-Disziplin c)
with tempfile.TemporaryDirectory() as t:
    bare, c = setup(t)
    hook = os.path.join(c["A"], ".git", "hooks", "pre-push")
    with open(hook, "w") as fh:
        fh.write("#!/bin/sh\necho 'remote: Permission to repo denied (403)' >&2\nexit 1\n")
    os.chmod(hook, 0o755)
    write(c["A"], "index.html", "<p>x</p>\n")
    git(c["A"], "add", "-A"); git(c["A"], "commit", "-m", "Daily")
    r = run_script(c["A"], t)
    check(r.returncode == 1 and "Push abgelehnt (Versuch 2)" not in r.stdout and "push_fehler" in r.stdout,
          "403 beim Push: kein zweiter Versuch, laut mit Grund")
    check(os.path.isfile(os.path.join(t, "notnetz", "INFO.txt")), "403: Notnetz da")

# 5c) Ausnahme im Auflöser (modify/delete-Konflikt in .json) → nie am Notnetz vorbei
with tempfile.TemporaryDirectory() as t:
    bare, c = setup(t)
    git(c["B"], "rm", "-q", "app_data.json")
    git(c["B"], "commit", "-qm", "del"); git(c["B"], "push", "-q", "origin", "main")
    write(c["A"], "app_data.json", '{"a":1,"daily":3}')
    git(c["A"], "add", "-A"); git(c["A"], "commit", "-m", "Daily")
    r = run_script(c["A"], t)
    st = git(c["A"], "status", check_=False).stdout
    check(r.returncode == 1 and os.path.isfile(os.path.join(t, "notnetz", "INFO.txt"))
          and not os.path.isdir(os.path.join(c["A"], ".git", "rebase-merge"))
          and not os.path.isdir(os.path.join(c["A"], ".git", "rebase-apply")) and "GESCHEITERT" in r.stdout,
          f"Ausnahme/Sonderkonflikt: rot, Notnetz da, kein halber Rebase ({r.stdout.strip()[-120:]})")

# 5d) Tap-Hinweis passt zur Phase
sys.path.insert(0, str(ROOT))
import scripts.commit_and_push as cp  # noqa: E402
os.environ["RUN_PHASE"] = "premarket"
h_pre = cp.tap_hint()
os.environ["RUN_PHASE"] = "postclose"
h_post = cp.tap_hint()
check("run_phase premarket" in h_pre and "09:30" not in h_pre and "run_phase postclose" in h_post
      and "09:30 ET" in h_post, "Tap-Hinweis: Premarket ohne 09:30-Grenze, Postclose mit")

# 6) Pausen: Summe 130 s, deutlich unter dem Job-Timeout (10 min)
check(sum(cp.PAUSES_S) == 130 and cp.MAX_ATTEMPTS == 5 and len(cp.PAUSES_S) == cp.MAX_ATTEMPTS - 1,
      "5 Versuche, Pausen 10/20/40/60 s (130 s)")

print()
if FAILS:
    print(f"{len(FAILS)} FEHLER")
    sys.exit(1)
print("OK — alle Checks grün")
