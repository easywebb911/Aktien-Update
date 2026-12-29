# Entwicklungsregeln — Aktien-Update

## Git-Workflow (PR-only)

**ALLE Änderungen** — Code, Doku **und** Config — gehen über Pull Request.

- Branch-Name-Pattern: `claude/<kurze-beschreibung>-<random>`
- Direkt-auf-`main` ist **nicht möglich** (Sandbox-Restriktion seit
  09.05.2026: alle `main`-Pushes — auch reine Doku — werden mit
  HTTP 403 abgewiesen). Branch-Pushes funktionieren weiterhin.

### Auto-Merge-Regel (ab 15.05.2026, finalisiert 16.05.2026)

Claude Code mergt PRs **selbst** sobald Tests grün sind. Den Branch räumt
GitHub beim Merge selbst auf (`delete_branch_on_merge`); Claude löscht keine
Branches (seit 12.11.2026, Regel „Zerstörerische Befehle“).

**Wichtig (Verfeinerung 16.05.2026, angeglichen 04.08.2026):** Subagent
(`squeeze-guardian`) ist im **Urteil Bonus, kein Gatekeeper** — sein Ergebnis
blockiert den Merge nicht. Der **Lauf selbst** ist aber seit der Stehenden
Regel (04.08.2026, Abschnitt „squeeze-guardian" unten) vor **jedem**
Self-Merge Pflicht, auch bei den Auto-Merge-Klassen (Doku, Helper-Refactor,
CSS-Tweaks). Der PostToolUse-`echo`-Hook springt nicht zuverlässig an und
spawnt den Agent ohnehin nicht — deshalb wird der Guardian **modell-initiiert**
(Task/Agent-Tool) aufgerufen, statt auf den Hook zu warten. Nach dem
durchgeführten Lauf (mit Bericht) reicht für Auto-Merge: Tests grün + keine
Review-Comments. Hat er Findings, diese zuerst adressieren und neu pushen.

### squeeze-guardian: Architektur-Routine (Disziplin, KEINE Automatik)

**Stehende Regel (ab 04.08.2026) — Guardian-Lauf vor JEDER Ready-Meldung und
JEDEM Self-Merge, ungefragt, ohne Ausnahme.** Vor jeder Ready-Meldung und vor
jedem Self-Merge läuft der `squeeze-guardian` über den PR — **ungefragt** (Easy
muss nicht daran erinnern) und **ohne Ausnahme**, auch bei kleinen oder reinen
Doku-PRs. Sein Ergebnis gehört **immer** in den Bericht: wenn er nichts findet
ebenso wie — besonders — wenn er etwas findet. Findings werden **zuerst**
bewertet und behoben oder begründet zurückgewiesen; **erst danach** Ready melden
bzw. mergen.

Er bleibt **Zweitblick, KEIN Gatekeeper:** sein Schweigen ist **kein** Nachweis
von Korrektheit und ersetzt die eigene Prüfung nicht. Er darf nie zum Häkchen
werden, das die Sorgfalt ersetzt. (Kein Widerspruch zum „Bonus, kein
Gatekeeper" unten: das **Urteil** bleibt advisory — verpflichtend ist nur, dass
der Lauf **stattfindet** und **berichtet** wird.)

Der Lauf bleibt **modell-initiiert** (Task/Agent-Tool in der Session) — **keine
GitHub-Actions-Automatisierung** dafür (Headless verworfen 03.06.2026; die
Automatisierbarkeit ist eine separate, ungeprüfte Machbarkeitsfrage).

**Verhältnis zur früheren Formulierung (04.08.2026 direkt angeglichen, nicht
still geglättet):** Diese Regel **verschärfte** drei ältere Stellen — (a) die
Routine-Formulierung „EMPFOHLEN, nicht zwingend" samt Beschränkung auf
manuell-Merge-pflichtige PRs (unten in diesem Abschnitt), (b) die
Auto-Merge-Notiz „Nicht darauf warten" für Doku/Helper/CSS (Abschnitt
Auto-Merge-Regel oben) und (c) „der Agent-Aufruf ist nur noch für die
nicht-automatisierbare Architektur-Semantik nötig" (unten). Diese drei Stellen
sind mit dem Folge-Doku-PR (04.08.2026) **selbst an die Stehende Regel
angeglichen** — sie tragen jetzt inline die „Lauf bei jedem PR Pflicht"-Aussage,
kein Querverweis-Notbehelf und kein stehengelassener Widerspruch mehr.
**Unverändert** bleiben die **Merge-Klassen selbst** (welche PRs auto- vs.
manuell-Merge sind — die Listen unten/oben), die **Validierungs-Kriterien** und
der **advisory Charakter des Urteils** (Non-Determinismus, kein Gatekeeper,
Mensch validiert Bedeutung); hinzu kommt allein der vorgeschaltete Pflicht-Lauf
mit Pflicht-Bericht bei **jedem** PR, inkl. der Auto-Merge-Klassen.

**Ehrliche Mechanik-Klarstellung (Diagnose 01.06.2026):** Der
`squeeze-guardian`-Hook (`.claude/settings.json`, PostToolUse) ist ein
reiner `echo`-Reminder — er **spawnt den Agent NICHT**. Ein
command-Hook kann technisch keinen Subagent aufrufen; ein echter
Agent-Spawn ist in Claude Code **immer modell-initiiert** (Task/Agent-
Tool). „Architektur-Konformität automatisch nach jedem Edit prüfen"
ist in dieser Umgebung **strukturell nicht erreichbar** — es bleibt
bewusst Modell-Urteil. (Den Hook NICHT zum `prompt`/`agent`-Hook
umbauen: Verfügbarkeit unbestätigt, liefe nach jedem Edit, bliebe
meldend — verworfen.)

**Routine (Pflicht-Lauf, advisory-Urteil — modell-initiiert):** Vor der
Ready-Meldung **jedes** PR — beide Merge-Klassen, ohne Ausnahme (Stehende
Regel oben) — den **`squeeze-guardian`-Agent EXPLIZIT aufrufen**
(Task/Agent-Tool, modell-initiiert in der Session) für einen
Architektur-Zweitblick (Konformität gegen CLAUDE.md/SESSION_HANDOVER, tote
Call-Sites, Krypto-Sanity). Am gewichtigsten ist dieser Zweitblick bei
**manuell-Merge-pflichtigen** PRs (Score-/Conviction-/Filter-/Exit-Logik, neue
Workflows/Schemas/APIs, Krypto/Token-Auth, UI-kritisch — siehe Ausnahmen-Liste
unten); der **Lauf** ist aber bei **jedem** PR Pflicht, auch bei den
Auto-Merge-Klassen. Fester, **verpflichtender** Schritt im PR-Status-Flow —
sein **Urteil** bleibt aber ausdrücklich **BONUS, kein Gatekeeper**:

- Sein Urteil ist **nicht-deterministisch** (gleicher Diff → ggf. andere
  Findings) und hat NICHT das Gewicht eines bestandenen Tests.
- Er **ersetzt NICHT Easys Bedeutungs-Validierung** — er prüft Architektur-
  *Mechanik*, nicht ob eine Score-/Filter-Änderung *trading-klug* ist. Die
  Bedeutungs-Freigabe bleibt menschlich (Nordstern: Maschine prüft Mechanik,
  Mensch validiert Bedeutung).
- Liefert der (immer durchgeführte) Lauf keine Findings → das blockiert
  **nichts**; lokale Tests grün + keine Review-Comments — nach dem
  Guardian-Lauf mit Bericht und mit fertig gelaufenem `pr-checks.yml`
  (seit 01.11.2026, Regel „Merge- und Datenkorrektur-Disziplin") — bleibt
  die kanonische Freigabe. Der **Lauf**
  ist Pflicht, aber bewusst **keine GitHub-Actions-Automatik**, sondern
  modell-initiierte Disziplin (Diagnose 03.06.2026: Headless-Automatisierung
  verworfen — Non-Determinismus, Selbst-Review-Blindheit, Alarm-Müdigkeit,
  Auto-Merge-Linie).

**Was deterministisch mit-abgedeckt ist:** Der **Token-Krypto-Teil** des
Guardian-Checks läuft seit 01.06. als harter CI-Lint
`scripts/lint_token_crypto.py` (im Workflow-Lint-Gate + Self-Merge-Lauf,
blockierend). Der **eigenständige Mehrwert** des Agent-Laufs liegt damit in
der **nicht-automatisierbaren Architektur-Semantik** — der Krypto-Teil ist
redundant über den Lint deterministisch abgesichert. Am **Pflicht-Lauf**
ändert das nichts: der Guardian läuft trotzdem vor **jedem** PR (Stehende
Regel oben); der Lint deckt nur eine Teil-Dimension zusätzlich hart ab.

**Ausnahmen — manueller Easy-Merge mit Code-Review-Pflicht:**

- Neue Workflow-Dateien (`.github/workflows/*.yml` neu angelegt)
- Neue JSON-Schemas (neue Top-Level-Keys in `app_data.json`,
  `positions[ticker]`, `closed_trades[i]`, `backtest_history.json`,
  neue JSONL-Schemas)
- Neue API-Integrationen (neue externe Datenquellen)
- Score-/Conviction-/Filter-Logik-Änderungen (`score()`,
  `score_bonus()`, `apply_*`, `compute_*_score`, `_compute_sub_scores`,
  Filter-Schwellen, Conviction-Komponenten-Gewichte)

**Auto-Merge erlaubt für:**

- Doku-PRs (CLAUDE.md, SESSION_HANDOVER, Spec-Updates)
- Frontend-Tweaks (Display-Labels, UI-Refresh, CSS-Anpassungen)
- Workflow-Tweaks innerhalb existierender YAMLs (Cron-Offsets,
  `git add`-Listen, Permission-Fixes)
- Helper-Refactor (Modul-Umzüge, gemeinsame Abstraktionen)
- State-Logging (`log.info`/`log.warning`, Diagnose-Verbesserungen)
- Mock-Test-Erweiterungen
- Backward-compat-Aliase

Im Zweifel: lieber Easy-Merge anfragen als Auto-Merge.

### PR-Status-Meldung nach Push

Das Repo hat **genau einen** GitHub-Actions-PR-Check:
`.github/workflows/pr-checks.yml` (`on: pull_request`, seit 03.06.2026).
Er fährt 5 deterministische Checks (4 Lints + Outer-Page-Golden-Test) und
liefert ein **`check_run`-Event** (rot/grün) an den PR.

**Wichtig — der Check ist ADVISORY, nicht required:** er blockiert den
Merge NICHT (keine Branch-Protection-Einstellung). Die Self-Merge-Mechanik
bleibt unberührt — Claude merged weiter via MCP nach grünen lokalen Tests.
Der CI-Check ist ein **zusätzliches Sicherheitsnetz** (fängt still gerissene
Golden-/Lint-Brüche, siehe PR #313), kein Gatekeeper. **Seit 01.11.2026:
vor dem Merge fertig laufen lassen** (siehe Regel „Merge- und Datenkorrektur-
Disziplin" unten) — das Ergebnis bleibt advisory. Bei Rot: nachfixen,
neu pushen, dann mergen — oder nur mergen, wenn die Ursache bekannt und
im PR-Text begründet ist (Regel (b) unten; bei rotem
`lint_protected_zones` gilt allein die protected-ok-Label-Regel).
**Kein** anderer Workflow triggert auf PR-Push (die Cron-Workflows laufen
unverändert nur per `schedule`/`dispatch`/`push to main`).

**Konsequenz fürs Warten:** Nach PR-Push KANN jetzt ein `check_run`-Event
kommen (von pr-checks.yml). Das passive Warten darauf bleibt trotzdem
**kein** Standard-Abschluss — erst die Status-Meldung absetzen (siehe
Tabelle), dann ggf. auf das Check-Ergebnis reagieren, falls
`subscribe_pr_activity` aktiv ist.

**Regel nach PR-Push** — direkt eine Status-Meldung absetzen je nach
PR-Klassifikation:

| Klassifikation | Lokale Validierung | Standard-Abschluss-Meldung |
|---|---|---|
| **Auto-Merge erlaubt** | Mock-Tests grün + AST-Compile grün + Linter grün + `pr-checks.yml` fertig gelaufen (seit 01.11.2026) | Direkt mergen, „PR #N gemerged“ (Branch räumt GitHub auf) |
| **Manuell-Merge-Pflicht** (Score-Logik, neue Schemas, neue Workflows) | dito | „PR #N **ready for merge** — wartet auf Easy-Freigabe (Klassifikation: \<grund\>)" |
| **Lokale Tests rot** | irgendein Check fehlgeschlagen | „PR #N **gepusht aber blockiert** — \<konkrete Fehlermeldung\>" |

**Quer zur Tabelle (seit 04.08.2026):** Für **beide** Merge-Klassen gilt
zusätzlich die **Stehende Regel** aus dem `squeeze-guardian`-Abschnitt oben — der
Guardian-**Lauf + Bericht** ist **vor** jeder dieser Melde-/Merge-Aktionen
Pflicht (auch bei Auto-Merge, auch bei Doku). Klassifikation und lokale
Validierungs-Kriterien in der Tabelle bleiben unverändert; der Guardian-Lauf
kommt als **vorgeschalteter** Pflicht-Schritt hinzu (Urteil advisory, kein
Gatekeeper).

**Was Claude NICHT mehr melden soll:**

- „Warte passiv auf Webhook-Events" als Selbstzweck → die Ready-/Merge-
  Meldung kommt zuerst. Der advisory `pr-checks.yml`-Lauf liefert zwar ein
  `check_run`-Event, blockiert aber nichts — lokale Tests sind die
  kanonische Freigabe. **Angeglichen 01.11.2026:** der Merge selbst wartet
  trotzdem, bis der Lauf **fertig** ist (Ergebnis lesen, nicht passiv auf
  Events warten — Check-Status aktiv abfragen); siehe Regel „Merge- und
  Datenkorrektur-Disziplin" unten.
- „CI muss erst grün sein bevor ich mergen darf" → als Gatekeeper-Aussage
  weiterhin falsch, der Check ist advisory. **Angeglichen 01.11.2026:** er
  muss aber **fertig gelaufen** sein; bei Rot nachfixen statt mergen,
  außer die Ursache ist bekannt und im PR-Text begründet (Regel (b)
  unten; protected-zones nur über die protected-ok-Label-Regel) — sonst
  melden. Lokale Tests grün + keine Review-Comments + Check
  durchgelaufen reicht.

**Ausnahme — `subscribe_pr_activity` aktiv:** Wenn Easy explizit „watch
PR #N" anweist und `subscribe_pr_activity` aufgerufen wurde, dann ist
das Warten auf Review-Comment-Webhooks legitim — diese kommen tatsächlich
(GitHub liefert Review-/Comment-Events unabhängig von CI). Trotzdem:
**erst** die Ready-for-Merge-Meldung absetzen, **dann** auf Easy/Review-
Comments warten.

**Begründung:** Status-Meldung statt Stille macht den PR-Fluss kürzer
— Easy weiß sofort ob Aktion (Merge-Freigabe) erforderlich ist oder
nicht. Spart einen Ping-Pong-Cycle pro PR.

### Outer-Page-Golden-Test — Pflicht bei output-ändernden PRs

**Harte Regel (Disziplin-Stopgap, seit 03.06.2026):** Jeder PR, der den
gerenderten HTML-Output der Outer-Page ändern KANN, muss vor dem Merge den
Golden-Test laufen lassen und bei gewollter Änderung das Golden mit-committen.

**Trigger-Set** (Änderung an einer dieser Stellen ⇒ Regel greift):
- `generate_report.py` (insb. der `generate_html_v1`-f-String, JS-Blöcke)
- `templates/*.jinja` (`head.jinja`, `card.jinja`, …)
- `config.py`-Konstanten, die in den Render-Pfad fließen (Schwellen-Anzeige,
  Methodik-Auto-Generation, Datasource-Labels etc.)

**Ablauf:**
1. `python scripts/mock_test_outer_page_golden.py` lokal laufen.
2. **Grün** → keine Output-Änderung, nichts zu tun.
3. **Rot + Änderung GEWOLLT** → `UPDATE_GOLDEN=1 python
   scripts/mock_test_outer_page_golden.py`, den Golden-Diff prüfen
   (ausschließlich die beabsichtigte Stelle — NICHT blind übermalen) und
   `tests/golden/report_outer_page.html` **im selben PR** mit-committen.
4. **Rot + Änderung UNGEWOLLT** → echter Regressions-Fund, fixen.

**Warum manuell trotz advisory CI:** `pr-checks.yml` fährt den Golden-Test
zwar automatisch auf jedem PR, ist aber **advisory** (blockiert nicht). Bug-
Verweis PR #313: der Golden-Test wurde still gerissen (Output geändert,
Golden nicht aktualisiert), erst bei PR #315 aufgefallen — weil es davor
keinen automatischen Lauf gab. Die advisory CI fängt das jetzt sichtbar
(`check_run` rot), die manuelle Disziplin schließt es VOR dem Merge.

## generate_report.py — Template-Sicherheitsregel

**Die gesamte HTML/JS-Sektion in `generate_report.py` ist ein Python-f-String.**
Das bedeutet: Python interpretiert `{ausdruck}` als Interpolation — auch innerhalb
von JavaScript-Code und JavaScript-Template-Literals.

### Pflichtprüfung nach jeder Änderung am Template

Nach jedem neu hinzugefügten JavaScript-Block **sofort prüfen**:

```bash
grep -n '\${[a-zA-Z_][a-zA-Z0-9_.]*}' generate_report.py
```

Gibt dieses Kommando **irgendeine Zeile** aus → ist ein Bug vorhanden.

### Regel: Alle `${}` in JS-Template-Literals müssen `${{}}` sein

| Kontext | Falsch ❌ | Richtig ✓ |
|---|---|---|
| JS-Template-Literal im f-String | `` `Score ${score}/100` `` | `` `Score ${{score}}/100` `` |
| JS-Template-Literal im f-String | `` `Konfidenz ${confidence}%` `` | `` `Konfidenz ${{confidence}}%` `` |
| Reguläre JS-Objekte / Dicts | `{key: value}` | `{{key: value}}` |
| Alle anderen `{...}` in JS | `if (x > 0) { ... }` | `if (x > 0) {{ ... }}` |

### Warum?

Python's f-String-Parser scannt den gesamten String nach `{...}`.
`${confidence}` wird als `$` + `{confidence}` geparst — Python versucht,
die Python-Variable `confidence` aufzulösen → `NameError: name 'confidence' is not defined`.

### Eingebettetes Prüfskript

```python
# Schnellcheck — in jedem Terminal ausführbar:
python -c "
import re, sys
src = open('generate_report.py').read()
hits = [(i+1, l.strip()) for i, l in enumerate(src.splitlines())
        if re.search(r'\\\$\{[a-zA-Z_][a-zA-Z0-9_.]*\}', l)]
if hits:
    print('FEHLER: Unescapte JS-Template-Variablen gefunden:')
    for ln, txt in hits:
        print(f'  Zeile {ln}: {txt}')
    sys.exit(1)
else:
    print('OK: Keine unescapten JS-Template-Variablen.')
"
```

---

## Lint-Regeln (CI-Gates)

Lint-Skripte unter `scripts/` laufen **vor** den Daily-Run im Workflow.
Ein Lint-Fail bricht den Workflow ab — die kaputte Version wird nicht
deployt.

### `scripts/lint_chat_template.py` — Backticks im Chat-Prompt

Prüft, dass `_buildSystem()` in `templates/chat_script.jinja` **genau
zwei Backticks** enthält (öffnender + schließender Delimiter des JS-
Template-Literals). Jede zusätzliche Backtick — typisch durch
versehentliche Markdown-Code-Notation `` ``code`` `` — bricht das
Literal vorzeitig, wirft einen `TypeError` zur Laufzeit und der
`catch`-Handler in `chatSend` rendert die Error-Message (mit dem
kompletten Prompt-Text) als rotes Chat-Bubble.

**Bug-Verweis:** `1341af9` — Hot-Fix für genau dieses Symptom.

**Workflow-Integration:** Step `Lint chat template` in
`.github/workflows/daily-squeeze-report.yml` läuft direkt vor
`Build positions.json from secret`. Ein-Befehl-Aufruf:

```bash
python scripts/lint_chat_template.py
```

Exit-Code 0 = OK, 1 = Fail. Bei Fail werden alle Backtick-Positionen
im Body relativ zum Body-Start geloggt (Zeilenkontext ±30 Zeichen),
damit man den Übeltäter direkt findet.

### `scripts/lint_jsformat_escape.py` — Unescapte `{...}` in f-Strings

Fängt die zweite Klasse von f-String-Bugs, die der `${var}`-Check oben
**nicht** abdeckt: einzelne `{name}` im JS-Code/-Kommentar/-Destructuring,
die Python als Variable-Lookup interpretiert. Beispiele aus der Praxis:

- PR #135 zweite Welle: `// ticker → {intervalId, scope, indicator}` im
  JS-Kommentar → `NameError: 'intervalId' is not defined` (Fix: PR #138).
- Generisch: `const x = {key: value}` oder `function({a, b}) {...}` —
  alles Python-Format-Trigger ohne Escape.

**Funktionsweise (AST-basiert):**

1. Top-Level-Namen aus `generate_report.py` + `config.py` sammeln
   (Imports, Konstanten, Funktionen, Klassen).
2. Lokale Namen aus dem Funktions-Body (Assigns, For-Targets,
   Comprehension-Bindings, Argumente).
3. f-String-Bereich (`return f"""` bis `</html>"""`) scannen: für jedes
   nicht-mit `{{` escapeden `{name}` prüfen, ob `name` im Scope ist.
4. Wenn nicht: Bug — Var-Name, Pattern und Code-Kontext werden geloggt.

**Welche Funktionen werden geprüft?** Aktuell nur `generate_html_v1`
(das ist der einzige große f-String mit JS-Block). Weitere Targets in
`_F_STRING_TARGETS` ergänzen (Tuple `(func_name, start_pat, end_pat)`).

**Bug-Verweis:** `0b0a229` Daily-Run-Crash am 13.05.2026 Abend (PR #135
introducierte das Pattern, PR #137 hat nur die legitime Variable
gefixt, PR #138 fängt die JS-Kommentar-Klasse).

**Workflow-Integration:** Step `Lint JS-format escape` in
`.github/workflows/daily-squeeze-report.yml` läuft direkt nach
`Lint chat template`. Ein-Befehl-Aufruf:

```bash
python scripts/lint_jsformat_escape.py
```

Exit-Code 0 = OK, 1 = Fail. Bei Fail werden Funktion, Zeilennummer,
Variable und Pattern geloggt.

**Verhältnis zum `${var}`-Check oben:**

| Pattern | Beispiel | Linter |
|---|---|---|
| `${var}` in JS-Template-Literal | `` `Hi ${{name}}` `` | bestehende grep-Pflichtprüfung |
| `{var}` in JS-Code/-Kommentar | `// → {intervalId, scope}` | `lint_jsformat_escape.py` (neu) |

Beide Linter sind komplementär — das grep-Pattern fängt Dollar-Pattern,
der AST-Linter fängt blanke Klammern.

### `scripts/lint_score_confidence_isolation.py` — Konfidenz darf nicht in Score-Berechnung

Stellt sicher, dass die rein anzeigenden Score-Konfidenz-Stufen
(`_SCORE_CONFIDENCE` / `score_confidence` / `compute_score_confidence`)
**niemals** in Score- oder Conviction-Berechnungs-Funktionen gelesen
werden. Würde das passieren, würde sich das Tool selbst belohnen
(„hohe Konfidenz → höhere Conviction → höhere Konfidenz") und die
externe Methodik-Bewertung wäre wertlos.

**Allow-Liste** kritischer Berechnungs-Funktionen in
`_FORBIDDEN_FUNCS` (Stand: 15 Funktionen — `compute_conviction_score`,
`apply_conviction_scores`, `compute_earliness_pts`,
`_earliness_pts_v1/v2`, `score`, `score_bonus`, `apply_monster_score`,
`apply_agent_boost`, `apply_late_runner_penalty`,
`apply_score_smoothing`, `_compute_sub_scores`, `_drivers_breakdown`,
`compute_exit_score`, `process_exit_signals`).

**Workflow-Integration:** Step `Lint score-confidence isolation` in
`.github/workflows/daily-squeeze-report.yml`, direkt nach
`Lint JS-format escape`. Exit-Code 0 = OK, 1 = Fail. Bei Fail wird
Funktion + Zeile + Code-Match geloggt.

Bei neuen Score-Berechnungs-Pfaden die Allow-Liste in
`_FORBIDDEN_FUNCS` ergänzen.

### `scripts/lint_open_items_consistency.py` — Open-Items dürfen nicht ersatzlos verschwinden

Behebt die diagnostizierte Handover-Lücke: die „Gute Nacht"-Regel
(siehe Session-Handover-Regel unten) **ersetzt** `SESSION_HANDOVER.md`
komplett statt zu ergänzen — offene Diagnose-/Beobachtungspunkte, die
nur in der Prosa standen, konnten dabei spurlos verloren gehen, wenn
sie beim Neuschreiben nicht bewusst mit übertragen wurden (bestätigtes
Beispiel: NYSE-Referer-Probe-Status, S8-Digest-Timing-Beobachtung —
beide in `SESSION_HANDOVER.md` nicht mehr auffindbar).

**`open_items.json`** (Repo-Root) hält diese Punkte strukturiert —
getrennt von der Prosa-Übergabe, aber von `SESSION_HANDOVER.md`
referenziert (siehe dortiger Verweis im Kopf-Absatz). Schema:

```json
{
  "schema_v": 1,
  "note": "...",
  "items": [
    {
      "id": "nyse-referer-probe",
      "title": "NYSE-Referer-Probe-Status",
      "opened": "2026-09-01",
      "description": "Kurzbeschreibung des offenen Diagnose-Punkts.",
      "status": "offen",
      "status_date": "2026-09-01"
    }
  ]
}
```

`status` ist eine von drei Stufen: `offen` / `beobachtet` / `erledigt`.
Ein Item darf beliebig zwischen den Stufen wechseln; erst `erledigt`
erlaubt das spätere Entfernen aus der Liste (Aufräumen), siehe Check
unten.

**Das Dateiformat allein löst das Problem nicht** — der Mehrwert ist
der **mechanische Konsistenz-Check**: vergleicht die Item-Liste
zwischen dem PR-Basis-Commit und dem aktuellen Arbeitsbaum
(`check_consistency(old_items, new_items)`, pure Funktion) und schlägt
fehl, wenn ein Item ersatzlos verschwindet, **ohne** vorher explizit
auf `"erledigt"` gesetzt worden zu sein. Zusätzlich validiert
`validate_item_structure()` jedes Item strukturell (Pflichtfelder,
gültiger Status).

**Git-Architektur:** nur zwei Snapshots nötig (Vergleichsbasis vs.
Arbeitsbaum) — **keine** tiefere Git-Historien-Traversierung. Alte
Version via `git show <ref>:open_items.json`. Fail-soft, wenn die
Basis-Ref die Datei noch nicht hat (z. B. der einführende PR selbst)
oder nicht auflösbar ist.

**Wartung — WER pflegt die Datei:** `open_items.json` wird von Claude
im selben Fluss gepflegt wie `SESSION_HANDOVER.md` — entweder
ad-hoc per PR (wenn während einer Session ein neuer Diagnose-Punkt
entsteht) oder im Rahmen des „Gute Nacht"-Direct-main-Commits (die
EINE dokumentierte Ausnahme vom PR-only-Workflow). Es gibt **keinen**
Cron/Code-Trigger — die Pflege ist Chat-/Session-getrieben, exakt wie
`SESSION_HANDOVER.md` selbst.

**Workflow-Integration — ZWEI Trigger, weil es ZWEI Pflegepfade gibt
(Guardian-Finding 22.09.2026):**

| Pflegepfad | Trigger | Workflow | Vergleichsbasis | Charakter |
|---|---|---|---|---|
| Ad-hoc per PR | `pull_request` | `.github/workflows/pr-checks.yml` (Steps `Fetch PR base…` + `Lint open-items consistency`) | `github.event.pull_request.base.sha` | präventiv-sichtbar VOR dem Merge (advisory, wie die anderen 5 Lints) |
| „Gute Nacht"-Direct-main-Commit | `push` auf `main`, nur bei Änderung an `open_items.json` | `.github/workflows/open_items_main_push_check.yml` | `github.event.before` | **rein detektiv** — der Commit liegt beim Feuern bereits auf `main`, der Check kann nichts verhindern, nur einen roten Check-Run auf dem Commit sichtbar machen |

**Warum beide nötig sind:** `pr-checks.yml` triggert **ausschließlich**
auf `pull_request` — ein Direct-Push auf `main` (der „Gute Nacht"-Pfad)
feuert dieses Event nicht. Ohne den zweiten, push-getriggerten Workflow
wäre der Konsistenz-Check genau in dem Moment blind, der den
ursprünglichen Datenverlust (NYSE-Referer-Probe, S8-Digest-Timing)
verursacht hat. Der zweite Workflow schließt diese Lücke — bewusst
**nur detektiv**, da ein `push`-Event technisch erst nach dem Push
feuert und den Commit nicht mehr verhindern kann. Bei Fund: Follow-up-
Commit nötig (Status explizit auf `erledigt` setzen oder das Item
wiederherstellen).

Beide bewusst NICHT in `daily-squeeze-report.yml` — reine Prozess-/
Doku-Infrastruktur ohne Bezug zum produktiven Report-Lauf.

Score-Methodik-Sync ist **nicht betroffen** — reines Prozess-/
Doku-Infrastruktur-Feature, keine Score-/Filter-/Alert-/Exit-Logik
berührt.

---

## Allgemeine Architektur

- `generate_report.py` erzeugt `index.html` — **niemals `index.html` direkt bearbeiten**
- `ki_agent.py` schreibt `agent_signals.json` + `agent_state.json`
- Alle Schwellen und Konstanten stehen im Konstantenblock ganz oben der jeweiligen Datei
- Workflow-Dateien: `.github/workflows/daily-squeeze-report.yml` und `ki_agent.yml`

---

## Karten-Cockpit-Redesign (3-Stage-Plan, ab 18.05.2026)

Bloomberg-Stil-Cockpit-Layout für Top-10-Karten + Watchlist-Drawer.
Header zweispaltig (rank/ticker links · price/change rechts mit
farbigem ▲/▼-Pfeil), darunter Cockpit-Body mit Sub-Score-Säulen
(Setup → KI, jeweils 100 px breit, Label + /100 + 26 px
Score-Wert + 3 px Progress-Bar) und großem Conviction-Donut rechts
(SVG 185×185 mit `width`/`height` als HTML-Attribute, stroke-width 7,
rotate(-90deg) für 12-Uhr-Start, 50 px Zahl in Donut-Mitte, „/ 100"
darunter, zweizeilige Erklärungs-Caption).

**Monster-Säule entfernt (Easy-Entscheid 24.10.2026):** ursprünglich drei
Säulen (Setup → Monster → KI) — die Monster-Säule ist aus Cockpit UND
Watchlist-Drawer entfernt (OoS falsifiziert, 30.06. AUC 0.76→0.51
kollabiert; redundant, da Setup × KI-Faktor beide einzeln sichtbar sind;
visuell irreführend). `pillar_specs` in `_card_cockpit_html` enthält nur
noch `("Setup", …)` + `("KI", …)`. **Berechnung/Persistenz bleiben
unberührt** (`apply_monster_score`, `app_data.monster_scores`,
`backtest_history.monster_score`, Health-Check S6) — nur die Anzeige
fällt weg. Die Monster-Zeile im `CARD_COCKPIT_ENABLED=False`-Fallback
(`_score_block_inner_html`) ist bewusst unberührt geblieben (dieser Pfad
ist der dokumentierte Rollback-Mechanismus für das Cockpit-Redesign
selbst, kein eigenständiger Monster-Anzeige-Pfad — Live-Flag ist `True`,
der Fallback ist inaktiv). Die zugehörige Sortier-Option „Monster" ist
ebenfalls entfernt, siehe Abschnitt „Navigation" unten.

### Stage-Plan

| Stage | Status | Scope |
|---|---|---|
| 1 | ✅ erledigt PR #198 | Helper `_card_cockpit_html` + CSS-Klassen `.cockpit-*` in `head.jinja` + Tests. Flag `CARD_COCKPIT_ENABLED=False` → User sieht nichts. |
| **2** | **PR `feat/card-cockpit-stage2-activation`** | Flag auf `True`. `_card` (v1) + `_build_card_ctx` (v2) + `card.jinja` schalten auf Cockpit-Output um via `card_header_html`-Context-Variable (v1==v2 byte-identisch durch shared Helper). Watchlist-Drawer bekommt Cockpit automatisch via `_wl_full_card_html`-Regex-Strip (+ neuer `cockpit_id`-Pattern für ID-Strip). Live-Polling-Selector um `.cockpit-header-right` / `.card-cockpit` erweitert. **iPhone-Live-Verify Pflicht.** Fallback-Branches für `Flag=False` bleiben in beiden Pfaden — Rollback ohne Code-Touch möglich. |
| 3 | offen | Cleanup: obsolete `.sb-row` / `.sb-num`-Reste aus Karten-Bereich entfernen. Methodik-Panel-Verwendung (`.score-block-list .sb-lbl` etc.) bleibt — eigene Konsumenten-Klasse, eigenes CSS-Scope. |

### Helper-Vertrag (`_card_cockpit_html`)

```python
def _card_cockpit_html(
    i: int, s: dict, *,
    rank_html: str = "",
    market_tag_html: str = "",
    chart_badge_html: str = "",
    sector_tag_html: str = "",
) -> str:
```

Stocks-Felder-Lesepfad: `ticker`, `price`, `change`, `company_name`,
`score`, `monster_score`, `ki_signal_score`, `conviction.{score, level,
action_text}`. Caller (Stage 2) baut `rank_html` / `market_tag_html` /
`chart_badge_html` (= `sa_badge`) / `sector_tag_html` weiter selbst und
reicht sie als Strings durch — analog zur heutigen `_card`-Render-Struktur.

### Konfidenz-Wasserzeichen

Die `.sb-conf-robust` / `-mittel` / `-prov` / `-heur`-Klassen aus PR #171
sind **wiederverwendbar** auf `.cockpit-pillar-value` und
`.cockpit-donut-number` — selbe CSS-Wirkung (Dimming + gepunktete
Unterstreichung). `_conf_class("setup" | "monster" | "ki" | "conviction")`
ist Single-Source-of-Truth für Tier-Bestimmung.

### Karten-Zeile „Momentum 5T“ (Paper C, seit 07.11.2026; blau seit 12.11.2026)

Detail-Zeile im Momentum-Block jeder Top-10- und Watchlist-Drawer-Karte
(`_momentum_5t_row_html`, in v1 `_card` und v2 `_build_card_ctx` an
`momentum_rows` angehängt → v1 == v2). **Rein Anzeige** — kein Score-,
Filter-, Push- oder Exit-Effekt, keine Schwelle, keine Färbung des Werts,
kein Sortieren.

- **Wert:** `_momentum_5t_live(s)` = `price / close_5td_before_entry − 1`
  in Prozent, **live aus dem Enrichment** (`_hist_stats`). **Nie**
  `entry_past_return_5d` aus `backtest_history.json`/Export lesen
  (Look-Ahead-Konvention, Test E in `mock_test_entry_past_return_5d.py`
  + `mock_test_paper_c_marker.py`). Fehlt ein Feld → „—“, nie 0.
- **Text** aus `config.PAPER_C_BADGE["text"]`, Farbe über
  `_status_kind_of(PAPER_C_BADGE["status_key"])` = `SCORE_STATUS_LABELS
  ["paper_c"]` (eine Quelle für Karte, Panel, Badges). Nach der Replikation
  **nur** diese zwei config-Stellen ändern. Rückweg: `PAPER_C_BADGE = {}` →
  Zeile verschwindet. Text kurz halten: 2 Zeilen auf dem iPhone bei
  Standardschrift (15 px, 375–390 px Breite).
- **Grün → blau (Easy-Entscheid 11.11., umgesetzt 12.11.2026):** der formale
  Beleg (eval_results `paper_c_gipfel`, Verdikt unverändert) misst
  `max_gain_pct` = Spanne laufendes Tief → Hoch **inkl. Einstiegstag**, nicht
  den Gewinn ab Einstiegskurs. `paper_c` ist `pending` (blau); die handelbare
  Variante (Freeze „Paper C handelbar“, `outcome_path.jsonl`) wird nach der
  Replikation ausgewertet (Auslöser n ≥ 500). **Replikation der Spanne am
  25.12.2026: „Unklar“** (AUC 0,49, n = 310) — Karte und Panel nennen das seit
  27.12.2026, der Punkt bleibt blau. Kein Text darf „Gipfel nach Einstieg“ / „belegt“
  für Paper C behaupten.
- **GRÜN-Regel:** `status_kind = "validated"` (grün) ist **nur** erlaubt mit
  ausdrücklichem Status UND `eval_ref.test_id` auf eine Zeile in
  `eval_results.jsonl` mit verdict „Beleg“ (Wächter `test_15` in
  `mock_test_score_status_badges.py`, mit Gegenproben). **Heute ist Grün
  unvergeben** (`test_15`, `test_18` prüft das erzeugte HTML Postclose +
  Intraday).
- **Phasen-Gate (Easy-Entscheid 09.11.2026):** Phase = ``_REPORT_RUN_PHASE``
  (in ``main()`` aus ``_resolve_run_phase()`` — dieselbe Quelle wie die
  Kopfzeilen-Kennung via ``app_data["run_phase"]``). Außerhalb ``"postclose"``
  ist der **Wert** grau (Tooltip „unfertiger Tag — gezählt wird der
  Schlusskurs-Wert“); Text und blauer Punkt stehen in jeder Phase. Ein
  künftiger **grüner** Punkt erscheint nur im Postclose (Wächter ``test_17``).
  Format „+10,8 %“ (Komma, geschütztes Leerzeichen).
- **Position-Status** zeigt dazu „Hoch seit Einstieg · aktuell · Handelstag
  N“ (`_psPeakLine`, JS, Handelstage über den Feiertagsspiegel
  `_isNonTradingDay`), Tooltip: bester gemessener Stand ab Einstiegskurs,
  kein belegter Vorteil, Ausstiegsregel unbelegt.

### Karten-Säule „Treffer-Score“ (SUW-Schatten-Wert, seit 15.11.2026; Säule seit 23.11.2026)

Dritte Cockpit-Säule unter KI (`_treffer_pillar_html`, im Cockpit-Helper → v1 == v2),
auf Top-10-Karten UND Watchlist-Karten außerhalb der Top-10 (Feld `s["treffer_score"]`).
Wert groß mit Vorzeichen und einer Nachkommastelle („+12,4 %“), darunter „Rang x von N“
(nur unter den Top-10 desselben Laufs) bzw. „Watchlist“, Schild „UNVALIDIERT · TEST LÄUFT“,
Stand „vorläufig HH:MM Uhr“ (Berlin, wie die Kopfzeile) oder „Stand TT.MM.“. **Farbe:** eine
neutrale Akzentfarbe (Violett, `--treffer-col`), unabhängig vom Wert — keine Ampel, kein
Balken (Richtung offen bis zum Test; Hinweistext zur Gegenprobe im Tooltip/Detail).
Wert = SUW aus `treffer_score.py` (Rechenkern `scripts/suw_eval.py`, keine zweite Formel):
**Postclose** mit Tagesschluss, nur die Top-10 → `suw_daily.jsonl` (unverändert);
Watchlist im getrennten Abruf (ohne Rang, nicht in die Datei); **Vorschau-Lauf** ab 09:30 ET an
einem Handelstag mit dem aktuellen Kurs des Laufs als c_D (`intraday=True`), schreibt
`suw_daily.jsonl` **nie**; vor 09:30 ET oder an Nicht-Handelstagen keine Berechnung (der Kurs wäre
der Vortagsschluss). Kein Tageswert → Rückfall auf den letzten Postclose-Wert desselben
Tickers mit „Stand TT.MM.“, nur wenn höchstens 3 Handelstage alt (`RUECKFALL_MAX_HANDELSTAGE`),
ohne Rang und ohne `data-treffer`; sonst „—“ mit Grund, nie 0.
**Treffer-Kachel (seit 04.12.2026, Easy-Entscheid 01.12.):** der Abendwert (Postclose) zeigt
„Stand TT.MM.“ (fehlte, Befund 24.11.); Vorschau bleibt „vorläufig HH:MM Uhr“. Lehnt der Vintage-Guard den Postclose-Lauf ab (dieselbe Funktion und Lauf-Uhrzeit wie beim `suw_daily`-Schreiben, #773) oder ist er nicht ermittelbar, zeigt die Kachel „vorläufig HH:MM Uhr“ (Berlin) statt „Stand“ — nur das Etikett (Easy-Entscheid 05.12.2026, Guardian #779 Fund 3). Der eigene Abruf
`treffer_score._fetch_closes_yf` holt mit `actions=True` die Split-Spalte (Schlusskurse unverändert):
Split an einem Fenstertag D−20…D−1 → Kachel „Split im Fenster“ (Tooltip mit Datum), Felder
`split_im_fenster` (True/False/None = unbekannt) + `split_tage` im Feld und in `suw_daily.jsonl`
(nur angehängte Schlüssel, `schema_v` unverändert). Der Wert wird NICHT umgerechnet. Ein Split AM
Tag D ist nicht sichtbar (Abruf endet vor D). `scripts/suw_eval.py` und der SUW-Block bleiben
byte-gleich (der Freeze-Test holt seine Kurse selbst).
**Schatten-Wert:** nie in Score/Conviction/Filter/Auswahl/Reihenfolge/Backtest/
Export lesen (Wächter `scripts/mock_test_treffer_score.py`); der SUW-Freeze-Test
liest Feld und Datei nie. Sortier-Menü: vierter Eintrag `treffer`, nur Ansicht,
**nie in localStorage gespeichert** (`_SORT_VIEW_ONLY`), sortiert nur Werte mit Rang.
Anzeige-Stufen-Regel: SESSION_HANDOVER §7·0.

### Pflege

- Bei Schema-Erweiterung an Sub-Scores (z. B. neuer Entry-Score ab
  Wiedervorlage 10.06.): Helper-Säulen-Liste erweitern, CSS-Klasse
  `.cockpit-pillar` ist generisch und braucht keinen neuen Selektor.
- Wenn `CARD_COCKPIT_ENABLED` jemals `True` ist UND `_card` / Jinja-
  Template noch das alte `.score-block` rendern: visueller Konflikt
  möglich. Stage 2 muss beide Pfade gleichzeitig umstellen.
- v1-/v2-Byte-Identität wird in Stage 2 dadurch garantiert, dass der
  Helper-Output als pre-computed Context-String (analog
  `score_block_html` heute) in beide Render-Pfade eingebettet wird.

---

## Cache-Strategie (kein Service-Worker, ab 17.05.2026)

Service-Worker wurde am 17.05.2026 **komplett entfernt**. Frontend
lebt jetzt als gewöhnliche statische Seite ohne Offline-Cache-Layer.

### Begründung

Frühere SW-Strategie war Network-First mit Cache-Fallback. Der innere
`fetch(req)`-Call respektierte aber den WebKit-HTTP-Cache (Cache-Modus
`'default'`), und GitHub-Pages liefert HTML mit `Cache-Control:
max-age=600`. Folge auf iOS-Safari: PR #185 + #186 waren stundenlang
unsichtbar trotz erfolgreichem Merge + Daily-Run-Deploy. Easy musste
mit `?bust=N` + Tab-Close + Safari-App-Beenden manuell entkernen.

Easy ist iPhone-Trader, dauerhaft online — Offline-Wert der SW war
**null**. Engineering-Theater raus.

### Deinstallations-Mechanik

Inline-JS am Ende von `index.html` deregistriert beim nächsten Page-
Load **aktiv** alle früheren SW-Instanzen und löscht deren Caches:

```js
if ('serviceWorker' in navigator) {
  navigator.serviceWorker.getRegistrations().then(regs => {
    regs.forEach(reg => reg.unregister().catch(() => null));
  }).catch(() => null);
  if (window.caches && caches.keys) {
    caches.keys().then(keys => {
      keys.forEach(k => caches.delete(k).catch(() => null));
    }).catch(() => null);
  }
}
```

Easy muss **einmalig** nach Deploy dieses PR Cache-Bust durchführen
(`?bust=999` + Tab schließen + Safari-App komplett beenden) — dann ist
die alte SW endgültig weg. Ab dann holt jeder Refresh frische Bytes
direkt vom CDN.

### Konsequenzen für künftige Merges

- **CSS-/Doku-/Frontend-Änderungen**: nach Daily-Run-Deploy sofort
  sichtbar bei nächstem Browser-Reload (modulo GitHub-Pages-CDN-TTL
  10 min — meist deutlich schneller).
- **Offline-Modus**: nicht mehr verfügbar. Bei Netzwerk-Ausfall zeigt
  Safari die Standard-Fehlerseite statt zwischengespeicherter Daten.
- **PWA-Verhalten**: „Zum Home-Bildschirm hinzufügen" funktioniert
  weiterhin (Apple-Meta-Tags bleiben deklarativ), aber als reine Web-
  App-Shortcut, nicht als offline-fähige PWA.

### Wenn künftig Offline-Wunsch

Bewusste Entscheidung mit anderer Strategie. Optionen:
- Network-First mit `fetch(req, { cache: 'reload' })` (umgeht HTTP-
  Cache-Bug, behält Offline-Toleranz)
- Stale-While-Revalidate für JSON-Daten, Network-Only für HTML
- Vollständiges PWA mit `manifest.json` und expliziter Update-Lifecycle-
  UI-Anzeige

In jedem Fall: Lesson 17.05.2026 — der innere `fetch(req)` im SW MUSS
explizit `cache: 'reload'` setzen, sonst zieht er aus dem HTTP-Cache.

---

## Staleness-Banner (Daily-Run-Frische, seit 22.06.2026)

Dezenter Header-Hinweis (`#hdr-staleness`-Span neben der run_phase-Pill),
der zeigt, **wie alt die angezeigten Daily-Run-Daten (Top-10) sind**.
Motivation (Diagnose 22.06.2026): Scheduled-Runs sind systematisch verspätet
(Premarket-Cron 06:17 UTC landet faktisch ~10:40–12:43 UTC, Ø ~5 h; Postclose
~1h40m) — GitHub-Plattform, nicht fixbar. Easy sah morgens Vortagsdaten ohne
zu wissen, ob das frisch oder stale ist. Der Banner macht das Alter explizit.

### Daten-Source-Anker (KRITISCH)

Der Banner liest **`_DAILY_RUN_TS`** — einen server-eingebrannten Render-
Timestamp (UTC-ISO), gesetzt in `_build_context` (`daily_run_ts_js =
datetime.now(UTC)`) und als JS-Const in die `index.html` injiziert (analog
`GIST_ID`). **NUR der Daily-Run baut die HTML neu** → der Wert misst exakt
Top-10-Frische.

**NICHT `app_data.generated_at` verwenden** — das überschreibt `ki_agent`
bei **jedem stündlichen Tick** (`ki_agent.py:344`), würde also Frische
vortäuschen, obwohl die Top-10 von gestern ist. Der CI-Test
`mock_test_staleness_banner.py` verriegelt diese Quelle (Guard gegen
`_renderStaleness(appData.generated_at)`).

### Drei Zustände (Schwellen in `config.py`)

| Zustand | Alter | Anzeige |
|---|---|---|
| **FRISCH** | < `STALENESS_FRESH_MAX_HOURS` (15 h) | versteckt (kein Clutter) |
| **VERSPÄTET** | 15–24 h | gelb · „Daten von HH:MM — neuer Run ausstehend" |
| **STALE** | > `STALENESS_STALE_MIN_HOURS` (24 h) | rot · „Daten vom DD.MM HH:MM (N Tage alt)" |

**Kalibrierung:** FRISCH<15h liegt bewusst **über** dem normalen Werktags-
Deploy-Abstand (~13,5 h zwischen Postclose und verspätetem nächsten
Premarket) — sonst feuerte der Banner jeden Morgen (Alarm-Müdigkeit). 24 h =
ein voller Handelstag-Zyklus → Mo-Morgen-nach-Wochenende (Fr-Daten ~56 h)
fällt sauber in STALE. Display-Zeit lokal (Berlin) via `toLocaleString('de-DE')`.

### Render-Pfad

`_renderStaleness(anchorIso)` (rein anzeigend, fail-soft) wird über einen
**fetch-unabhängigen** `DOMContentLoaded`-Listener mit `_DAILY_RUN_TS`
aufgerufen — zeigt das Alter also auch bei fehlgeschlagenem `app_data.json`-
Fetch (offline / stale Snapshot). Header lebt nur in `generate_html_v1`
(v2 delegiert) → ein Render-Punkt, kein v1/v2-Bypass.

### Verhältnis zum PWA-Cache-Bug

Der Banner ist Teil der `index.html`. Bei stale PWA-Snapshot trägt die alte
HTML einen alten `_DAILY_RUN_TS` → der Banner zeigt das **korrekt** als STALE
(flaggt den veralteten Snapshot), kann ihn aber nicht selbst auffrischen — das
bleibt der separate Cache-Bust-Folge-PR (SESSION_HANDOVER §6 (a)).

### KI-Agent-Stand-Alter im Kopf (seit 02.11.2026)

Die Anzeige „· KI HH:MM“ (`#hdr-kitime`) zeigt das Alter des KI-Agent-Stands
— im Browser berechnet (`_kiAgeInfo` / `_renderKiAge`), also auch bei einem
GitHub-Zeitplan-Stillstand ehrlich. Anker **`agent_signals.updated`** (setzt
nur `ki_agent.main()` am Tick-Ende), NICHT `app_data.generated_at`. < 12 h
normal, ab `KI_AGENT_AGE_WARN_HOURS` (12) gelb „(N h alt)“, ab
`KI_AGENT_AGE_STALE_HOURS` (24) rot „(N Tag(e) alt)“, Datum wenn nicht heute
(Berlin). Kalibrierung: der stündliche KI-Cron startet faktisch nur 3–7×/Tag,
normale Lücken bis 10,6 h (Messung 16.09.–02.11.2026). Fehlender Zeitstempel
oder `app_data.json` nicht ladbar → „· KI-Stand unbekannt“. Wiederverwendet die
Farbklassen `hdr-staleness-delayed/-stale`. Test `mock_test_ki_age_header.py`.

### Pflege

Schwellen-Anpassung nur in `config.py` (`STALENESS_*`). Score-Methodik-Sync
**nicht betroffen** — reines Anzeige-Feature, kein Score-/Conviction-/
Backtest-Effekt (`mock_test_staleness_banner.py` Test #24 verriegelt das).

---

## Zwei-Run-Architektur (seit 12.05.2026)

Der Daily-Run läuft **zweimal pro Werktag** mit unterschiedlicher
Datenqualität:

| Cron | Phase | Daten | Push-Pipeline | Backtest-History |
|---|---|---|---|---|
| `17 6 * * 1-5` (06:17 UTC) | `premarket` | Vorschau, RVOL strukturell unter-skaliert (vor US-Open 09:30 ET = 13:30 UTC Sommer / 14:30 UTC Winter; real ~12 UTC nach Actions-Drift) | Anomaly-Pushes **aktiv** (Aktions-Fenster für die KI-Agent-Ticks) | **kein** Backtest-Eintrag |
| `37 21 * * 1-5` (21:37 UTC = 16:37 ET Winter / 17:37 ET Sommer; bis 04.11.2026 `17 21`) | `postclose` | EOD-konsolidiert = „Wahrheit" (immer nach 16:20 ET, finaler Schluss) | Anomaly-Pushes **aus** (kein abendliches Rauschen) | Backtest-Eintrag wird angelegt (nur ab 16:20 ET, Vintage-Guard) |
| `workflow_dispatch` (manuell) | per User-Input, **required, kein Default** — Plausibilitäts-Override aktiv (siehe unten) | wie oben | wie oben | wie oben |

### Plausibilitäts-Override für workflow_dispatch (seit 13.05.2026)

**Motivation:** Am 13.05.2026 wurden drei manuelle Daily-Run-Trigger
während laufender US-Session abgesetzt — der damalige Default-Wert
`postclose` (im YAML) sorgte für **22 Intraday-Mid-Day-Backtest-Einträge**
(RVOL teils < 0.2, zwei VIX-Snapshots im selben Run). Cleanup via
PR #131. Der Fix unten verhindert die Wiederholung.

Die RUN_PHASE-Resolution lebt jetzt in
`scripts/resolve_run_phase.py` und wird vom Workflow-Step
`Resolve run phase` aufgerufen (schreibt `RUN_PHASE` nach
`$GITHUB_ENV`). Logik:

| Trigger | Input | Aktuelle Zeit (US-Ostküste, ET) | Resultat | Override-Reason |
|---|---|---|---|---|
| `schedule` `17 6 * * 1-5` | — | — | `premarket` | — (fester Cron-Mapping) |
| `schedule` `37 21 * * 1-5` (Übergang: auch `17 21`) | — | — | `postclose` | — (fester Cron-Mapping, `POSTCLOSE_CRONS`) |
| `workflow_dispatch` | `postclose` | 09:30 ≤ ET < 16:00 (US-Session) | **`premarket`** | `us_session_override` |
| `workflow_dispatch` | `postclose` | 16:00 ≤ ET < 16:20 (Schluss nicht final) | **`premarket`** | `close_not_final_override` |
| `workflow_dispatch` | `premarket` | ET ≥ 16:20 (Post-Close) | **`postclose`** | `post_close_override` |
| `workflow_dispatch` | `premarket` | 09:30 ≤ ET < 16:20 | `premarket` | — (plausibel) |
| `workflow_dispatch` | `postclose` | ET ≥ 16:20 | `postclose` | — (plausibel) |
| `workflow_dispatch` | `postclose` / `premarket` | ET < 09:30 (pre-Open) | unverändert | — (User-Wahl gilt) |
| `workflow_dispatch` | empty / garbage | — | `premarket` | `no_input_fallback` |

US-Session-Grenzen (**seit 02.11.2026 in US-Ostküstenzeit**, EINE Quelle:
`trading_date.US_SESSION_OPEN_ET = 09:30` (inkl.) / `US_SESSION_CLOSE_ET =
16:00` (exkl.), Helper `trading_date.us_session_state(now_utc)`, DST-korrekt
über `zoneinfo`). In UTC heißt das: **Sommerzeit (EDT) 13:30–20:00 UTC,
Winterzeit (EST) 14:30–21:00 UTC.** Vorher standen die Grenzen fest auf
13:30/20:00 UTC — nach der Umstellung am 01.11.2026 wäre ein Hand-Start
`postclose` zwischen 20:00 und 21:00 UTC (= 15:00–16:00 ET, Börse offen)
NICHT auf premarket korrigiert worden (Wiederholungsgefahr des 13.05.-
Fehlers). Dieselbe Quelle nutzen das Frontend (`_usSessionStateET` →
`_computeClientRunPhase`, `_renderRunPhasePill`; Grenzen aus Python
eingebrannt) und der Redeploy-Workflow (`TZ=America/New_York date +%H%M`,
930/1620).

**Postclose-Grenze 16:20 ET (seit 04.11.2026, Easy-Entscheid):** „postclose
zulässig“ beginnt erst bei `trading_date.US_CLOSE_FINAL_ET` (16:20 ET, finaler
Schlusskurs), nicht bei 16:00. `us_session_state` liefert dafür einen vierten
Zustand `"closing"` (16:00 ≤ ET < 16:20). Dieselbe Konstante nutzen
`resolve_run_phase`, der Vintage-Guard im Backtest-Append
(`backtest_history._VINTAGE_MKT_CLOSE`), das Zeit-Gate von Health-Check S4
(`health_check._S4_MKT_CLOSE`), das Exit-Shadow-Log
(`exit_shadow._MKT_CLOSE`), das Frontend (`_US_CLOSE_FINAL_ET_MIN`) und der
Redeploy-Workflow (1620, Gleichheit per Test). Der Postclose-Cron liegt
deshalb auf `37 21 * * 1-5` (21:17 UTC wäre im Winter 16:17 ET). Bewusst
**nicht** umgestellt (andere Bedeutung): `score_inflation_log.
_session_phase` (Log-Zeitslot, `trading_session_phase`), `ki_agent.
get_market_phase` (Marktphasen-Anzeige/Alert-Schwelle) und die eingefrorene
§4-Sensitivitätsregel (`s4_sensitivity_eval`). Test:
`scripts/mock_test_postclose_final_boundary.py`. Ausnahme: `_normalize_rvol` (`_US_OPEN_MIN_UTC/_US_CLOSE_MIN_UTC`,
nur Sommerzeit) — geschützte Funktion, Flag aus, Umstellung offen
(`open_items` `us-boersenzeiten-fest-utc`). Die 30-Minuten-Schonfrist vor
Open ist intentional kein Override-Pfad — wer kurz vor Open manuell
triggert, will typischerweise einen Pre-Open-Snapshot (= premarket) und
kann das frei wählen.

**Cron-Trigger sind vom Override ausgenommen** — der Schedule-Wert
ist YAML-festgelegt und konsistent zur jeweiligen Cron-Zeit, kein
Korrektur-Bedarf.

**Override-Warnungen** landen mit Präfix `⚠ Override:` im
`Resolve run phase`-Step-Log und sind im GitHub-Actions-UI direkt
sichtbar. Der nachfolgende `Generate squeeze report`-Step liest
`${{ env.RUN_PHASE }}` (= aufgelöster Wert), nicht mehr den rohen
User-Input.

**workflow_dispatch-Input ist seit 13.05.2026 `required: true`** und
hat keinen Default mehr — User muss bewusst wählen (zwingt zur
Entscheidung statt unbemerktem Falsch-Default).

Tests: `scripts/mock_test_run_phase_resolution.py` (18 Cases,
inkl. Edge-Boundary 13:29/13:30/20:00/20:19/20:20 UTC im Sommer,
14:29/14:30/20:59/21:00/21:19/21:20 UTC im Winter und die Umstellungstage
März/November) und `scripts/mock_test_postclose_final_boundary.py`.

### Berichts-Handelstag (Variante A, seit 14.11.2026)

Ein **Postclose**-Lauf, der vor 09:30 ET startet (GitHub-Verzug nach
Mitternacht), berichtet für den **letzten abgeschlossenen Handelstag D**
(`trading_date.report_trading_date`, über `generate_report._resolve_report_day`)
statt für den Kalender-Folgetag — vorher verwarf der Vintage-Guard den Append
(27.08., 04.11.2026). Ab 09:30 ET und in jedem Premarket-Lauf bleibt es beim
ET-Kalenderdatum (Abendläufe byte-gleich, Test + Golden). Dasselbe Datum gilt
für die Sammler des Laufs, den Health-Check-Tag (S1/S4) und die Earnings-Tage.
Guard-Fenster: 16:20 ET D bis 09:30 ET des Folgehandelstags
(`postclose_window_end`, Skip `after_window`). Einträge aus einem Nachtlauf
tragen `nacht_lauf_et` (Laufzeit ET; KI-/News-/OI-/VIX-Werte aus der Nacht vor
der Eröffnung von Tag 1). S15 meldet zeitbedingte Postclose-Verwürfe aus
`vintage_guard_log.jsonl`. Test `scripts/mock_test_berichtsdatum_variante_a.py`.

### Felder & Persistenz

- **`app_data.json["run_phase"]`** (`premarket` / `postclose`) — vom
  Daily-Run beim Schreiben gesetzt, von `ki_agent.py` beim Tick gelesen
  und via `**existing`-Spread preserviert.
- **`score_inflation_log.jsonl`** — pro Zeile zusätzlich
  `run_phase`-Feld (neben dem bestehenden `trading_session_phase`-Feld,
  das den ET-Wall-Clock-Slot abbildet). `run_phase` ist die Workflow-
  Intention, `trading_session_phase` der tatsächliche ET-Slot zur
  Run-Zeit — beide Felder messen unterschiedliche Dinge und werden
  beide persistiert.
- **`_resolve_run_phase()`** in `generate_report.py` liest `RUN_PHASE`-
  ENV (Workflow setzt das), validiert auf `premarket`/`postclose` und
  fällt bei Garbage auf `premarket` zurück (sicher: kein Backtest-
  Befüllen, kein Schaden).

### Push-Differenzierung (ki_agent.py)

```
run_phase=premarket → anomaly-pushes aktiv + exit-p2 aktiv
run_phase=postclose →                     nur exit-p2 aktiv
```

Eingehängt direkt vor dem `for anom in detect_anomalies(...)`-Loop
(`if not earnings_immediate and not vix_pause and anomaly_pushes_enabled`).
`process_exit_signals()` läuft NACH dem Loop und ist von dieser Gate
NICHT betroffen — Exit-Trigger feuern in beiden Phasen.

### Frontend (Banner)

`_renderRunPhasePill(phase)` ergänzt die Header-Timestamp-Zeile um eine
farbcodierte Pill:

- `premarket` → gelbe „· Pre-Open-Vorschau"-Pill (Hinweis: Daten noch
  nicht final)
- `premarket` + `app_data.intraday_verspaetet = true` → gelbe „· Vorschau
  (Börse offen)"-Pill (Premarket-Etikett, Easy-Entscheid 22.11.2026): der
  geplante Premarket-Lauf hat wegen des GitHub-Startverzugs erst während der
  US-Sitzung geschrieben (09:30 ET bis vor 16:20 ET, `_intraday_verspaetet`,
  gemessen beim Schreiben von app_data.json). `run_phase` bleibt `premarket`;
  Backtest, Pushes, Score und S11 unverändert — reine Anzeige. Das Flag hat
  Vorrang vor `generated_at` (das ki_agent bei jedem Tick überschreibt); fehlt
  es (alte app_data), gilt der Altpfad über `generated_at`. Ersetzt das frühere
  Label „Intraday-Snapshot". Test `scripts/mock_test_runphase_pill.py`.
- `postclose` → grüne „· Post-Close"-Pill (EOD-Wahrheit)
- fehlendes Feld (alte app_data ohne `run_phase`) → kein Pill (statt
  verwirrendem „Unbekannt"-Label)

### Backtest-Disziplin

`_append_backtest_entries()` wird in `main()` **nur** im
`postclose`-Mode aufgerufen. Bestehende premarket-Einträge in
`backtest_history.json` (vor Einführung der Zwei-Run-Architektur)
bleiben unverändert — kein retroaktiver Cleanup, keine Migration. Die
Backtest-Auswertung kann sie später per `market_regime`/`vix_level`-
Filter bereinigen.

### Failure-Modes

- 21:37-Run fällt aus → app_data behält letzten Stand (run_phase
  bleibt was sie war). Nächster 06:17-Run flippt auf premarket, App
  zeigt „Pre-Open-Vorschau"-Banner — Easy sieht sofort, dass Daten
  älter sind.
- 06:17-Run fällt aus → 21:37-Run liefert volle Wahrheit, kein
  Schaden.
- Beide Runs nutzen denselben Code-Pfad — Unterschied nur durch
  `RUN_PHASE`-ENV-Flag, kein Code-Duplikat.

---

## Conviction-Score (Schritt A — Daten, ohne UI)

Vierte Bewertungs-Achse neben Setup-Score, Monster-Score und KI-Score
(Monster-Score seit 24.10.2026 nicht mehr auf den Karten angezeigt —
Berechnung bleibt, siehe „Karten-Cockpit-Redesign" oben).
Beantwortet die Aktions-Frage („jetzt einsteigen?") via Aggregation aus
Setup-Qualität, Earliness, aktiven Anomalie-Triggern und Marktphasen-
Konformität (VIX-Regime). **Schritt A liefert nur die Daten** — Anzeige
im Frontend kommt in Schritt B nach Plausibilitäts-Verifikation.

### Komponenten-Gewichte (Summe ≤ 100)

| Komponente | Cap | Berechnung |
|---|---:|---|
| `setup`     | 33 | `setup_score / 100 × 33` (gerundet) |
| `earliness` | 28 | `earliness_pts / EARLINESS_PTS_MAX × 28` (gerundet) |
| `anomaly`   | 28 | 0 / 14 / 28 für 0 / 1 / ≥2 aktive Anomalie-Trigger |
| `regime`    | 11 | VIX < `ANOMALY_VIX_WARN_THRESHOLD` → 11 · VIX < `ANOMALY_VIX_PAUSE_THRESHOLD` → 6 · sonst (oder None) → 0 |

### Action-Text-Mapping

| Score | Level | Text |
|---:|---|---|
| ≥ 75 | high   | „Conviction hoch — Setup, Earliness und Timing konvergieren. Aggregations-Anzeige, nicht validiert." |
| 50–74 | medium | „Komponenten uneinheitlich — Setup vorhanden, Timing-/Anomalie-Signal fehlt. Aggregations-Anzeige, nicht validiert." |
| 30–49 | low    | „Setup vorhanden, andere Komponenten (Earliness/Anomalie/Regime) schwach. Aggregations-Anzeige, nicht validiert." |
| < 30 | low    | „Komponenten überwiegend schwach. Aggregations-Anzeige, nicht validiert." |

Bei fehlenden Anomalie-Daten (`anomalies_today=None`) wird der Text um
`(Anomalie-Daten nicht verfügbar)` ergänzt — kein Crash, nur Hinweis
für Diagnose.

### Pipeline-Aufruf

`apply_conviction_scores(stocks, anomalies_today, vix)` läuft in
`main()` zwischen Step 4 (HTML-Render) und Step 4b
(`_write_app_data_json`). Quellen:

- `anomalies_today` aus `_build_chat_synthesis_ctx(top10, score_history)`
  — gleiche Liste wie der Chat-Kontext, deterministisch.
- `vix` aus `_read_existing_app_data().get("vix_current")` — vom
  letzten ki_agent-Tick gesetzt; bei fehlendem Wert → regime=0.

Pure Funktion `compute_conviction_score(stock, anomalies_today, vix)`
ist Single-Source-of-Truth für die Score-Logik; `apply_*_scores`
schreibt nur ins Stock-Dict.

### Persistenz

`app_data.json["conviction_scores"]: {ticker: {score, components,
action_text, level}}` — separater Top-Level-Key analog zu
`monster_scores`/`setup_scores`. Schritt B konsumiert das im Frontend.

### Coverage-Erweiterung (Phase 1, 16.05.2026)

`apply_conviction_scores` läuft nicht mehr nur über Top-10, sondern
zusätzlich über den **Watchlist-Outsider-Pool**:

```
pool_outsiders = {c for c in enriched
                  if c.get("manual_personal") and c["ticker"] not in top10_tickers}
```

→ heutige Pool-Mitglieder: persönliche Watchlist-Tickers, die NICHT in
der heutigen Top-10 stehen (z. B. CRMD/AMC/IONQ/RR/AI bei Easy am
16.05.2026).

**Vorbedingung Earliness:** `compute_earliness_pts` muss auch über
diesen Pool laufen (sonst ist `earliness_pts=None` → Conviction-Komp.
auf 0 gedeckelt → künstlich niedrige Conviction für Watchlist).
Aufruf direkt nach dem Top-10-`compute_earliness_pts`-Block in
`main()`. Single-Source-of-Truth `_wl_outsiders_for_pool`-Variable
sammelt beide Pipelines.

**Anomalie-Komponente bleibt 0 für Watchlist-Outsider** (KI-Agent-
Anomalien existieren erst nach Phase 2, KI-Agent-Coverage-Erweiterung).
Conviction-Berechnung ist null-tolerant: `anomalies_today=None` →
`anomaly_pts=0` + Hinweis im Action-Text.

**Zweck**: Vorbereitung für **Phase 2** (KI-Agent-Coverage). Conviction-
Gating in `ki_agent.detect_anomalies` (Schwelle `ANOMALY_CONVICTION_MIN_THRESHOLD = 75`)
braucht für jeden zu pushenden Ticker einen `conviction_scores[t]`-
Eintrag. Ohne Coverage-Erweiterung würde Phase 2 ungefilterte Anomaly-
Pushes für Watchlist-Outsider produzieren (Push-Spam-Risiko).

**Persistenz**: `_conviction_scores`-Dict-Sammler in `_write_app_data_json`
iteriert über Top-10 UND Watchlist-Outsider — neue Tickers erscheinen
als zusätzliche Keys im additiven Schema.

### KI-Agent-Coverage (Phase 2, 16.05.2026)

`ki_agent.py:parse_monitored_tickers()` ersetzt den
`parse_top_tickers()`-Aufruf in `main()`. Pool:

```
monitored = parse_top_tickers()              # aus index.html
           ∪ watchlist_personal.json         # persönliche Watchlist
           ∪ positions.json.keys()           # aktive Positionen
```

Heutige Pool-Größe: 10 (Top-10) + 5 (Watchlist) + 0 neue (Positions
sind Subset Watchlist) = ~15 Tickers. Worker-Pool von `max_workers=8`
auf `max_workers=10` erhöht.

**Performance-Impact:** +15-20 s pro KI-Agent-Tick (von ~40-50 s auf
~55-70 s). Stunden-Cron-Slot xx:17 hat reichlich Puffer.

**Push-Spam-Schutz** bleibt 3-fach abgesichert:
1. **Conviction-Gating ≥ 75** (Phase 1 PR #176 hat Coverage gefüllt;
   detect_anomalies liest `app_data["conviction_scores"][ticker]`).
2. **Defensive None-Gating** (Phase 2): wenn `_conv_today is None`
   UND `ticker not in _top10_set` → suppress. Vermeidet Push-Spam
   wenn Phase-1-Coverage für einen Ticker fehlschlägt (Daten-Lücke).
   Top-10 ohne Conviction wird NICHT suppress'd — das wäre ein
   Coverage-Defekt, der vom S2-Health-Check gefangen werden sollte.
3. **6h-Cooldown + Silence-Filter + VIX-Gating** unverändert.

**EDGAR-Filings**: `fetch_edgar_filings(edgar_monitored)` läuft jetzt
auf dem erweiterten Pool — alle Watchlist-Outsider werden auf 13D/G-
Filings gematcht. Variable wurde `edgar_top10` → `edgar_monitored`
umbenannt (Naming-Klarheit, kein Verhaltens-Drift).

**agent_signals.json-Schema**: rein additiv. Watchlist-Outsider
erscheinen als zusätzliche Keys; kein Schema-Versions-Bump.

**Wiedervorlage 30.05.2026**: nach 14 Tagen Live-Daten prüfen, ob
ein zusätzlicher `WATCHLIST_OUTSIDER_CONVICTION_MIN` (z. B. 85)
nötig ist. Hypothese: Conviction-Gating ≥ 75 reicht — die meisten
Watchlist-Outsider haben Substrat unter 75, Pushes feuern nur bei
echten Bewegungen. Bei > 5 zusätzlichen Pushes/Tag im Durchschnitt
→ härtere Schwelle empirisch ableiten.

### Pflege

Bei Änderung der Komponenten-Gewichte (Cap-Werte 33/28/28/11),
Action-Text-Schwellen (75/50/30) oder Anomaly-Bucket-Werte (0/14/28):
diese Sektion + `compute_conviction_score`-Doku synchron halten. Bei
Anpassung der Schwellen-Konstanten in `config.py`
(`ANOMALY_VIX_WARN_THRESHOLD` / `ANOMALY_VIX_PAUSE_THRESHOLD`,
`EARLINESS_PTS_MAX`) wirkt das automatisch — kein zusätzlicher Sync
für die Conviction-Berechnung nötig.

---

## Float Turnover (Timing-Sub-Signal)

`Float Turnover = today_volume / float_shares` ist ein **komplementäres**
Volumen-Signal zu RVOL: misst absolute Marktdurchdringung pro Tag, nicht
relative Abweichung vom 20-Tage-Schnitt.

| Schwelle (Vol/Float) | Punkte |
|---|---:|
| ≥ `FLOAT_TURNOVER_LOW`  (0.5) | +`FLOAT_TURNOVER_PTS_LOW`  (3) |
| ≥ `FLOAT_TURNOVER_MID`  (1.0) | +`FLOAT_TURNOVER_PTS_MID`  (6) |
| ≥ `FLOAT_TURNOVER_HIGH` (2.0) | +`FLOAT_TURNOVER_PTS_HIGH` (10) |

Punkte zählen on-top zum Gesamt-Score (`score()` Fall 1 + Fall 2). Im Sub-
Score-Block ist `SUB_TIMING_MAX` von 25 auf **30** erweitert; RV+Mom-
Normierung bleibt unverändert (Faktor 25/37), Turnover wird unscaled
addiert. Bei fehlendem Float oder Volumen → 0 Punkte (graceful Fallback,
keine Exception).

Helper: `_float_turnover_pts(stock) → (ratio, pts)` ist single source of
truth — sowohl `score()` als auch `_compute_sub_scores()` und die Detail-
Zeile `_float_turnover_row_html()` lesen daraus.

---

## News-Sentiment-Decay

News-Headlines im Katalysator-Sub-Score werden nach Alter gewichtet —
frische Headlines scoren stärker als alte. Quelle ist das `ts`-Feld
(Epoch), das `_rss_news()` aus dem RSS-`pubDate` parsed.

| Tages-Alter | Gewicht (`NEWS_DECAY_WEIGHTS`) |
|---:|---:|
| 0 (heute)       | 1.0 |
| 1 (gestern)     | 0.7 |
| 2 (vorgestern)  | 0.4 |
| 3               | 0.2 |
| ≥ 4             | 0.0 (effektiv ignoriert) |

Edge-Cases:
- Fehlendes / nicht parsebares `ts` → `NEWS_DECAY_FALLBACK` (0.5).
  Lieber halbe Wirkung als gar keine — sonst würden RSS-Items ohne
  pubDate (kommt vor) den Score komplett verfehlen.
- Negative Alter (Clock-Drift, Items aus der „Zukunft") → 1.0.

Anwendung in `_compute_sub_scores()`: pro Match wird `5 × weight` zum
`news_pts` addiert (Cap 10 wie zuvor). Helper `_news_age_weight(item,
now_ts)` ist single source of truth — falls UOA/Insider später ähnliche
Decay-Logik bekommen, dort wiederverwendbar.

### News-Coverage-Pool (seit 15.05.2026)

`get_combined_news` läuft seit Diagnose 15.05.2026 nicht mehr nur über
die Top-10, sondern über:

```
news_pool = {s["ticker"] for s in top10}
         ∪ {c["ticker"] for c in enriched if c.get("manual_personal")}
```

Hintergrund: Position-Halter brauchen News-Awareness auch für Tickers,
die nicht in der heutigen Top-10 stehen. Symptom war ein leerer
„Aktuelle Meldungen"-Drawer auf der CRMD-Watchlist-Karte trotz frischer
Earnings — CRMD war an dem Tag nicht in den Top-10 und `get_combined_news`
ignorierte den Ticker.

Set-Dedup verhindert Doppel-Fetch wenn ein Ticker in beiden Listen
steckt. `max_workers=16` deckt den erweiterten Pool ab. News werden via
`_news_by_ticker`-Dict an alle Stock-Dicts in `enriched` attached —
Top-10-Dicts sind Referenz-equal zu ihren enriched-Pendants, Watchlist-
Outsider bekommen die news via `enriched → _wl_card_payload →
watchlist_cards[ticker].news`.

Laufzeit-Impact: bei 3 typischen Watchlist-Outsidern +1–2 s pro
Daily-Run (jeder Ticker macht 2 sequenzielle HTTP-Calls in einem
Worker-Thread).

---

## Gap & Hold (Timing-Sub-Signal)

Misst Eröffnungsstärke + Tagesverlauf auf EOD-Basis:

```
gap_pct        = (today_open  − yesterday_close) / yesterday_close × 100
hold_threshold = today_open + GAP_HOLD_FACTOR × (today_open − yesterday_close)
```

| Bedingung | State | Pts (`config.py`) |
|---|---|---:|
| `gap_pct < GAP_THRESHOLD_PCT` (3 %) | `no_gap` | 0 |
| close > `hold_threshold` | `strong_hold` | +`GAP_PTS_STRONG_HOLD` (5) |
| close < yesterday_close | `fail` (Bull-Trap) | `GAP_PTS_FAIL` (−3) |
| dazwischen | `weak_hold` | +`GAP_PTS_WEAK_HOLD` (2) |
| Daten fehlen (Open / prev_close / price) | `unknown` | 0 |

Helper: `_gap_hold_pts(stock) → (gap_pct, state, pts)`. Single source of
truth für Score, Sub-Score und Detail-Zeile (`_gap_hold_row_html()`).

`cur_open` und `prev_close` werden in `_hist_stats()` (Batch) und
`get_yfinance_data()` (Singleton-Fallback) extrahiert und in der
Enrichment-Phase auf das Stock-Dict gelegt.

---

## RS vs. SPY (ersetzt RS-vs-Sektor)

Squeezes sind oft idiosynkratisch — die Sektor-ETF-Korrelation ist gering;
der breite Markt-Benchmark trennt Outperformer schärfer. Ab 30.04.2026
fließt nur noch `rel_strength_20d` (= stock_perf_20d − ^GSPC_perf_20d) in
den Timing-Sub-Score.

| Wert | Punkte (linear, symmetrisch) |
|---|---:|
| `rs_pct ≥ RS_SPY_THRESHOLD_PCT` (5 %) | +`RS_SPY_PTS_MAX` (3) |
| `0..+5 %` | linear 0..+3 |
| `−5..0 %` | linear −3..0 |
| `≤ −5 %` | −3 |
| `None` | 0 |

Helper: `_rs_spy_pts(stock) → (rs_pct, pts)`. Die alten Sektor-RS-
Strukturen (`SECTOR_ETF_MAP`, `SECTOR_ETF_DEFAULT`, `SECTOR_ETFS_ALL`,
`USE_SECTOR_RS`, Felder `rel_strength_sector` / `sector_etf`, Helper
`_sector_rs_row()`, der Sektor-ETF-yf.download-Block im Daily-Run) sind
16.05.2026 vollständig entfernt. Detail-Row wird ausschließlich durch
`_rs_spy_row_html()` gerendert.

### Detail-Zeile (vereint seit 17.05.2026)

`_rs_spy_row_html(stock)` rendert eine einzelne Zeile, die drei
Kontexte zusammenfasst:

```
RS vs. SPY (20T)    -11.3% (Aktie -7.3%, -3 Pkt)
```

Aufbau:
- Hauptwert: `rs_pct` aus `stock["rel_strength_20d"]` mit Vorzeichen,
  rot/grün/dim je nach Punkte-Bilanz
- Klammer-Kontext 1 (optional): `Aktie ±Y.Y%` aus
  `stock["perf_20d"]` — Standalone-20T-Performance der Aktie für
  Vergleich-Kontext zum Markt-Benchmark
- Klammer-Kontext 2: Sub-Score-Punkte-Beitrag (`+N Pkt` / `0 Pkt`),
  dimmed in `.85em`

Vor 17.05.2026 lebten zwei separate `<tr>`-Zeilen nebeneinander
(`Rel. Stärke (20T)` für Standalone-Kontext + `RS vs. SPY (20T)` für
Punkte). Beide lasen denselben `rel_strength_20d`-Datenpunkt; die
Doppel-Anzeige war Restzeile aus PR-Welle 30.04.2026 (RS-vs-Sektor-
Ablösung). Zusammengeführt in PR 17.05.2026.

Bei fehlendem `perf_20d` wird die Aktie-Klammer weggelassen — Edge-
Case-tolerant. Bei `rel_strength_20d=None` returnt der Helper leeren
String (gesamte Zeile unsichtbar).

---

## Position-Tracking (Exit-Signale)

`positions.json` listet offene Positionen für Exit-Score-Berechnung im
Daily-Run. **Wird nicht im Repo gespeichert** (Privacy) — der Workflow
schreibt sie zur Laufzeit aus dem GitHub-Secret `POSITIONS_JSON`.

### Schema

```json
{
  "TICKER": {
    "entry_date":  "YYYY-MM-DD",
    "entry_price": 12.34
  }
}
```

`entry_date` im ISO-Format (Achtung: `score_history.json` nutzt `DD.MM.YYYY`
intern, der Lookup im Code rechnet um). `entry_price` als Float in USD.

### Quelle: privater Gist (Phase 2) mit POSITIONS_JSON-Fallback

Ab Phase 2 ist die kanonische Quelle ein **privater User-Gist**
(siehe Sektion **Position-Tracking (Phase 2 — Gist-Sync)** unten).
Beide Workflows ziehen ``squeeze_data.json`` über
``scripts/pull_gist_data.py`` und materialisieren daraus
``positions.json``:

```yaml
- name: Pull squeeze_data from Gist
  env:
    GIST_ID:        ${{ secrets.GIST_ID }}
    GIST_TOKEN:     ${{ secrets.GIST_TOKEN }}
    POSITIONS_JSON: ${{ secrets.POSITIONS_JSON }}   # Migration-Fallback
  run: python scripts/pull_gist_data.py
```

Reihenfolge der Quellen (in pull_gist_data.py):
1. Gist (``GIST_ID`` + ``GIST_TOKEN`` gesetzt, API erreichbar, Datei
   ``squeeze_data.json`` enthält ``positions``).
2. ``POSITIONS_JSON``-Secret als Migrations-/Fallback-Pfad
   (alte Single-Position-Konfiguration).
3. Leeres Dict → ``process_exit_signals()`` no-op.

Sobald der User die Position in den Gist umgezogen hat, kann das
``POSITIONS_JSON``-Secret entfernt werden — der Code-Pfad bleibt nur
noch für Tests / Forks aktiv.

### Exit-Score-Komponenten (0–100, gewichtet, Cap 100)

| Komponente        | Gewicht | Logik |
|-------------------|--------:|---|
| Trailing-Stop     | **40 %** | Drawdown vom `high_since_entry`. ≥ `EXIT_TRAILING_STOP_PCT` (12 %) → 100, linear darunter |
| Setup-Verfall     | **25 %** | Setup-Score am Entry-Tag (aus `score_history`) vs. heute (aus aktuellem Run). Drop ≥ `EXIT_SETUP_DROP_THRESHOLD` (20 Pkt) → 100 |
| Distribution-Day  | **20 %** | heute RVOL ≥ `EXIT_DISTRIBUTION_RVOL` (3.0×) **und** Tages-PnL < 0 → 100, sonst 0 |
| Time-Decay        | **15 %** | ab `EXIT_TIME_DECAY_DAYS` (10) Tagen ohne Tagesbewegung ≥ `EXIT_TIME_DECAY_MOVE_PCT` (8 %) linear bis Tag 20 → 100 |

Alert-Schwellen + Cooldown (alles in `config.py` konfigurierbar):
- `EXIT_ALERT_THRESHOLD = 60` → ntfy-Push `📉 Exit N | ±N% | top driver`
- `EXIT_PROFIT_TAKE_PCT = 50.0` → ntfy-Push `💰 Profit-Take | +N% seit Entry | Halbe Position?`
- `EXIT_COOLDOWN_HOURS = 4` pro **(Ticker, Alert-Typ)** via Key-Prefix `exit_` / `profit_` in `agent_state.json` (gemeinsame State-Datei mit ki_agent, kollisionssicher durch Prefix)

Implementierung in `generate_report.py`:
- `compute_exit_score(ticker, position, current_data, history)` — pure Funktion
- `process_exit_signals(stocks)` — wird im Daily-Run nach Step 4 (HTML) aufgerufen, leise Fehler

### Setup-Verfall-Symmetrie: raw vs. raw

**Wichtig:** `setup_at_entry` **und** `setup_today` werden beide aus
`score_history` (raw, pre-smoothing) gelesen. `setup_scores` in
`app_data.json` ist **smoothed** und wird nur fürs Frontend (Kachel)
und die Alert-Anzeige genutzt — **nicht** für den Exit-Vergleich.

Hintergrund (Bug, behoben am 02.05.2026): zuvor hatte
`process_exit_signals` `setup_today` aus `setup_today_by_ticker`
(= `s["score"]`, smoothed) gezogen. `setup_at_entry` kommt aber
aus `score_history` (raw). Die Mischung erzeugte Glättungs-Artefakte:
ein Eintages-Spike am Entry-Tag (z. B. INDI raw 91.56 am 27.04. nach
einem Tag) lief gegen den smoothed Wert von heute (61.1 nach drei-
Tage-Glättung) und produzierte einen scheinbaren „Drop" von 30 Pkt,
der größtenteils Mittelung war. Symmetrische raw-vs-raw-Variante
vergleicht heutigen raw-Eintrag aus `score_history.{ticker}[-1]`
mit dem raw-Eintrag am `entry_date`.

### Wichtig: niemals `positions.json` committen

`.gitignore` enthält `positions.json`. Bei einem Refactor des `_load_positions()`-Pfads diese Regel beibehalten — die Datei darf nie ins Repo wandern. Bei lokalem Test eine `positions.json` anlegen ist OK; sie wird vom Git ignoriert.

---

## Position-Tracking (Phase 2 — Gist-Sync)

Watchlist und Position sind ab Phase 2 **entkoppelt**: Watchlist-Ticker
sind nur beobachtet; Position ist optional. Beide Datenstrukturen liegen
in einem **privaten User-Gist**, der vom Browser (lesen + schreiben) und
vom Workflow (nur lesen) angesprochen wird.

### Setup (User-Action, einmalig)

1. `gist.github.com` → **Create secret gist**, Filename
   `squeeze_data.json`, Inhalt:
   ```json
   {
     "watchlist": [],
     "positions": {}
   }
   ```
2. Gist-ID aus der URL kopieren (`gist.github.com/<user>/<id>` → `<id>`).
3. Repo-Secrets setzen:
   - `GIST_ID` = die kopierte ID
   - `GIST_TOKEN` = PAT mit Scope `gist` (oft derselbe wie der bereits
     für Watchlist genutzte PAT, falls dort `gist` schon aktiviert ist)
4. Browser: bestehender PAT im Settings-Panel **muss `gist`-Scope haben**
   (sonst können `gistLoad` / `gistSave` keine API-Calls absetzen — UI
   zeigt dann `⚠ Gist-Sync HTTP 404` und merkt nur lokal). Token wird
   im selben localStorage-Key (`ghpat_squeeze`) gespeichert wie für
   Repo-Watchlist-Sync.
5. Optional: ``POSITIONS_JSON``-Secret nach erfolgreicher Migration
   leeren — der Fallback-Pfad bleibt aber aktiv, falls man später
   ein zweites Repo provisioniert.

### Schema

```json
{
  "watchlist": ["TICKER", ...],
  "positions": {
    "TICKER": {
      "entry_date":           "YYYY-MM-DD",
      "entry_price":          12.34,
      "shares":               35,
      "entry_dtc":            18.36,
      "entry_short_float":    30.56,
      "entry_cost_to_borrow": 20.0,
      "entry_snapshot_ts":    "2026-04-27T14:00:00Z",
      "entry_monster_score":  72.5,
      "entry_ki_score":       80,
      "entry_rvol":           3.2,
      "entry_si_trend":       "up",
      "entry_conviction_components": {
        "setup": 28, "earliness": 21, "anomaly": 14, "regime": 11
      },
      "entry_thesis":         "Trigger: 13D-Filing + DTC 12 + RVOL-Spike.",
      "no_exit_alerts":       false
    }
  }
}
```

`shares` ist neu gegenüber Phase 1 — wird im Frontend für Stück-Anzeige
genutzt. Die Exit-Score-Logik (`compute_exit_score`) ignoriert `shares`
weiterhin (rechnet nur mit `entry_price`).

**Trigger-4-Snapshot (`entry_dtc` / `entry_short_float` /
`entry_cost_to_borrow` / `entry_snapshot_ts`)** ist optional und wird
beim Position-Open im Frontend aus `_APP_DATA.watchlist_cards[ticker]`
gelesen (Quelle: enriched Top-10-Daten). Felder dürfen einzeln `null`
sein (Driver wird bei der Erosion-Berechnung übersprungen, aber andere
Drivers bleiben bewertbar). `entry_snapshot_ts` markiert die Existenz
des Snapshots — fehlt es, ist der Setup-Erosion-Trigger auf
`available=False` mit reason `no_entry_snapshot`, was Bestandspositionen
vor der Schema-Erweiterung (06.05.2026) sauber abgrenzt. Backfill ist
manuell (Position schließen + neu eröffnen).

**Score-Snapshot-Erweiterung (15.05.2026)** — fünf zusätzliche Felder
beim Position-Open auto-snapshottet (alle optional, alle aus
`_APP_DATA`):

| Feld | Quelle | Bedeutung |
|---|---|---|
| `entry_monster_score` | `monster_scores[ticker]` | Setup × KI-Boost-Aggregat zum Entry |
| `entry_ki_score` | `watchlist_cards[ticker].ki_signal_score` | KI-Agent-Score zum Entry |
| `entry_rvol` | `watchlist_cards[ticker].rel_volume` | Volumen-Spike-Magnitude zum Entry |
| `entry_si_trend` | `watchlist_cards[ticker].si_trend` | SI-Trend-Kategorie (`up`/`down`/`sideways`/`no_data`) |
| `entry_conviction_components` | `conviction_scores[ticker].components` | Sub-Objekt `{setup, earliness, anomaly, regime}` mit Conviction-Aufschlüsselung |

Plus User-Freitext `entry_thesis` (optional, max 500 Zeichen) — wird
beim Position-Schließen automatisch in die These-Textarea
**pre-gefüllt** (Cache aus Bug-A-Recovery hat Vorrang vor Pre-Fill).
Wenn beim Schließen editiert, landet der finale Wert im
`closed_trades[i].thesis` (Schema dort unverändert). Bestandspositionen
vor 15.05.2026 haben kein `entry_thesis` — Pre-Fill fällt auf leer,
User füllt manuell wie zuvor.

Soft-Migration für alle Score-Snapshot-Felder: bei Bestandspositionen
sind sie schlicht `undefined`, Render und Auswertung sind null-tolerant.

**Opt-Out-Flag `no_exit_alerts` (18.05.2026):** Boolean-Feld auf
Positions-Ebene. `True` → komplettes Skip aller Exit-Push-Trigger
(Phase-1 `process_exit_signals` in `generate_report.py` und Phase-2
`process_exit_signals` in `ki_agent.py` — beide loop-Heads prüfen das
Flag und `continue`/`return` ohne `compute_exit_score` zu rufen).
Gedacht für bewusste Halt-Positionen (Buy-and-Hold), bei denen
Exit-Druck-Pushes nur Lärm sind. Default `False`/fehlend → bestehendes
Verhalten unverändert (Backward-compat). Wird via
`_build_phase2_positions_payload` als `bool()`-gewrappter Wert in
`app_data["positions"][ticker]` propagiert, damit Phase-2 das Flag
durch denselben Read-Pfad bekommt wie Phase-1.

### Datenfluss

| Akteur | Lesen | Schreiben |
|---|---|---|
| `scripts/pull_gist_data.py` (Workflow) | GET `gists/<GIST_ID>` | `positions.json` + ggf. `watchlist_personal.json` (Materialisierung) |
| `generate_report.py` (Workflow) | `positions.json`, `watchlist_personal.json` | (unverändert — beide Files weiterhin der Read-Pfad im Python-Code) |
| Browser `gistLoad()` | GET `gists/<GIST_ID>` mit User-PAT | Cache `_GIST_DATA` |
| Browser `gistSave(data)` | — | PATCH `gists/<GIST_ID>` mit User-PAT |
| UI-Aktion „Position eröffnen" | `gistLoad()` | `gistSave({...positions: {ticker: {entry_date, entry_price, shares}}})` |
| UI-Aktion „Position schließen" | `gistLoad()` | `gistSave(without ticker in positions)` |
| UI-Aktion „Aus Watchlist entfernen" | `gistLoad()` + bestehender `wlRemoveTicker` | `gistSave(without ticker in watchlist & positions)` + `wlSave` (Repo-Datei) |

`GIST_ID` wird zur Render-Zeit per ENV-Variable in den HTML-Output
injiziert (`const GIST_ID = '…'` ganz oben im JS-Block, sanitized auf
`[A-Za-z0-9]{,64}`). Leerer String → `buildPositionPanel` zeigt
„Position-Tracking inaktiv — Gist nicht konfiguriert".

### Workflow-Steps

```yaml
- name: Pull squeeze_data from Gist
  env:
    GIST_ID:        ${{ secrets.GIST_ID }}
    GIST_TOKEN:     ${{ secrets.GIST_TOKEN }}
    POSITIONS_JSON: ${{ secrets.POSITIONS_JSON }}
  run: python scripts/pull_gist_data.py

- name: Generate squeeze report
  env:
    NTFY_TOPIC:       ${{ secrets.NTFY_TOPIC }}
    EDGAR_USER_AGENT: ${{ secrets.EDGAR_USER_AGENT }}
    GIST_ID:          ${{ secrets.GIST_ID }}   # in HTML embedden
  run: python generate_report.py
```

`pull_gist_data.py` ist **fail-soft**: API down / 401 / Parse-Fehler
führen nicht zum Workflow-Abbruch — der Daily-Run greift dann auf den
`POSITIONS_JSON`-Fallback zurück (Watchlist-File bleibt unangetastet,
weil das in-Repo-File ohnehin als sekundäre Quelle gilt).

### Frontend — Position-Panel in expandierter Watchlist-Karte

`buildPositionPanel(ticker, currentPrice)` rendert je nach State:
- **Position offen:** Entry-Datum, Einstiegskurs, Stückzahl, P&L
  (gegen aktuellen Spot), Buttons „Position schließen" + „Aus
  Watchlist entfernen".
- **Keine Position:** Button „Position eröffnen" → klappt Formular
  mit Datum (heute default), Einstiegskurs (Spot default) und
  Stückzahl auf. Save → `gistSave` + Panel-Refresh.
- **Lädt:** Placeholder, bis `gistLoad()`-Response da ist
  (Async-Refresh via `_refreshPositionPanel(ticker)`).
- **Kein GIST_ID / kein Token:** Hinweis + Settings-Verweis.

Optimistic UI: `gistSave` schreibt erst den Cache, dann den Gist —
die UI bleibt responsiv, Sync-Fehler erscheinen als `⚠ Gist-Sync …`-
Warnung über `_wlWarn()`.

### Pflege

- Schema-Änderungen (z. B. neues Feld `entry_currency`) gleichzeitig
  in `pull_gist_data.py`, `_load_positions()`, `compute_exit_score`
  und `buildPositionPanel` (`pos.entry_*`-Lookups) durchziehen.
- `GIST_FILE = "squeeze_data.json"` ist hartkodiert in
  `scripts/pull_gist_data.py` und im JS — bei Umbenennung beide Stellen
  synchron halten.
- Niemals einen Public-Gist verwenden — Position-Daten sind
  privacy-relevant.

---

## Phase 2 exit_state-Schema (app_data.json)

Pro offener Position schreibt der Daily-Run via
`_build_phase2_positions_payload` ein Position-Sub-Dict nach
`app_data["positions"][ticker]`. Felder (Top-Level):

| Key | Typ | Bedeutung |
|---|---|---|
| `entry_date`, `entry_price`, `shares`, `entry_fx`, `fx_estimated` | aus Gist | Stammdaten beim Position-Open |
| `entry_dtc`, `entry_short_float`, `entry_cost_to_borrow`, `entry_snapshot_ts` | aus Gist (optional) | Trigger-4-Setup-Erosion-Snapshot beim Open |
| **`current_price`** (neu seit 16.05.2026) | float \| None | Aktueller Spot-Preis. Reihenfolge: Top-10-Lookup (`stocks[t].price`) → `_fetch_position_market_data`-yfinance-Singleton-Fallback → `None`. Update-Frequenz: **2× pro Werktag** (premarket 06:17 UTC + postclose 21:37 UTC Daily-Run). KI-Agent-Tick (xx:17) berührt das Feld nicht; `**existing`-Spread in `save_signals` preserviert den letzten Daily-Run-Wert. Stündliche Updates wären separater Folge-PR (KI-Agent-Tick-Erweiterung). |
| `exit_state` | dict | siehe Sub-Schema unten |

`current_price` schließt Health-Check S3 für alle Positionen mit
yfinance-Verfügbarkeit. Bei echtem Fetch-Fehler bleibt das Feld `None`
— S3 meldet dann zurecht (echter Daten-Lücken-Indikator).

### Sub-Schema `exit_state`

(via `_compute_exit_state` befüllt, in `app_data["positions"][ticker]["exit_state"]`)

| Key | Typ | Bedeutung |
|---|---|---|
| `exit_pressure`             | int 0..100  | Composite aus den 6 Trigger-Sub-Scores |
| `triggers`                  | dict        | Sub-Score-Dict pro Trigger (`score_decay`, `profit_lock`, `overheated`, `setup_erosion`, `catalyst`, `trend_break`) |
| `peak_score_since_entry`    | float \| None | ratchet-up-only Setup-Score-Peak seit Entry |
| `peak_pnl_pct_since_entry`  | float \| None | ratchet-up-only PnL-Peak seit Entry (Fraction) |
| `current_score`             | float \| None | heutiger raw Setup-Score |
| `current_pnl_pct`           | float \| None | heutige PnL-Fraction |
| `prev_exit_pressure`        | int \| None   | `exit_pressure` des vorigen Daily-Runs, `None` bei Erstanlage / fehlendem prev_state / nicht-int-castbarem Wert. Wird in Stufe 3b-3 für once-per-cross-Eskalations-Logik gegen den aktuellen `exit_pressure` verglichen. |
| `computed_at`               | str ISO-UTC | Schreib-Zeitstempel |

Read-modify-write durch `_build_phase2_positions_payload`: voriges
`exit_state` aus `prev_app_data` (= `_read_existing_app_data()`)
wird als `prev_state`-Argument an `_compute_exit_state` durchgereicht.
Peak-Felder sind ratchet-up-only; `prev_exit_pressure` ist ein
reines Snapshot-Spiegelfeld (kein Ratchet).

### Trigger-Implementierungs-Status

| Trigger | Gewicht | Status | Daten-Voraussetzung |
|---|---:|---|---|
| `score_decay`   | 30 % | **live** | ≥ 7 Einträge in `score_history` für den Ticker |
| `profit_lock`   | 25 % | **live** | `peak_pnl_pct_since_entry` + `current_pnl_pct` |
| `overheated`    | 20 % | **live** | `rsi14` / `change_2d` / `change_3d` in `top10_metrics` |
| `setup_erosion` | 15 % | **live** | Entry-Snapshot (`entry_dtc` / `entry_short_float` / `entry_cost_to_borrow` / `entry_snapshot_ts`) im Gist + aktuelle Werte aus `s_top` (Top-10-enriched). Drei relative Drops gegen `SETUP_EROSION_WARN_THRESHOLD` (0.30) / `SETUP_EROSION_CRIT_THRESHOLD` (0.50); Combo-Bonus bei ≥ `SETUP_EROSION_COMBO_DRIVERS_MIN` (2) Drivers gleichzeitig in warn. Bestandsposition ohne Snapshot → `available=False` (reason `no_entry_snapshot`). |
| `catalyst`      |  5 % | **live** | Nächstes Earnings-Datum via yfinance `Ticker.calendar`; Trading-Tage bis Earnings ≤ `CATALYST_DAYS_WINDOW` |
| `trend_break`   |  5 % | **live** | `ma21` (EMA21) in `top10_metrics` + `cur_price` aus `_fetch_position_market_data` |

**Spec-Divergenz Trigger 5:** Frühere Stub-Note („Historischer
Earnings-Lookup zwischen Entry und heute") war backward-looking
(Earnings vergangen ohne Reaktion). Die jetzt implementierte
Forward-Variante feuert, wenn die NÄCHSTE Earnings-Veröffentlichung
innerhalb `CATALYST_DAYS_WINDOW` (Default 2) Trading-Tage ahead
liegt — binäres Risiko, vor dem die Position bewusst gesichert
oder geschlossen werden kann. Backward-Variante kann später als
separater Trigger nachgereicht werden, ohne diesen zu ersetzen.

`catalyst`-Schwellen (`config.py`): Sub-Score = 0 wenn keine
Earnings im Fenster, 50 (warn) wenn `0 < days_until ≤
CATALYST_DAYS_WINDOW`, 100 (crit) wenn `days_until == 0`
(Earnings heute). `days_until` zählt Werktage (Mo–Fr), US-
Feiertage werden nicht abgezogen.

Datenfluss: `_fetch_next_earnings_date(ticker, today)` ist
Single-Source-of-Truth — Quelle yfinance `Ticker.calendar`
(`_fetch_yfinance_next_earnings`). Quelle leer → `available=False`.
Fetcher wird per kwarg in den Trigger injiziert (Tests mocken ohne
Netzwerk). Der frühere optionale Finnhub-Earnings-Fallback wurde
entfernt (Aufräum-Welle) — `FINNHUB_API_KEY` war in keinem
Prod-Workflow gemappt, faktisch dormant.

`trend_break`-Schwellen (`config.py`): Sub-Score = 0 wenn
`price ≥ ma21`, 50 (warn) wenn `0 < drop_pct ≤ EXIT_TREND_BREAK_CRIT_PCT`
(3 %), 100 (crit) wenn `drop_pct > 3 %`. `drop_pct = (ma21 − price) /
ma21 × 100`. EMA21 wird in `_compute_indicators` via
`close.ewm(span=21, adjust=False)` berechnet und im
`results[ticker]`-Dict / merge bei Z. ~12700 als `ma21` mitgeführt.

### NaN-Dichtigkeit im Preis-/Exit-Pfad (27.07.2026) — `_finite` ist Pflicht

**Befund (Live-Bug 25.–27.07.):** `_fetch_position_market_data` las
`float(hist["Close"].iloc[-1])` **ohne `dropna`**. Eine letzte yfinance-Zeile
mit `Close = NaN` liefert dann `price = NaN` — **ohne Exception**. NaN verliert
**jeden** Vergleich, deshalb ist die Guard-Form entscheidend:

| Form | NaN-Verhalten |
|---|---|
| `if x > 0:` (positiv) | NaN wird **abgewiesen** (zufällig dicht) |
| `if not isinstance(x, float) or x <= 0:` (negiert) | NaN **rutscht durch** |
| `if x is None:` | NaN **rutscht durch** |

Folge: `trend_break` bekam `drop_pct = NaN`, beide Schwellen-Vergleiche waren
False, der else-Zweig setzte **`crit=True` bei `price=null`** → Fehlalarm-Push
auf allen 6 Positionen, der sich als `last_active: ["trend_break"]` in den
Dedupe-State schrieb (ein **echter** Trendbruch hätte danach keine frische
Flanke mehr erzeugt). Parallel bekam `price_asof` einen **frischen** Stempel
auf einen leeren Preis — #483-Preserve und die Stale-Anzeige (#484) waren
ausgehebelt. Sichtbar war nichts: `_sanitize_for_json` macht aus NaN ein `null`.

**Regel:** Im Preis-/Exit-Pfad wird auf Zahlen **ausschließlich** mit
`_finite(x)` geprüft (`generate_report.py`, direkt nach `_safe_float`) — nie
mit `is None`, nie mit blankem `isinstance`. `_finite` schließt `None`, `NaN`,
`±Inf` und `bool` aus. Neue Trigger/Guards folgen dem; der Regressionsschutz
steht in `scripts/mock_test_nan_price_tightness.py` (je gehärtetem Guard ein
expliziter NaN-Fall **plus** Gegenprobe, dass die Stufung für endliche Werte
unverändert bleibt).

**Quelle statt Symptom:** `_fetch_position_market_data` macht
`dropna(subset=["Close"])` vor jedem Close-Zugriff; bleibt nichts übrig →
`return None` (**kein Preis wird erfunden**), der Fehlschlag wird gezählt.

**Sichtbarkeit:** Der `yfinance_singletons`-Provider-Record deckte bis dahin
nur `^GSPC`/`EURUSD=X` ab — die Positions-Singletons waren blind, deshalb blieb
`consecutive_failures` bei 0, während S3 tagelang crit meldete. Positions-Fetches
zählen jetzt mit, aber **nur bei systemischem Ausfall** in die harte
`coverage_pct`: `_pos_fails_are_systemic(fail, total)` verlangt
`fail ≥ 2` **und** `fail/total ≥ 0.5`. Grund: **Tier 1 feuert ohne
Consecutive-Fenster** (`n_consec ≥ 1` → crit, `health_check.py`), und eine rein
proportionale Coverage `(spy+fx+pos_ok)/(2+pos_total)` hätte bei 1–2 offenen
Positionen einen einzelnen — womöglich transienten — Fehlschlag sofort unter
80 % gedrückt (`(1+1+0)/(2+1) = 66.7 %`). Unterhalb der Systemik-Schwelle steht
der Fehlschlag **trotzdem** im `error`-Text (`position_close_unusable:N`) — ein
error-Text allein ist kein Fail, der Digest wertet nur `http_status != 200`
oder `coverage_pct < Schwelle`. `http_status` hängt weiterhin **nur** an SPY/FX.

### Phase-2-Push-Pipeline: Flanken-/Tages-Cap-Dedupe (23.07.2026)

`process_exit_signals` (ki_agent.py) bündelt + dedupliziert die Exit-Pushes.
Single Push-Helper `_send_exit_p2_push(ticker, body, severity=...)` verteilt
Priority + Tag pro Severity (`escalation`→urgent, `trigger`/`warning`→high).

**Motivation (Easy 23.07.):** Der frühere Zustand feuerte Warnung alle 12h und
jeden Crit-Trigger alle 24h **einzeln** — derselbe anhaltende Trigger
produzierte täglich neue Pushes (Messung: 62 exit_p2-Pushes in 8 Tagen,
AI/IONQ 4×/Tag, LENZ/PDYN/WOLF derselbe `trend_break` 6 Tage in Folge). Easys
Regel: **„EINMAL pro Ticker gewarnt ist genug gewarnt."** Der Befund war
**fehlendes Dedupe** (die Zeit-Cooldowns liefen exakt wie konfiguriert — 12h/24h
— kein Gate-Defekt); die alte Mechanik re-alarmierte bei **anhaltendem** Zustand
und **unbebündelt**.

**Zwei Kanäle, zwei Drosseln:**

| Kanal | Bedingung | Drossel | ntfy | Body |
|---|---|---|---|---|
| **Bundle** (Warnung 55..75 + Crit-Trigger < 75) | ≥ 1 aktive Komponente (crit=True AND available=True, bzw. Pressure in 55..75) | **Flanke inaktiv→aktiv UND max 1×/Ticker/US-Handelstag** | `trigger` (crit vorhanden) sonst `warning` | `🔻 Exit-Signale {T}: {t1, t2} crit · Warnung pressure {p}/100` bzw. `⚠️ Exit-Warnung {T}: pressure {p}/100` |
| **Eskalation** (pressure > 75) | Cross `prev_exit_pressure ≤ 75 < pressure` **UND** `esc_alerted`-Flanke offen (seit letztem Esc-Push nicht < 75 gefallen) | once-per-band-episode, **durchbricht den Tages-Cap** | `escalation` (urgent) | `🚨 Exit-Eskalation {T}: pressure {prev}→{now}/100 · Trigger: {…}` |

**Regeln (Bundle-Kanal):** mehrere gleichzeitig aktive Trigger → **EIN**
gebündelter Push, der alle nennt. Weiterer Trigger-Typ am selben Tag → **kein**
neuer Push (Tages-Cap; der Zustand steht im Report). **Anhaltender** Zustand
(gleiche Komponenten über Tage, keine neue Flanke) → **kein** Push. Neuer
Handelstag + frische Flanke → wieder scharf. Handelstag = ET-ISO-Datum
(`now_et.date()`, geteilt mit dem Markt-Gate), NICHT UTC-Mitternacht.

**Eskalations-Durchbruch (Easy-Entscheid 23.07.):** Eine echte Eskalation
(Pressure kreuzt 75) darf den Tages-Cap durchbrechen — sie ist selten (0× in
der 8-Tage-Messung), selbst-limitiert (nur beim Cross + `esc_alerted`-Flanke)
und das dringendste Signal; sie darf nicht von einer milderen Warnung am selben
Tag geschluckt werden. Die `esc_alerted`-Flanke (per Tick persistiert)
verhindert den früher latenten Per-Tick-Repeat zwischen Daily-Runs (der
`prev_exit_pressure`-Vergleich allein blieb zwischen Daily-Runs konstant).

**State** `state["exit_push_dedupe"][ticker]` (Sub-Dict in `agent_state.json`,
analog `state["exit_cooldowns"]` — gleicher load/save-Pfad, gleiche
Last-Write-Wins-Race-Semantik wie push_history):
`{last_active: [sortierte Komponenten inkl. "__warning__"], last_push_date:
"YYYY-MM-DD" (ET), esc_alerted: bool, updated: Berlin-ISO}`. Helper
`_exit_dedupe_get/_set/_prune`. Pruning nach `EXIT_PUSH_DEDUPE_PRUNE_DAYS` (30)
ohne Update → geschlossene Positionen (Ticker fällt aus `positions`) altern raus.

**FAIL-SAFE (nicht verhandelbar):** State fehlt/korrupt (kein Dict, kaputter
Eintrag) → `_exit_dedupe_get` liefert `{}` → `prev_active` leer → jede aktive
Komponente = frische Flanke → **PUSH** (lieber doppelt als verschluckt). Send-
Fehler → `last_push_date` NICHT gesetzt + Flanke offen gehalten → nächster Tick
retried. `_exit_dedupe_set` coerct ein korruptes Container-Objekt zu frischem
Dict statt zu crashen.

**Deprecated:** `EXIT_PUSH_WARNING_COOLDOWN_HOURS` (12) /
`EXIT_PUSH_TRIGGER_COOLDOWN_HOURS` (24) + die `_exit_cooldown_*`-Helper +
`exitp2_warning_{T}` / `exitp2_trigger_{T}_{name}`-Keys werden von der neuen
Logik **nicht mehr gelesen** — bleiben als Rollback-Anker. Eskalations-
Invariante unverändert: `prev_exit_pressure` None/über-Schwelle → kein Cross →
kein Push (Guard gegen Eskalation auf frisch eröffneter Über-Schwelle-Position).

**Markt-/Validity-Gates (#381, 21.06.2026):** Vor beiden Kanälen greifen
zwei Disziplin-Gates. (1) **Markt-Gate** — die gesamte
`process_exit_signals`-Pipeline skippt an Wochenenden UND US-Feiertagen
(`config.US_MARKET_HOLIDAYS`, gemeinsames Shared-Set mit health_check S4;
`now` injizierbar für deterministische Tests; Cron läuft 24/7, daher sitzt das
Gate im Code). (2) **Validity-Gate** — der Trigger-Push feuert nur bei
`available is True`; `generate_report` setzt das in allen 6 Trigger-Success-
Branches explizit, stale Altbestand (Key absent → None, `price=None`) wird
suppressed. `edgar_filing` ist Anomaly-Pfad (`detect_anomalies`) und von beiden
Gates **nicht** betroffen. Die `available`-Default-Semantik ist bewusst
**asymmetrisch** über drei Konsumenten (Push strikt `is not True` · Composite-
Pressure liberal `.get(...,True)` · Frontend `buildPositionStatus` tolerant
`=== false`) — Inline-Kommentare an den Lese-Stellen; volle Evidenz-Historie
im SESSION_HANDOVER §6-Holiday-Eintrag (#378→#381-Kippung).

Audit-Log-Präfixe: `[exit_p2] SENT|SKIP|FAIL <klasse> <ticker>: …`
in stdout (Workflow-Log). Push-Fail (NTFY-Disabled, POST-Fehler) →
KEIN Cooldown gesetzt, nächster Tick retried.

### Push-History-Persistenz (Stufe 3c-1)

Vier ntfy-Push-Sender sind instrumentiert und persistieren jeden Versuch
(SENT **und** FAIL) als FIFO in `agent_state.json["push_history"]`:

| Sender | Kind | Severity | Trigger-Feld |
|---|---|---|---|
| `_send_anomaly_ntfy` (ki_agent) | `anomaly` | aus `anom["severity"]` | `anom["trigger"]` |
| `_send_exit_p2_push` (ki_agent) | `exit_p2` | `escalation` / `warning` / `trigger` | bei `trigger`-Klasse: Trigger-Name; sonst `null` |
| `send_ntfy_alert` (ki_agent, Earnings) | `earnings_immediate` | `default` | `null` |
| `_send_exit_ntfy` (generate_report) | `exit_p1` | `default` | `exit_alert` / `profit_take` |

Schema pro Eintrag:
`{ts (Berlin-ISO), ticker, kind, severity, trigger, body, success,
suppressed, suppress_reason}`. `suppressed=True` markiert absichtlich
nicht-versendete Pushes (Conviction-Gating); `suppress_reason` enthält
den Kurz-Code (`"conviction_below_threshold"` etc.). Bei `suppressed=False`
ist `suppress_reason=None`.

Cap: `PUSH_HISTORY_MAX = 100` (FIFO, älteste raus). Helper `_record_push`
lebt als Single-Source-of-Truth in `push_history.py` (Repo-Root) und wird
sowohl von `ki_agent.py` als auch von `generate_report.py` per `from
push_history import _record_push` eingezogen — bei Schema-Änderung nur
diese eine Stelle anpassen.

Daily-Summary-E-Mail (`send_daily_summary`) ist **nicht** instrumentiert —
push_history ist auf ntfy-Versand beschränkt, E-Mail-Pfad bleibt außen vor.

State-Race-Robustheit: FIFO-Cap = 100 macht uns gegen einzelne fehlende
Einträge robust bei Race zwischen ki_agent und Daily-Run. Last-Write-Wins
akzeptiert. Im Daily-Run wird der State nur gespeichert, wenn `n_sent > 0`
oder `push_history` in diesem Run gewachsen ist (failed-Push-Audit muss
erhalten bleiben).

### app_data.json-Spiegel (Stufe 3c-2)

`push_history` wird im Daily-Run aus `agent_state.json` nach
`app_data.json` gespiegelt (read-only-Spiegel, identisches Schema,
identische Reihenfolge — keine Filterung, kein Renaming). Quelle bleibt
`agent_state.json`; Stufe 3c-2 liefert nur den Browser-Lese-Pfad ohne
zusätzlichen HTTP-Request. Last-Write-Wins zwischen Daily-Run und
parallelen ki_agent-Ticks akzeptiert. Fail-soft bei fehlender oder
unparsbarer State-Datei → leere Liste, kein Crash.

### UI Notification-History (Stufe 3c-3 — live)

Hamburger-Menü-Eintrag „Push-Historie" öffnet
`<section id="push-history-section">` (analog zu Trade-Journal-Pattern,
gleiche `info-panel`/`info-box`-Klassen, gleiche `.tj-filters`-Optik
für Filter und Stats-Grid für Statistik). Drei Boxen:

- **Stats:** Gesamt-Anzahl, Erfolgsrate, ältester / neuester Eintrag,
  Aufteilung nach Severity (`high` / `medium`), Aufteilung nach `kind`.
  Stats werden aus der **kompletten** push_history berechnet — nicht
  aus der gefilterten Sicht, damit die Erfolgsrate nicht vom aktiven
  Filter abhängt.
- **Filter:** Zeitraum (alle / 24 h / 7 d), Severity (alle / high /
  medium), Art / `kind` (alle / anomaly / exit_p1 / exit_p2 /
  conviction_high / earnings_immediate), Ticker-Free-Text. Default
  „alle" für jeden Slot.
- **Liste:** Eine `.ph-row` pro Eintrag, neueste oben. Format:
  Zeitstempel · Ticker · Severity-Pill (rot/grau) · Trigger-Name ·
  Body (raw — enthält bereits Emojis aus den Sender-Funktionen, keine
  zusätzliche Icon-Logik im Frontend). Bei `success=false` zusätzlich
  ⚠-Indikator.

Render-Funktion `renderPushHistory()` ist rein lesend auf
`window._APP_DATA.push_history` und filtert clientseitig. Bei leeren
Filter-Slots zeigt sie dezenten Hinweis statt verwirrend leerer Liste
(z. B. „Noch keine Exit-P2-Pushes gespeichert" wenn der `kind`-Filter
auf einen nie aktiven Sender zeigt).

CSS lebt in `templates/head.jinja` unter „Push-Historie (Phase 2 Stufe
3c-3)" — eigene `.ph-row`/`.ph-sev-pill`/`.ph-kind-pill`/`.ph-empty`-
Klassen plus eine Mobile-Override-Regel ab 480 px für volle Spalten-
Breite der Filter-Labels.

### Phase 3 Exit-Signal — Blow-off-Top (spec'd, noch nicht implementiert)

Phase 3 ergänzt einen einzelnen Trigger `blowoff_top` für parabolische
Endphasen-Squeezes (50 % in 5 d UND Reversal heute ≤ −5 %). Spec liegt
in ``docs/phase3_exit_spec.md`` — Single-Source-of-Truth für den
späteren Code-Bau. **Implementation erfolgt erst nach Live-Test bei
einer offen-gehaltenen Position in einem CRMD-artigen Setup**, in der
Phase-2-Trigger empirisch zu spät reagiert haben.

IV-Crush war ursprünglich als zweiter Phase-3-Trigger geplant, wurde
aber 15.05.2026 gestrichen (Daten-Limits + geringer Trading-Wert für
Aktien-Halter). Begründung steht in Sektion E der Spec.

---

## Trade-Journal (Phase 2.5)

Erweiterung des Position-Trackings um persistente Erfassung
geschlossener Trades + Statistik-Übersicht. Daten leben im selben
privaten Gist (`squeeze_data.json`), neue Top-Level-Sektion
`closed_trades`. Reines Frontend-Feature — der Daily-Run / KI-Agent
ignoriert `closed_trades` weiterhin (`pull_gist_data.py` zieht es
nicht in eine Materialisierungs-Datei).

### Schema-Erweiterung

```json
{
  "watchlist":     [...],
  "positions":     {...},
  "closed_trades": [
    {
      "ticker":          "INDI",
      "entry_date":      "2026-04-27",
      "entry_price":     3.76,
      "exit_date":       "2026-05-15",
      "exit_price":      4.50,
      "shares":          35,
      "pnl_abs":         25.90,
      "pnl_pct":         19.7,
      "thesis":          "RVOL-Spike + Insider-Buy",
      "lesson":          "zu früh verkauft, lief weiter",
      "max_setup_score": 82,
      "duration_days":   18,
      "closed_at":       "2026-05-15T18:42:11.000Z",
      "entry_fx":         0.92,
      "exit_fx":          0.91,
      "exit_fx_eur":     143.33,
      "realized_pnl_eur": 22.10
    }
  ]
}
```

`thesis` und `lesson` sind optionale Free-Text-Felder. `max_setup_score`
wird beim Schließen aus `window._SCORE_HISTORY[ticker]` ermittelt
(größter Score zwischen `entry_date` und `exit_date`, ISO-Vergleich
nach DE→ISO-Konvertierung). `pnl_abs = (exit_price − entry_price) ×
shares` in USD. `closed_at` ist Browser-Wallclock-ISO für
Reihenfolge-Debug.

#### EUR-Felder (Stufe 3/4, persistiert ab 06.05.2026)

Vier optionale numerische Felder, die den realisierten Gewinn auch
historisch korrekt in EUR rekonstruierbar machen — ohne sie würde der
Trade-Journal-Renderer auf den **aktuellen** `_FX_USD_EUR` zurückfallen
und alte Trades bei FX-Schwankungen falsch darstellen.

| Feld | Typ | Bedeutung |
|---|---|---|
| `entry_fx`         | Float \| None | EUR pro 1 USD zum **Entry-Tag**. Resolution-Kette in `wlSubmitClose` (`generate_report.py:9387-9396`): zuerst `pos.entry_fx` aus dem Gist, sonst Backfill aus `window._POSITIONS_DATA[ticker].entry_fx` (gesetzt vom Daily-Run, `generate_report.py:11294-11301`). `null` wenn beide Quellen leer. |
| `exit_fx`          | Float \| None | EUR pro 1 USD zum **Exit-Zeitpunkt** = aktueller `window._FX_USD_EUR` beim Schließen. `null` wenn FX-Bridge nicht verfügbar. |
| `exit_fx_eur`      | Float \| None | `exit_price × exit_fx × shares`, gerundet auf 2 Nachkommastellen — das EUR-Äquivalent des Verkaufserlöses (Brutto). |
| `realized_pnl_eur` | Float \| None | `exit_fx_eur − (entry_price × entry_fx × shares)`, gerundet auf 2 Nachkommastellen — der tatsächliche EUR-PnL unter Berücksichtigung beider FX-Endpunkte. `null` wenn `entry_fx` oder `exit_fx` fehlt. |

Reader-Helper in `generate_report.py:6333-6354`: `_tjResolveEntryFx`,
`_tjResolveExitFx`, `_tjResolvePnlEur` sind die Single-Source-of-Truth
für die Trade-Journal-Anzeige; alte Trades ohne diese Felder fallen
auf den Live-`_FX_USD_EUR`-Approx zurück (Migrations-Pfad,
dokumentiert in den Helpern).

### Datenfluss

| Akteur | Lesen | Schreiben |
|---|---|---|
| `wlSubmitClose(ticker)` | `gistLoad()` + `_SCORE_HISTORY` | `gistSave({...positions: ohne ticker, closed_trades: [...alt, neu]})` |
| `renderTradeJournal()` | `gistLoad()` (closed_trades) + DOM-Filter | — |
| `pull_gist_data.py` (Workflow) | Gist (komplett) | nur `positions.json` + ggf. `watchlist_personal.json` — `closed_trades` wird ignoriert |

### UI

- **Hamburger-Menü** → neuer Eintrag „Trade-Journal" (Lucide-Icon
  `clipboard-list`), zwischen „Score-Methodik" und „Score-Sortierung".
- **Position-Close-Form** ersetzt den alten ein-Klick-`confirm()`-Dialog:
  `<input type="date">` Verkaufsdatum (default heute),
  `<input type="number">` Verkaufskurs (default Spot),
  `<textarea>` These und Lesson (beide optional). Submit ruft
  `wlSubmitClose(ticker)`.
- **Trade-Journal-Sektion** (`#trade-journal-section`, hidden bis
  geöffnet) — drei `info-box--full`-Karten: Statistik-Grid, Filter
  (Zeitraum + Hit/Miss), Trade-Liste neueste zuerst.

### Statistiken (`renderTradeJournal`)

| Kennzahl | Berechnung |
|---|---|
| Trades | `filtered.length` |
| Hit-Rate | `winners.length / filtered.length × 100` |
| Ø Rendite | Mittelwert aller `pnl_pct` |
| Ø Gewinner / Verlierer | Mittelwert nur positiver / nur negativer `pnl_pct` |
| Summe P&L | `Σ pnl_abs` (USD + EUR-Spiegel via `_FX_USD_EUR`) |
| Bester / Schlechtester | Trade mit `max(pnl_pct)` / `min(pnl_pct)` |
| Setup-Score-Korrelation | Ø `max_setup_score` getrennt für Gewinner / Verlierer |

Filter: Zeitraum (alle / 30 / 90 / 365 d, gegen `exit_date`) und
Ergebnis (alle / Gewinner / Verlierer).

### Knaller-Trade-Label (Phase 2, 16.05.2026)

Markiert einzelne Trades als **Knaller-Hit** (`▲ TOP 10%`) oder
**Knaller-Crash** (`▼ BOT 10%`) basierend auf der Backtest-Bucket-Tail-
Verteilung. Pure Display-Auswertung, keine Score-Logik berührt.

**Definition (Hybrid mit absolutem Floor):**

| Label | Bedingung | Floor | Fallback bei n<30 im Bucket |
|---|---|---|---|
| `▲ TOP 10%` (Hit) | `pnl_pct ≥ P90(return_10d)` im passenden `entry_score_bucket` | `pnl_pct ≥ +10%` | absolute Schwelle `≥ +25%` |
| `▼ BOT 10%` (Crash) | `pnl_pct ≤ P10(return_10d)` im passenden Bucket | `pnl_pct ≤ −10%` | absolute Schwelle `≤ −20%` |

**Bucket-Sync:** Bucket-Grenzen `<50` / `50-69` / `≥70` sind in **drei**
Stellen identisch zu halten:
- `_tjScoreBucket(score)` (Trade-Journal-Klassifikation pro Trade)
- `_btBucketStats(data)` (Backtest-Panel-Aggregation)
- `_tjBucketRef()` (Knaller-Phase-2-Referenz, lazy lazy-async)

Bei Bucket-Grenzen-Änderung alle drei Stellen synchron pflegen.

**Datenquelle:** `backtest_history.json` über `window._BT_DATA`-Bridge
(gesetzt nach `_btData`-Load im Backtest-Panel) — Fallback eigener
`fetch('./backtest_history.json')` wenn Trade-Journal vor dem
Backtest-Panel gerendert wird. `_tjBucketRef` cached das Ergebnis in
`window._TJ_BUCKET_REF._cached = true`.

**Statistik-Zelle „Knaller"** im Stats-Grid (full-width):
`▲ H/W X% · ▼ C/L Y%` (H=Hits, W=Gewinner-total, X=Quote · C=Crashes,
L=Verlierer-total, Y=Quote). Bei <5 Gewinnern: `(n=N zu wenig)` statt
Prozentzahl. Tooltip mit Definitions-Erklärung.

**Per-Trade-UI:** Text-Badge `▲ TOP 10%` (grün) bzw. `▼ BOT 10%` (rot)
direkt nach dem Ticker. CSS-Klassen `.tj-knaller-badge`
+ `.tj-knaller-hit`/`.tj-knaller-crash`. Tooltip enthält konkrete
Bucket-P90/P10-Schwelle und n. Zusätzlich Container-Klasse
`.tj-trade-knaller-hit` / `-crash` für 5-px-Border-Akzent statt 3 px
(bestehende `.tj-trade-win`/`-loss`-Border-Farbe bleibt unverändert).

Badge-Design-Entscheidung (16.05.2026, ersetzt Emoji-Variante aus PR
#172): klar lesbar ohne Tooltip-Hover, konsistent zur restlichen Tool-
Pill-Optik (Conviction-Level, SI-Trend, Run-Phase-Pill), mobile-tauglich.

**Backtest-Referenz-Charakter:** Knaller-Label vergleicht gegen die
**komplette Backtest-Verteilung pro Bucket**, nicht gegen Easy's eigene
Trade-Sammlung. Damit ist die Klassifikation ab Trade #1 nutzbar —
Sample-Size-Effekt nur in der aggregierten Hit-Rate-Statistik
(„statistisch erwartet ≤ 10% deiner Gewinner als Hits"). Bei
`backtest_history.json` heute n=818/327/118 je Bucket → P90/P10
solide berechenbar.

### Pflege

- Bei Schema-Änderung in `closed_trades` (z. B. neues Feld `tags[]`)
  immer simultan: `wlSubmitClose` (Schreiber), `renderTradeJournal`
  (Leser/Anzeige), CLAUDE.md-Schema-Block oben.
- **Bucket-Grenzen-Änderung** (50/70): `_tjScoreBucket`,
  `_btBucketStats` und Bucket-Iteration in `_tjBucketRef` synchron
  halten. Falls neue Bucket-Klasse hinzukommt, auch
  `entry_score_bucket`-Klassifikation für Bestandstrades bedenken
  (kein automatischer Backfill — pro Trade beim Re-Open neu).
- **Knaller-Schwellen-Anpassung** (`_TJ_KNALLER_FLOOR_HIT/CRASH` /
  `_TJ_KNALLER_FALLBACK_HIT/CRASH` / `_TJ_KNALLER_MIN_N`): aktuell als
  JS-Konstanten in `renderTradeJournal`-Umfeld. Bei Bedarf nach
  `config.py` exportieren und via Render-Context durchreichen.
- Score-Methodik-Sync-Regel ist **nicht betroffen** — Trade-Journal
  ist außerhalb der Score-Berechnung. Knaller-Label ebenfalls.
- Migration alter Trades (ohne `max_setup_score` / `duration_days`):
  `renderTradeJournal` rendert `—` bei fehlendem Wert, kein Crash.
  Alte Trades ohne `entry_score_bucket`: Knaller-Klassifikation nutzt
  `entry_score`-Fallback; ohne beides → Bucket=null → Fallback-
  Schwellen.

---

## Score-Delta T-1 (Setup-Score, Phase 1)

Macht den Tagesvergleich des Setup-Scores direkt auf jeder Top-10-
und Watchlist-Drawer-Karte sichtbar — als kleine Span unter dem
Score-Wert. Design-Berater-Empfehlung 16.05.2026: prominent zeigen
wenn Setup-Score gegenüber gestern stark gestiegen oder gefallen ist;
Easy entscheidet ob „Squeeze in Ignition" oder „sterbend".

**Hybrid-Stille-Schwelle (verhindert Mini-Drift-Lärm):**

| |Δ| | Verhalten | CSS-Klasse |
|---|---|---|
| `< 2` | **nichts rendern** | (leerer String) |
| `2..5` (exklusiv) | dezent grau | `.sb-delta-mute` |
| `≥ 5` (positiv) | grün ▲ | `.sb-delta-up` |
| `≥ 5` (negativ) | rot ▼ | `.sb-delta-down` |
| `≥ 15` (zusätzlich) | bold | `.sb-delta-strong` Modifier |

**Quelle**: `_sparkline_view(s)["scores"]` = `s["sparkline_view"]` (raw
Setup-Scores aus `score_history.json`, chronologisch nach geparstem Datum,
gesetzt in `apply_score_smoothing` über `_sparkline_view_from_entries`; seit
09.11.2026 Anzeige, seit 11.11.2026 auch Backtest — vorher `s["sparkline"]`
mit Text-Sortierung, am Monatswechsel falsch, entfernt).
Letzte zwei Einträge: `[-2]` = Vortag, `[-1]` = heute. Bei < 2
Einträgen kein Delta.

**Helper `_score_delta_html(s)`** in `generate_report.py` direkt vor
`_score_block_inner_html`. Pure Funktion ohne Side-Effects. Liest aus
`_sparkline_view(s)` — kein Threading durch Aufrufer-Pfade nötig. Returnt
`""` bei Edge-Cases (fehlende Sparkline, invalid scores, < 2 Einträge,
|Δ| < 2).

**Wiring**: nur Setup-Row in `_score_block_inner_html` zeigt Delta.
Conviction/Monster/KI-Rows ohne Delta — sie haben **keine
persistierte History** heute. Folge-PR-Idee siehe „Pflege" unten.

**Tooltip-Format**:
```
title="Δ +7.0 ggü. letztem Daily-Run (15.05.2026, raw 50.0 → 57.0)"
aria-label="Delta +7.0"
```

**Phasen-Mismatch**: premarket-heute vs postclose-gestern liefert
strukturell verzerrte Deltas (RVOL-Drift im premarket-Run). Helper
zeigt das ohne Disclaimer an — die Normalisierung adressiert das
Problem in der Berechnung (PR-α/β/γ-Pipeline), nicht in der Anzeige.

### Pflege

- Schwellen-Anpassung (2/5/15): aktuell als JS-/Python-Literal in
  `_score_delta_html` zentralisiert. Bei Änderung sowohl Helper als
  auch CLAUDE.md-Tabelle oben synchron pflegen.
- **Folge-PR-Idee (Phase 2)**: Conviction/Monster/KI-Delta erfordern
  eigene History-Persistenz. Vorschlag: `conviction_history.json`,
  `monster_history.json`, `ki_history.json` analog
  `score_history.json` (Schema `{ticker: [[date, value], ...]}`,
  14-Tage-Cutoff). Helper `_score_delta_html` mehrfach instanziieren
  mit Score-Klasse-Parameter. Vor diesem PR Easy fragen ob Setup-
  Delta nützlich im Alltag.
- Score-Methodik-Sync-Regel: **nicht betroffen** — reines Display-
  Feature, keine Score-Berechnung berührt.

---

## Sparkline-Tooltips mit Driver-Historie

Jeder Sparkline-Punkt zeigt bei Hover (Desktop) bzw. Tap (Mobile)
einen Tooltip mit **Datum**, **Score-Punkten** und der **KI-Treiber-
Historie** für genau diesen Tag. Quelle ist die persistierte
``score_history.json`` — nicht nur der Live-Snapshot.

### Schema-Erweiterung `score_history.json`

Pro Eintrag ein optionales drittes Feld ``drivers`` (Array von
Strings, max 6 Einträge — überzählige werden bei der Persistierung
gestrippt):

```json
{
  "INDI": [
    ["2026-04-27", 82, ["RVOL 3.2×", "Volumen 4.1×", "SEC 8-K", "Reddit +47"]],
    ["2026-04-28", 75]
  ]
}
```

- **3-Tuple:** ``[date, score, drivers[]]`` für Tage mit KI-Agent-Snapshot.
- **2-Tuple:** ``[date, score]`` für Legacy-Einträge oder Tage ohne
  KI-Agent-Daten — Migration ist null-cost: ``_load_score_history``
  liefert ``drivers: []`` als Default.
- Dict-Format ``{"date":..., "score":..., "drivers":[...]}`` ist
  weiterhin akzeptiert (read-only-Kompatibilität).

### Datenfluss

| Komponente | Lesen | Schreiben |
|---|---|---|
| ``apply_agent_boost`` (generate_report.py) | ``agent_signals.json`` | setzt ``s["ki_signal_score"]`` + ``s["ki_signal_drivers"]`` (String ``"X + Y + Z"``) auf jedem Stock mit Signal-Eintrag |
| ``apply_score_smoothing`` | ``s["ki_signal_drivers"]`` | persistiert ``[date, score, drivers[]]`` in ``score_history.json``; re-write wenn Score **oder** Drivers sich seit letztem Run geändert haben (jeder Tick erzeugt frische Snapshots) |
| ``_save_score_history`` | history-Dict | 3-Tuple wenn drivers nicht leer, sonst 2-Tuple (Bytes-Optimierung) |
| Score-Verlauf (``s["sparkline_view"]``, ``apply_score_smoothing`` über ``_sparkline_view_from_entries``) | ``score_history`` | Liste ``drivers`` parallel zu ``scores`` und ``dates`` (gleiche Länge, JJJJ-MM-TT) |
| Frontend ``drawSparkline`` | ``data-drivers`` JSON-Attribut auf ``.spark-wrap`` | Tooltip-DOM bei Hit-Rect-Click/Hover |

### Frontend-UI

- **Hit-Areas:** unsichtbares ``<rect class="sp-hit">`` pro Punkt, Höhe
  = volle SVG-Höhe, Breite ``isMobile ? 28 : 22 px``. Erfüllt das
  ≥ 20 px-Touch-Target-Pattern auf Mobile, visueller Punkt bleibt 6 px
  Radius. Trägt JSON-Drivers + Score + Datum als data-Attribute.
- **Tooltip ``.spark-tip``:** sticky positioniert, oberhalb des
  getriggerten Punkts, horizontal zentriert + auf Sparkline-Breite
  geclamped. Inhalt: Header (Datum links, Score rechts farbcodiert
  gleich wie der Punkt), darunter ``<ul>`` mit max 4 Drivers oder
  „Keine KI-Treiber für diesen Tag" wenn Liste leer.
- **Schließen:** Tap außerhalb der ``.spark-wrap`` ODER Esc-Taste.
  Listener pro wrap einmal angebunden via ``wrap._sparkTipBound``-Flag,
  damit mehrere Sparklines auf der Seite unabhängig sind.
- **Kein KI-Live-Sync mehr (seit 09.11.2026):** ``drawSparkline`` ersetzt
  oder ergänzt den rechten Punkt NICHT mehr mit dem KI-Agent-Score (war eine
  fremde Kennzahl in der Setup-Kurve). Die Kurve zeigt nur gespeicherte
  Setup-Rohwerte; Punktfarbe = Karten-Ampel ``_tri_score_color``
  (``_TRI_SCORE_*``, ≥ 60 grün · ≥ 30 orange · sonst rot), nicht ``KI_DOT_*``.
- **Chronologisch + ISO, EINE Quelle (09.11. / 11.11.2026):** Feld
  ``s["sparkline_view"]``, gesetzt in ``apply_score_smoothing`` über
  ``_sparkline_view_from_entries`` (7 jüngste Tage nach geparstem Datum,
  JJJJ-MM-TT, deterministisch). Es lesen: Anzeige (``_sparkline_view(s)``,
  Karte v1/v2, Δ T-1, Trend; ``WL_HIST``/``WL_SCORES`` über denselben Helfer)
  UND ``backtest_history._build_backtest_extension`` (``score_delta_t1``,
  ``_raw``, Entry-Score-Schatten). Der frühere text-sortierte Payload
  ``s["sparkline"]`` (+ ``watchlist_cards[t].sparkline``) ist entfernt —
  nirgends eine Reihenfolge aus Datums-Text ableiten. Gespeicherte Alt-Werte
  bleiben, wie sie sind (open_item ``backtest-score-delta-t1-textsortierung``).
  Untertitel der Kurve: „Setup-Score-Rohwert“ (der letzte Punkt ist der
  Rohwert, nicht der geglättete Karten-Score). JS parst Daten ohne
  String-Date-Parsing (``new Date(y, m-1, d, 12)``, Safari-sicher).

### Pflege

- Bei jeder Schema-Änderung in ``score_history`` (z. B. neues Feld
  ``conf``): gleichzeitig ``_load_score_history``-Normalize,
  ``_save_score_history``-Compact-Pfad, ``apply_score_smoothing``-
  Persist und den Score-Verlauf-Helfer (``_sparkline_view_from_entries``)
  anpassen.
- Score-Methodik-Sync ist **nicht betroffen** — Tooltips zeigen nur,
  was der KI-Agent als Drivers berichtet, nicht die Sub-Score-Komponenten.

---

## Master-Passwort-Token-Encryption (Phase 3)

GitHub-PAT liegt nicht mehr im Klartext in `localStorage`. Stattdessen
wird er mit einem User-Master-Passwort AES-GCM-verschlüsselt gespeichert;
der entschlüsselte Token lebt nur in `sessionStorage` während der Tab-
Session und ist mit Tab/Browser-Close weg.

### Storage-Keys

| Key | Storage | Inhalt |
|---|---|---|
| `ghpat_squeeze_encrypted` (`TOK_ENC_KEY`) | localStorage | JSON-Blob `{v, salt, iv, ct}` (alle Base64) |
| `ghpat_squeeze` (`TOK_KEY`) | **sessionStorage** | Klartext-Token, nur während Session |
| `ghpat_squeeze` (`TOK_LEGACY_KEY`) | localStorage | Alter Klartext-Slot vor Phase 3 — wird beim Cold-Start als Migrations-Quelle erkannt und nach Verschlüsselung gelöscht |

`TOK_KEY` und `TOK_LEGACY_KEY` haben denselben String-Wert (`'ghpat_squeeze'`),
liegen aber in unterschiedlichen Storages — `getToken()` liest immer aus
sessionStorage; localStorage-Slot ist nur für Migrations-Detection.

### Krypto-Parameter

- **PBKDF2** mit SHA-256, **600 000 Iterationen**, 16-Byte Salt → 256-Bit-Key.
- **AES-GCM** mit 12-Byte IV, 256-Bit-Key (Auth-Tag inklusive im Ciphertext).
- Salt + IV werden **pro Verschlüsselung neu generiert** (`crypto.getRandomValues`)
  und mit dem Ciphertext zusammen im Blob persistiert.
- Schema-Version `v: 1` im Blob — bei späteren Krypto-Upgrades Pfad für
  Re-Encrypt vorhanden.

### User-Flow / Modale

| Modal | Trigger | Aktion |
|---|---|---|
| **Setup** (`#tok-modal-setup`) | Erst-Setup ohne Token; Settings-Panel `saveGhToken` | Token + Master-Passwort + Bestätigung → Verschlüsseln + `localStorage[TOK_ENC_KEY]` + Session-Token setzen |
| **Unlock** (`#tok-modal-unlock`) | Action benötigt Token + Session leer + Encrypted-Blob da | Master-Passwort → Entschlüsseln → Session-Token setzen → pending Callback ausführen |
| **Migrate** (`#tok-modal-migrate`) | Cold-Start mit Klartext-Token + ohne Encrypted-Blob | Master-Passwort + Bestätigung → Klartext aus localStorage verschlüsseln + Klartext-Slot löschen |

### Orchestrator: `_ensureToken(callback)`

Aufrufer (z. B. `triggerWorkflow`, `triggerKiAgent`) rufen
`_ensureToken(token => doSomething(token))`. Logik:
1. `getToken()` liefert nicht-leer → callback sofort.
2. Sonst Encrypted-Blob vorhanden → Unlock-Modal.
3. Sonst Legacy-Klartext-Token → Migrate-Modal.
4. Sonst Setup-Modal.

`gistLoad` / `gistSave` / `wlLoad` / `wlSave` nutzen das gleiche Pattern
nicht aktiv — sie lesen `getToken()` direkt; bei leerer Session geben sie
silently auf (existierendes Verhalten). Der User wird via Recalculate-/
KI-Agent-/Setup-Aktion zum Unlock geführt.

### Reset-Pfad

- Unlock-Modal-Link **„Token neu eingeben"** (nach 3 Fehlversuchen prominent
  hervorgehoben) → `_clearAllTokens()` → Setup-Modal.
- Settings-Panel-Link **„Token löschen"** → `_clearAllTokens()`.
- `_clearAllTokens()` räumt `localStorage[TOK_ENC_KEY]` + `localStorage[TOK_LEGACY_KEY]`
  + `sessionStorage[TOK_KEY]`.

### 401/403-Handler im Workflow-Dispatch (seit 12.05.2026 mit Soft-Reset)

GitHub-API liefert auch bei gültigem Token gelegentlich 401/403 zurück
(rate-limit, IP-Wechsel, transient — am iPhone besonders häufig wegen
mobiler IPs). Frühere Logik rief sofort `_clearAllTokens()` → User
musste Token + Master-Passwort neu eingeben. Neue Logik:

| Counter-Stand | Aktion bei 401/403 |
|---:|---|
| 1, 2 | `_onTokenAuthFail` → **nur** Session+Memory löschen (Soft-Reset). Encrypted Blob bleibt. Nächste Action öffnet Unlock-Modal (nur Master-Passwort, kein Token-Reentry). |
| 3 (`TOKEN_AUTH_FAIL_HARD_THRESHOLD`) | `_clearAllTokens()` (Hard-Reset). Token ist tatsächlich revoked, nicht transient. User landet im Setup-Modal. |

`_resetTokenAuthFailCount()` wird auf **jeden** erfolgreichen Dispatch
(HTTP 204) aufgerufen — der Counter wird nicht durch eine alte 401/403-
Folge belastet. Counter lebt im `_inMemoryToken`-Scope (Tab-scoped) —
bei Tab-Schließen resettet die Sequenz, bewusst akzeptiert (neuer Tab
= neuer Versuch).

### Keep-Alive-Touch (F5, seit 12.05.2026)

`getToken()` schreibt bei jedem erfolgreichen Token-Read einen
`_tok_keepalive`-Timestamp in `localStorage`. Spekulatives Anti-ITP-
Workaround: Apples 7-Tage-Inaktivitäts-Cleanup soll laut Doku durch
jeden Storage-Write zurückgesetzt werden. Defensiv try/catch — bei
iOS-Storage-Errors lautlos schlucken. Write läuft nur wenn `tok`
nicht leer ist (sonst würde der Counter ohne User-Action resetten).

### iCloud-Schlüsselbund-Integration (F2, seit 12.05.2026)

Token-Modale (Setup / Unlock / Migrate) sind in `<form
onsubmit="return false">`-Wrapper gepackt. Safari + iCloud-Schlüsselbund
erkennen Credential-Felder nur in `<form>`. Submit-Buttons sind
`type="submit"`, Cancel/Skip sind `type="button"`. Jeder Form enthält
einen hidden `<input autocomplete="username" value="squeeze-report-master">`
— Safari verlangt eine Account-Identität, sonst keine Speicher-Bubble.
Master-Passwort-Felder haben `autocomplete="current-password"` (Unlock)
bzw. `autocomplete="new-password"` (Setup, Migrate). Beim nächsten
Unlock-Modal bietet iOS Safari den im Schlüsselbund gespeicherten Wert
automatisch zum Ausfüllen an.

### Pflege

- Bei Änderung der Krypto-Parameter (`_TOK_PBKDF2_ITER` / `_TOK_KEY_BITS` /
  `_TOK_SALT_LEN` / `_TOK_IV_LEN`): Schema-Version `v` in `_encryptToken`
  hochzählen + Migrationspfad in `_decryptToken` ergänzen, sonst werden
  alte Blobs unentschlüsselbar.
- `getToken()` ist der **einzige** Lese-Pfad. Bei Refactor weitere
  `localStorage.getItem(TOK_KEY)`-Aufrufe vermeiden — das Linter-Pattern
  `grep -n 'localStorage.getItem(TOK_KEY)' generate_report.py` sollte
  außerhalb der `_getLegacyPlaintextToken`-Helper leer bleiben.
- Score-Methodik-Sync ist **nicht betroffen** — reines Frontend-Security-
  Feature, keine Score- oder Filter-Logik berührt.

### Gist-Action-Token-Routing (PR-Folge zu #149)

Vier User-Aktionen, die über den privaten Gist persistieren, sind als
„Action-Pfade" durch ``_ensureToken`` gewrappt — bei leerer Session +
Encrypted-Blob öffnet sich das Unlock-Modal, nach Master-Passwort-
Submit läuft der Callback weiter. Vorher liefen sie mit passivem
``getToken()``-Check ins Leere (Toast ohne Modal-Routing oder komplett
silent skip).

| Funktion | User-Action | Vorher (silent/irreführend) | Jetzt |
|---|---|---|---|
| ``wlSubmitPosition`` | Position eröffnen | Toast „Token-Scope prüfen" obwohl Session-Verlust | Unlock-Modal |
| ``wlSubmitClose`` | Position schließen + Trade-Journal | Toast „Token-Scope prüfen" | Unlock-Modal |
| ``wlAddManual`` | Watchlist-Ticker hinzufügen | Silent skip im Gist-Sync, lokal sichtbar aber kein Cross-Device-Sync | Unlock-Modal |
| ``wlRemoveFromExpanded`` | Drawer-Footer „Aus Watchlist entfernen" | Repo-Datei wird gelöscht, **Position bleibt im Gist** (Geister-Position für ``process_exit_signals``) | Unlock-Modal — beide Pfade konsistent |

**Display-Pfad** für Trade-Journal: ``renderTradeJournal`` bekommt
analog ``buildPositionPanel`` (PR #149) drei Token-Zustände — bei
Session-Verlust + Blob da rendert eine Locked-Box mit „Token entsperren"-
Button (Helper ``_unlockFromTradeJournal``). Ohne diesen Fix sah der
User eine leere Statistik und schloss fälschlich „keine Trades"
statt „Daten verschlüsselt".

**``gistLoad``/``gistSave`` selbst bleiben unverändert** —
defensive catch-net (innerer ``if (!token) return null``-Skip), aber
nicht mehr der primäre Pfad für Action-getriebenes UI-Feedback.

**Generische CSS-Klasse** ``.gist-locked-box`` in ``head.jinja`` —
selbe visuelle Sprache wie ``.position-panel-locked``, eigenes
Padding/Margin für ``info-box``-Slot des Trade-Journal-Sections.
Zukünftige Display-Pfade mit Gist-Abhängigkeit können dieselbe Klasse
nutzen.

**DOMContentLoaded-Preload** (``gistLoad().catch(...)``) bleibt
silent — passiv, kein User-Action, kein Modal-Spawn beim Page-Load.

---

## RVOL-Normalisierung (Phase 1 — Helper + Feature-Flag, OFF by default)

Behebt die premarket→postclose-Score-Drift, die in der Score-Inflation-
Empirik 16.05.2026 dokumentiert wurde:

- Mean Drift: +3.87 Pkt
- Median: +1.42 Pkt
- Spitzen: +40.2 Pkt (DMRC 13.05.2026, RVOL 0.4 → 2.4)
- Ursache zu >95 %: 20d-RVOL ist im premarket-Run strukturell unter-
  skaliert (today_vol kumuliert intraday, 20d-Nenner fix).

### 3-PR-Plan

| PR | Scope | Status |
|---|---|---|
| **PR-α** (#166) | Helper `_normalize_rvol` + Konstanten + Feature-Flag, **`RVOL_NORMALIZATION_ENABLED = False`**. Kein Verhaltens-Drift im Default. | aktiv |
| **PR-β** (diese PR) | `score_inflation_log.jsonl` Schema v2: zusätzliches Feld `drivers_raw.rel_volume_normalized` mit hypothetischem Wert (`force_enabled=True`). 14 Tage parallele Datensammlung. | aktiv |
| PR-γ | Aktivierung (`ENABLED = True`) nach Daten-Validierung + ggf. Re-Kalibrierung von `PREMARKET_RVOL_SCALER` (heute 0.10 als Daumenwert). | offen |

### score_inflation_log Schema-Version-Geschichte

| Version | Marker | Zeitraum | Felder zusätzlich zu Vorgänger |
|---|---|---|---|
| **v1** | `schema_v` **fehlt** | 12.05.–16.05.2026 | Original-Format (run_ts, run_phase, ticker, sub_scores, drivers_raw, trading_session_phase) |
| **v2** | `schema_v: 2` | ab 16.05.2026 | `drivers_raw.rel_volume_normalized` (float \| None) |

**Reader-Vertrag:** Diagnose-Tools / Auswertungs-Skripte lesen
`entry.get("schema_v", 1)` — Bestands-Einträge ohne Marker werden
implizit als v1 erkannt. Bei `v >= 2` ist `drivers_raw.rel_volume_normalized`
verfügbar, bei v1 nicht (kein Crash, defensiv via `.get()`).

**Auswertungs-Hinweis (PR-γ-Vorbereitung):** Für die Skalierer-
Re-Kalibrierung pro Ticker den Quotienten
`rel_volume_normalized / rel_volume` über 14 d sammeln — das ist
der effektive Phase-Multiplikator. Bei `run_phase=postclose` ist der
Quotient ≈ 1.0 (kein Effekt). Bei `run_phase=premarket` zeigt er
die Skalierungs-Wirkung; Median-pro-Ticker als ground truth statt
des Daumenwerts 0.10.

### Helper-Signatur-Erweiterung (`force_enabled`)

```python
_normalize_rvol(raw_vol, avg_20d, *, run_phase=None, now_utc=None, force_enabled=False)
```

`force_enabled=True` aktiviert die Normalisierungs-Logik unabhängig
vom globalen `RVOL_NORMALIZATION_ENABLED`-Flag. **Genutzt
ausschließlich vom score_inflation_log-Writer** (Callable-Injection
via `record_top10_inflation(..., normalize_rvol_fn=_normalize_rvol)`).
Andere Konsumenten (3 Call-Sites in `_hist_stats` / `get_yfinance_data`)
lassen den Default `False` — Verhalten unverändert solange
`RVOL_NORMALIZATION_ENABLED=False`.

### Helper-Vertrag (`generate_report.py:_normalize_rvol`)

```python
_normalize_rvol(raw_vol, avg_20d, *, run_phase=None, now_utc=None) -> float
```

Hinweis (02.11.2026): die UTC-Grenzen 13:30/20:00 in dieser Tabelle sind nur die
**Sommerzeit-Projektion** (im Winter 14:30/21:00 UTC). Umstellung von
`_normalize_rvol` auf US-Ostküstenzeit offen (geschützte Funktion, Flag aus,
`open_items` `us-boersenzeiten-fest-utc`).

| ENABLED | Pfad | Resultat |
|---|---|---|
| `False` (Default) | jeder | `raw_vol / avg_20d` (Status quo) |
| `True`, `run_phase == "postclose"` | Workflow-Override | `raw_vol / avg_20d` (EOD-Wahrheit) |
| `True`, UTC < 13:30 | premarket | `raw_vol / (avg_20d × PREMARKET_RVOL_SCALER)` |
| `True`, 13:30 ≤ UTC < 20:00 | intraday | `raw_vol / (avg_20d × max(hours_elapsed / 6.5, INTRADAY_RVOL_MIN_FRAC))` |
| `True`, UTC ≥ 20:00 | postclose-Wallclock | `raw_vol / avg_20d` |

Edge-Cases: `raw_vol` None/≤0 → 0.0 · `avg_20d` None/≤0 → 0.0 ·
`now_utc` None → `datetime.now(timezone.utc)`.

### Konstanten (config.py)

| Konstante | Default | Zweck |
|---|---|---|
| `RVOL_NORMALIZATION_ENABLED` | `False` | Master-Switch. Default OFF — Aktivierung nur via PR-γ. |
| `PREMARKET_RVOL_SCALER` | `0.10` | Premarket-Volumen typisch ~10 % des Tagesvolumens. Daumenwert. |
| `INTRADAY_RVOL_MIN_FRAC` | `0.10` | Floor gegen Division-Explosion in ersten Minuten nach US-Open. |

### Call-Sites (3 Stellen in `generate_report.py`)

1. `get_yfinance_data` (Singleton-Fallback-Pfad)
2. `_hist_stats` (Batch-Hauptpfad)
3. `_hist_stats` (Singleton-Fallback innerhalb _hist_stats)

Alle drei nutzen `_normalize_rvol(cur_vol, avg_vol_20)` ohne explizite
`run_phase`/`now_utc`-Argumente — der Helper hat sichere Defaults
(`datetime.now(timezone.utc)`) für den ENABLED=True-Pfad.

### Außerhalb des Scope von PR-α

- **ki_agent.py** ist von der Normalisierung **nicht betroffen**.
  `rvol_4d` bleibt der Anomaly-Trigger-Basis-Wert (Disambiguation aus
  PR #165). `rvol_20d` wird in `agent_signals.json` weiterhin
  **unnormalisiert** geloggt — das ist der Rohwert, der in PR-β als
  Empirik-Datenbasis dient.
- **Earliness-V2 Late-Runner-Pfad** liest weiterhin unnormalisiertes
  `rel_volume` aus dem Stock-Dict. Bei Aktivierung in PR-γ muss der
  Pfad explizit auf `rel_volume_raw` umgestellt werden (siehe
  Diagnose-Bericht Schritt 2 F-3).
- **Backtest-History** behält den heutigen Schreib-Pfad (`rvol`-Feld =
  unnormalisiert via `_normalize_rvol(..., ENABLED=False)`).
  Bei PR-γ-Aktivierung wäre eine retroaktive Normalisierung **nicht**
  möglich — Backtest-Auswertungen bleiben pre-cutover-kompatibel.

### Pflege

- **`PREMARKET_RVOL_SCALER`-Re-Kalibrierung** in PR-γ: aus
  `rvol_20d`-Verteilung in `agent_signals.json` über 14 d ableiten;
  Median-Faktor zwischen frühen (06:17 UTC) und späten (21:37 UTC)
  Ticks pro Ticker als ground truth.
- **Markt-Phase-Grenzen** (`_US_OPEN_MIN_UTC = 810`,
  `_US_CLOSE_MIN_UTC = 1200`) sind hartkodiert im Helper — das ist nur die
  **Sommerzeit-Projektion** (13:30/20:00 UTC). `resolve_run_phase` und das
  Frontend rechnen seit 02.11.2026 in US-Ostküstenzeit
  (`trading_date.us_session_state`, siehe Zwei-Run-Architektur). Weil
  `_normalize_rvol` eine geschützte Funktion ist und das Flag aus ist,
  bleibt die Umstellung hier ein eigener Schritt mit Easy-Freigabe
  (`open_items` `us-boersenzeiten-fest-utc`) — **vor** einer Aktivierung
  (PR-γ) zwingend nachziehen.
- **Helper-Signatur** ist `*-keyword-only` für `run_phase`/`now_utc`
  — zukünftige Erweiterung (z. B. `ticker`-spezifischer Skalierer)
  kann via Keyword angehängt werden ohne Call-Site-Drift.

---

## RVOL-Definitionen (zwei parallele Formeln, bewusst)

Es existieren zwei RVOL-Berechnungen im Codebase, die unterschiedliche
Fragen beantworten. Eine Vereinheitlichung würde Information vernichten
(Empirik 16.05.2026: 20d/4d-Faktor schwankt zwischen 0.29 und 1.56 je
nach Ticker-Profil — kein linearer Zusammenhang).

| Größe | Ort | Formel | Frage |
|---|---|---|---|
| **`rvol_4d`** (ki_agent) | `ki_agent.py:fetch_yfinance` | `today_vol / mean(letzte 4 Vortage)` | „Hat sich Volumen in den letzten Tagen plötzlich verändert?" — kurzfristiger Trend-Bruch |
| **`rel_volume`** (generate_report, = 20d-Basis) | `generate_report.py:_hist_stats` | `today_vol / mean(letzte 20 Vortage)` | „Ist Volumen heute über üblicher Langzeit-Baseline?" — absolute Anomalie |

### Konsumenten

| Pfad | Liest | Warum |
|---|---|---|
| KI-Agent Score-Komponenten (`TRIGGER_RVOL_2X/4X`, `RVOL_HIGH/EXTREME_THRESHOLD`, `RVOL_VELOCITY_*`, `COMBO_RVOL_MIN`) | `rvol_4d` | Schwellen sind seit Monaten auf 4d-Basis kalibriert; Push-Volumen-stabil |
| KI-Agent Anomaly-Trigger (`ANOMALY_RVOL_TODAY/VS_YESTERDAY`, `ANOMALY_GAP_RVOL`) | `rvol_4d` | Erkennt kurzfristige Trend-Brüche |
| Daily-Run `score()` / `_compute_sub_scores()` Timing-Komponente | `rel_volume` (20d) | Setup-Score misst Baseline-Anomalie |
| Daily-Run `_earliness_pts_v2` Late-Runner-Penalty | `rel_volume` (20d) | „über 5× Langzeit-Schnitt" ist die belastbare Definition |
| Backtest-History `rvol` | `rel_volume` (20d) | Historisch konsistent mit Setup-Score |

### agent_signals.json-Schema (seit 16.05.2026)

```json
{
  "signals": {
    "TICKER": {
      "rvol_4d":  2.3,       // Trigger-Basis (war früher: "rvol")
      "rvol_20d": 1.8,       // additiv, für Empirik/Vergleich (kann None sein)
      ...
    }
  }
}
```

`rvol_4d` ersetzt den früheren Key `rvol`. Frontend-Reader (drei Stellen
in `generate_report.py`: Insights-Chip, Statuszeile, Drawer-RVOL-Zeile)
lesen bevorzugt `rvol_4d` mit Fallback auf `rvol` — backward-kompatibel
für genau einen ki_agent-Tick nach dem Cutover. `rvol_20d` ist
**rein logging**, kein Trigger-Pfad.

### Pflege

- Anomaly-Schwellen-Recalibration bei 4d→20d-Wechsel würde **systematisch
  pro-Ticker driften** (Empirik n=10: Min 0.29×, Max 1.56×) — ein
  pauschaler Multiplikator ist nicht möglich. Falls künftig
  Vereinheitlichung gewünscht: 14 d empirische Datensammlung über
  `rvol_20d`-Logging, dann ticker-spezifische Recalibration.
- Score-Inflation-Empirik (PR-α/β/γ-Pipeline, 16.05.2026) adressiert
  ausschließlich **20d-RVOL-Drift im premarket-Run** — nicht 4d-RVOL
  in ki_agent.
- Bei Schema-Erweiterung am `signal`-Dict in `_process_ticker`-Output:
  CLAUDE.md-Schema-Block oben synchron halten.

---

## Anomalie-Push-System

Der KI-Agent feuert ntfy-Pushes **nicht mehr per Monster≥70-Schwelle**,
sondern bei einer von sechs **Anomalien**. Begründung: User checkt die
Top-10 ohnehin manuell — Push ist für Ereignisse, die sonst übersehen
würden. Jeder Trigger-Typ hat einen eigenen Cooldown via Key-Prefix
``anomaly_<trigger>_<ticker>`` in `agent_state.json`.

| Trigger | Bedingung (alle Konstanten in `config.py`) | Severity |
|---|---|---|
| `rvol_explosion`  | RVOL ≥ `ANOMALY_RVOL_TODAY` (5.0) **und** RVOL ≥ `ANOMALY_RVOL_VS_YESTERDAY` × Vortag (2.0×) | medium |
| `uoa_extreme`     | Call-Vol/OI ATM ≥ `ANOMALY_UOA_VOL_OI` (10.0) | medium |
| `score_jump`      | Setup heute − gestern (raw aus `score_history`) ≥ `ANOMALY_SCORE_JUMP` (15) | medium |
| `gap_combo`       | gap_pct ≥ `ANOMALY_GAP_PCT` (5 %) **und** state==`strong_hold` **und** RVOL ≥ `ANOMALY_GAP_RVOL` (3.0) | medium |
| `perfect_storm`   | active_triggers ≥ `ANOMALY_PERFECT_STORM_TRIGGERS` (4/4) | high |
| `conviction_high` | `conviction_score ≥ ANOMALY_CONVICTION_HIGH_THRESHOLD` (75) **und** prev-Tick < Schwelle (Threshold-Crossing — Sustained-High feuert NICHT). prev wird in `agent_state["prev_conviction_scores"]` persistiert | high |
| `edgar_filing`    | SC 13D (immer) oder SC 13G (nur `EDGAR_ACTIVIST_FILERS`) in den letzten `EDGAR_LOOKBACK_HOURS` (6 h) | medium |

**Severity-Tiering (Stand 10.05.2026):**

| Severity | Bedeutung | Trigger |
|---|---|---|
| **high** | **Aktions-Signal** — direkter Hinweis, jetzt einsteigen oder hingucken. ntfy-Priority maximal, prominenter Ton. | `conviction_high`, `perfect_storm` |
| **medium** | **Beobachtungs-Signal** — etwas bewegt sich, aber noch keine klare Aktions-Empfehlung. ntfy-Priority normal, dezentere Anzeige. | `rvol_explosion`, `uoa_extreme`, `score_jump`, `gap_combo`, `edgar_filing` |

Die Severity wird vom `_send_anomaly_ntfy`-Sender unverändert
durchgereicht (kein Mapping auf ntfy-Priority-Levels im Code derzeit);
sie landet im `push_history`-Eintrag (`kind="anomaly"`, `severity=…`)
und kann von Frontend / Daily-Summary später für Sortierung oder
Filterung genutzt werden.

Cooldown: `ANOMALY_COOLDOWN_HOURS = 6` pro **(Ticker × Trigger-Typ)**.
Mehrere Anomalien gleichen Tickers in einem Run sind möglich.
Earnings-Sofort-Alert hat Vorrang vor Anomalien (kein Doppel-Push).

### Conviction-Gating

Anomaly-Pushes (alle außer `conviction_high` selbst) werden nur an
ntfy gesendet, wenn der Ticker mindestens
`ANOMALY_CONVICTION_MIN_THRESHOLD` (seit 12.05.2026: **75**, vorher 50)
Conviction hat. Damit gehen nur noch „Aktions-Substrate" raus — der
User bekommt keine Pushes mehr für strukturell hohe Monster/Setup-
Scores ohne Earliness/Regime-Rückendeckung. `conviction_high` (≥ 75)
selbst ist ungefiltert (Aktions-Push).

**Coverage (12.05.2026):** Gating greift auf **ALLE** Anomaly-Trigger
— einzige Ausnahme ist `conviction_high`, das selbst der Aktions-Push
ist.

**`monster_backup` ENTFERNT (13.07.2026):** Der Trigger war früher die
lauteste Push-Klasse (51 % aller Pushes, dominiert von NVAX/GRPN), wurde
12.05. mit-gegated und ist seit 13.07. **komplett entfernt** —
`monster_score` ist unvalidiert (30.06. AUC 0.76→0.51 kollabiert) und
darf kein Aktions-Push mehr sein. Berechnung/Persistenz/Anzeige
(neutral als heuristisch markiert) bleiben; nur der Push ist raus.

**Beziehung zur `ANOMALY_CONVICTION_HIGH_THRESHOLD`-Konstante** (auch
75): Beide bleiben semantisch getrennt:

- `HIGH_THRESHOLD = 75` triggert den `conviction_high`-Aktions-Push
  selbst beim Threshold-Crossing (Setup von < 75 auf ≥ 75).
- `MIN_THRESHOLD = 75` ist das Gating für **alle anderen** Anomaly-
  Trigger (score_jump, rvol_explosion, …).

Bei künftigen Re-Kalibrierungen können beide unabhängig angepasst
werden. Numerisch deckungsgleich aktuell, aber konzeptionell zwei
unterschiedliche Schwellen — kein Konstanten-Merge.

Gating-Reihenfolge im Consumer-Loop:
`vix_pause → cooldown → silence_filter → conviction_gate → push`.

`push_history` wird **immer** geschrieben, auch bei unterdrücktem
Push — mit `suppressed=True` und
`suppress_reason="conviction_below_threshold"`. UI zeigt unterdrückte
Einträge dezent (Strike-Through-Body, ⊘-Marker, gestrichelter Rand).
Ticker ohne Conviction-Score (z. B. nicht in heutigen
`conviction_scores`) pushen konservativ ungefiltert — kein
Filter-Effekt durch fehlende Daten.

### Earnings-Sofort-Alert Per-Event-Dedup (seit 12.05.2026)

Cooldown-Key trägt das **Earnings-Datum**, nicht nur den Ticker:
``earnings_immediate_{ticker}_{DD.MM.YYYY}`` in
``agent_state.json["cooldowns"]``. Cooldown-Dauer
`EARNINGS_IMMEDIATE_COOLDOWN_HOURS` (Default 24h). Vorher nutzte der
Pfad den generischen `is_on_cooldown(ticker)` mit
`ALERT_COOLDOWN_HOURS=2` → derselbe Earnings-Event konnte alle 2h neu
feuern (Bug-Symptom: DMRC 3× Push innerhalb 6h für dasselbe Event am
11./12.05.2026).

Per-Event-Cooldown wird gesetzt sobald der ntfy-Push erfolgreich
abging — nicht erst nach erfolgreichem E-Mail-Versand. Der alte
per-ticker `set_cooldown(ticker)` (für die SMTP-Pipeline) bleibt
zusätzlich aktiv, ist aber nicht mehr die kanonische Dedup-Quelle.
Bei fehlendem ``earnings_date_str`` (Edge-Case: yfinance liefert
das Datum nicht) wird der Push komplett übersprungen — defensiv, weil
ohne Datum kein Dedup-Key bildbar ist.

### push_history-Schema-Erweiterung `conviction_score` (seit 12.05.2026)

Neues optionales Feld in jedem `push_history`-Eintrag. Anomaly- und
Earnings-Pushes schreiben den Conviction-Score zum Push-Zeitpunkt mit
hinein; Exit-Pushes (exit_p1/exit_p2) lassen das Feld auf `None`
(Conviction misst Setup-Substrat, nicht Exit-Druck). Backward-
kompatibel: alte Einträge ohne das Feld bleiben lesbar, Reader sehen
`None`. Single-Source-of-Truth: `push_history.py:_record_push` —
Schema-Änderungen nur dort.

### VIX-Gating

Bei hohem VIX (Krise/Panik) sind Squeeze-Setups oft Bull-Traps —
Pushes werden gating-abhängig **pausiert** oder **gewarnt**:

| VIX-Bereich | Verhalten |
|---|---|
| `> ANOMALY_VIX_PAUSE_THRESHOLD` (35.0) | **alle** Anomalie-Pushes geskippt, Log-Zeile „Anomaly-Pushes pausiert" |
| `> ANOMALY_VIX_WARN_THRESHOLD` (25.0) und ≤ 35 | Pushes laufen, Message-Präfix `⚠️ VIX X.X \|` |
| ≤ 25.0 oder `None` | unverändert |

VIX wird einmal pro KI-Agent-Run via `_fetch_vix_current()` (yfinance
`^VIX`) geholt und in der Modul-Variable `_VIX_CURRENT` zwischengelegt.
`save_signals()` persistiert den Wert als `vix_current` in
`app_data.json` — nur wenn der Fetch erfolgreich war (None würde
sonst den vorigen Wert via `**existing` nicht überschreiben).

**Earnings-Sofort-Alerts werden nicht gegated** — Time-Critical-Pfad,
muss in jeder Marktphase durchkommen.

### SEC EDGAR 13D/13G-Trigger (`edgar_filing`)

Hybrid-Filter über die letzten `EDGAR_LOOKBACK_HOURS` (6 h):

| Filing-Typ | Push-Logik |
|---|---|
| `SC 13D` / `SC 13D/A` | **immer** pushen (aktive Stake-Erklärung — squeeze-relevant unabhängig vom Filer) |
| `SC 13G` / `SC 13G/A` | nur wenn Filer-Name (case-insensitive Substring) eines der `EDGAR_ACTIVIST_FILERS` enthält |

- **Datenquelle:** `EDGAR_RSS_URL` (Atom-Feed, `?action=getcurrent&type=SC+13`).
  Keine Auth nötig, aber SEC verlangt `User-Agent` mit Kontakt-E-Mail.
- **`EDGAR_USER_AGENT` ist GitHub-Secret** (analog zu `POSITIONS_JSON`,
  `NTFY_TOPIC`) — niemals als Klartext im Repo. Konfiguration:
  Repo Settings → Secrets and variables → Actions → New repository
  secret → `EDGAR_USER_AGENT`, Format: `"Name email@domain"`. Beide
  Workflows (`daily-squeeze-report.yml`, `ki_agent.yml`) injizieren das
  Secret als Env-Variable in den Python-Run. `fetch_edgar_filings()`
  liest zur Laufzeit via `os.environ.get("EDGAR_USER_AGENT", default)`.
  Default-Fallback (`Squeeze Report contact@example.com`) funktioniert
  für Tests/Forks, **SEC blockt aber bei produktiven Aufrufen ohne
  korrekten Kontakt-Header**.
- **Cooldown:** `EDGAR_COOLDOWN_HOURS = 24` pro **(Ticker × Filing-Typ)**.
  13D und 13G für denselben Ticker können beide pushen (verschiedene
  Cooldown-Keys), Amendments innerhalb 24 h für denselben Typ
  unterdrückt.
- **Aktivist-Liste pflegen:** `EDGAR_ACTIVIST_FILERS` in `config.py` ist
  Liste mit Substring-Mustern. Erweitern bei neuem Smart-Money-Filer
  (z. B. ein bisher unbekannter Hedge-Fund mit aggressivem Track Record).
- **Fail-soft:** SEC down / 403 / Parse-Fehler / fehlende
  Ticker-Mapping → `fetch_edgar_filings` returnt leere Liste, kein
  EDGAR-Push, andere Anomalie-Trigger laufen unverändert weiter.

Implementierung in `ki_agent.py`:
- `fetch_edgar_filings(top10) → list[dict]` — pure-Funktion, niemals raise.
- `detect_anomalies(...)` akzeptiert `edgar_filings`-Kwarg; pro-Ticker-Anomaly
  setzt `cooldown_key` und `cooldown_hours` selbst (überschreibt
  `ANOMALY_COOLDOWN_HOURS`).

### Datenpfad

- **`uoa_atm_ratio`** und `uoa_cp_ratio` werden in `fetch_uoa_signal()`
  zusätzlich zum Score berechnet und in `agent_signals.signals[ticker]`
  persistiert. `detect_anomalies()` liest direkt — keine String-Parses.
- **`gap_states`** in `app_data.json` (`{ticker: {pct, state}}`) wird vom
  Daily-Report via `_gap_hold_pts()` für jeden Top-10-Ticker geschrieben.
  `save_signals()` (Read-Modify-Write, `**existing`-Spread) preserviert
  das Feld zwischen ki_agent-Ticks.
- **Score-Sprung**: vergleicht `setup_today` (smoothed, aus `setup_scores`)
  gegen den vorletzten Eintrag in `score_history` (raw). Asymmetrisch
  bewusst — der heutige geglättete Wert ist genau das, was die Kachel
  zeigt; gestrige Vergleichsbasis ist der raw Vortags-Run-Score.

### Deprecated

- `ALERT_THRESHOLD_STRONG = 70` ist **kein** Push-Trigger mehr. Konstante
  bleibt für E-Mail-Subject-Logik (`⚡⚡` vs `⚡`-Prefix) erhalten.
- Frühere „Monster ≥ 70 → Push"-Logik in `ki_agent.main()` ist entfernt.
- `ANOMALY_MONSTER_BACKUP = 90` ist seit 13.07.2026 **kein** Push-Trigger
  mehr (`monster_backup` komplett entfernt — monster_score unvalidiert).
  Konstante bleibt als Backward-Compat-Anker.

---

## Chat-Verhalten

Der Frontend-Chat (Claude Haiku via `chat_script.jinja`) soll **synthetisieren,
nicht aufzählen** — sonst hat er keinen Mehrwert gegenüber dem sichtbaren
Top-10-Block.

### Antwort-Hierarchie (verbindlich, im System-Prompt verankert)

1. **ZUERST Anomalien** — was hat sich seit gestern geändert? Score-Sprünge,
   neue Top-10-Einsteiger, weggefallene Mitglieder, RVOL-Spitzen, Earnings-
   Nähe. Quelle im Chat-Kontext: `anomalies_today` + `topten_changes`.
2. **DANACH Position-Kontext** (wenn Frage relevant) — PnL, Setup-Verlauf
   der gehaltenen Position, Top-10-Cross-Match. Quelle: `positions`.
3. **Score-Ranking ist Kontext, nicht Antwort.** Wiederhole keine Frontend-
   Tabellen.

### Kritisch-sein ist explizit erlaubt

- Widerspruch zum Top-10-Ranking ist erwünscht, wenn Daten dagegen sprechen
  (fallender Setup-Trend trotz hohem Live-Score, teures IV ohne Katalysator,
  Bull-Trap-Muster, etc.).
- Schwächen offen benennen.
- Wenn keine Position klar überzeugt: das auch sagen — keine Pseudo-
  Empfehlungen.

### Datenquellen im Chat-Kontext

Aufgebaut von `_build_chat_synthesis_ctx(stocks, score_history,
watchlist_cards=None)` in `generate_report.py`, serialisiert als JSON
in `STOCKS_CTX` an den Chat:

| Feld | Inhalt |
|---|---|
| `today_top10[]`     | pro Ticker `setup_today`, `setup_yesterday`, `setup_delta`, `ki_today`, RVOL, RSI, Earnings-Tage, Sektor, SI-Trend |
| `watchlist[]` (seit 17.05.2026) | Easy's persönlich beobachtete Tickers **außerhalb** der Top-10 (heute typischerweise AI, AMC, IONQ, RR, CRMD). 16 Felder analog `today_top10` (`setup_today`, `ki_today`, `price`, `change`, `change_2d`, `change_5d`, `short_float`, `short_ratio`, `rel_volume`, `rsi14`, `atm_iv`, `earnings_days`, `sector`, `si_trend`, `company`, `ticker`). Quelle: `watchlist_cards`-Dict (= `app_data.json["watchlist_cards"]`). Top-10-Mitglieder werden ausgeschlossen — sind via `today_top10` abgedeckt. Datenqualität ist gleich Top-10 dank Conviction-Coverage Phase 1 + KI-Agent-Coverage Phase 2. **LLM-Vertrag:** bei User-Frage nach Watchlist-Ticker → `watchlist`-Daten nutzen, keine generischen Antworten mehr. Watchlist ist NICHT gerankt (User-pinned, nicht Score-sortiert). |
| `anomalies_today[]` | `{ticker, trigger, detail}` — `score_jump`, `rvol_high`, `earnings_imminent`, `topten_entry`, `topten_exit` |
| `topten_changes`    | `{new: [...], dropped: [...]}` vs. Vortag |
| `positions[]`       | `entry_date`, `entry_price`, `current_price`, `pnl_pct`, `in_top10`, `in_watchlist_card`, `setup_today` |
| `today_date` / `yesterday_date` | DE-Datums-Strings, auf die die Diffs sich beziehen |

**`monster_today` entfernt (Easy-Entscheid 24.10.2026):** war bis
23.10.2026 Teil von `today_top10[]`/`watchlist[]`/`positions[]` sowie
der entsprechenden System-Prompt-Erwähnung in `chat_script.jinja` —
gestrichen, damit das LLM nicht mit dem (unvalidierten, nicht mehr
angezeigten) Monster-Score argumentiert. `monster_score` bleibt auf dem
Stock-Dict berechnet; der Chat-Kontext liest ihn schlicht nicht mehr.

### Quellen-Priorität für Positions-Felder (current_price / setup_today)

Reihenfolge in `_build_chat_synthesis_ctx`:

1. **`stocks` (heutige Top-10)** — wenn der Position-Ticker hier ist:
   `s = by_ticker.get(ticker)`, `in_top10=True`.
2. **`watchlist_cards` (enriched Watchlist-Snapshot)** — Fallback, wenn
   der Ticker nicht in Top-10 ist: `wl = watchlist_cards.get(ticker)`.
   `in_top10=False`, `in_watchlist_card=True`. Dasselbe Dict, das auch
   `app_data.json["watchlist_cards"]` füllt und das Frontend für das
   Position-Panel liest — Single-Source-Konsistenz zwischen Chat-Ctx
   und Position-Panel.
3. **Keine Quelle** — beide Flags `False`, `current_price=None`,
   `setup_today=None`. Das ist die echte „ohne aktuellen Kurs"-Lage.

**`in_top10` bleibt strikt** = Membership in heutiger Top-10 — KEIN
Watchlist-Smearing. Sonst verliert die LLM das Signal „aus Top-10
gefallen". `in_watchlist_card` flaggt den Fallback-Pfad explizit, damit
die LLM zwischen „Spot da via Watchlist" und „Spot komplett fehlt"
unterscheiden kann. System-Prompt in `chat_script.jinja:_buildSystem`
instruiert die LLM entsprechend.

**Aufrufer-Pipeline:** `main()` baut `_wl_card_data` VOR `generate_html`
(hochgezogen aus dem ursprünglichen post-Render-Slot, weil der Chat-
Ctx in `_build_context` darauf zugreifen muss). Dasselbe Dict wird
parallel an `_write_app_data_json` weitergereicht — kein doppelter
Build, keine Datenquellen-Drift. `_build_chat_synthesis_ctx`
behält den optionalen `watchlist_cards=None`-Default für
Backward-Compat-Aufrufer (`apply_conviction_scores`-Pfad nutzt nur
`anomalies_today` und braucht den Fallback nicht).

### Hinweise

- KI-Agent-Anomalien (UOA-Vol/OI-Extreme, RVOL-vs-Vortag-Sprung,
  Gap+Hold-Combo) liegen erst im stündlichen ki_agent-Tick auf —
  `anomalies_today` im Chat-Kontext deckt nur die Daily-Run-zugänglichen
  Trigger ab. Für Echtzeit-Info dient der ntfy-Push.
- Chips am Chat-Boden referenzieren jetzt Anomalie-Mover und Position
  statt Top-1-Score-Ticker — siehe `_renderChips()` in `chat_script.jinja`.

### USD/EUR-Anzeige

Alle Kursangaben in Chat **und** KI-Analyse erscheinen zweisprachig im
Format `$4.47 (4,11 €)` (US-Format zuerst, EUR in Klammern mit deutschem
Komma).

- **Quelle:** `app_data.json.fx_usd_eur` (= EUR pro 1 USD, Multiplikator).
- **Fetch:** im Daily-Run via yfinance `EURUSD=X` → invertiert zu
  USD→EUR. Fail-soft: bei Fetch-Fehler wird der vorige Wert aus
  `app_data.json` weiterverwendet, sonst Notnagel `0.92`.
- **Modul-Variable:** `_FX_USD_EUR` in `generate_report.py` (gesetzt in
  `main()` direkt nach SPX-Fetch). `_build_chat_synthesis_ctx()` und
  `_write_app_data_json()` lesen sie ohne Signatur-Plumbing.
- **Frontend-Bridge:** `chat_script.jinja` spiegelt den Wert auf
  `window._FX_USD_EUR`, damit `runKiAnalyse()` (außerhalb der Chat-IIFE)
  zugreifen kann. Der KI-Analyse-System-Prompt enthält den konkreten
  Multiplikator als String und das EUR-Format-Schema.
- **Persistenz nach ki_agent-Tick:** `save_signals()` Read-Modify-Write
  preserviert `fx_usd_eur` im `**existing`-Spread.

---

## Backtest-Schema (Stufe 1 — A2-Validierung)

Drei Felder ab 01.05.2026 + ein additiver Spiegel ab 02.07.2026 pro
`backtest_history.json`-Eintrag, persistiert für eine **spätere**
Auswertung (Bahn A2 ab Juli 2026, ≥ 200 Live-Einträge). Aktuell nur
Daten-Persistierung — keine Frontend-Anzeige, keine Score-Konsequenzen.

| Feld | Typ | Bedeutung | Initialwert |
|---|---|---|---|
| `max_drawdown_pct` | Float (negativ) | Max. Drawdown vom rolling Cummax-High zur Tagestief über die ersten ≤ 10 Handelstage seit Entry | `None` (noch nicht berechnet; seit 05.11.2026, vorher `0.0`) |
| `max_gain_pct` | Float (positiv) | Spiegel zu `max_drawdown_pct` (Hypothese-C-Vorbau, PR #397, 02.07.2026): Max. Gain vom rolling Cummin-Low zum Tageshoch über dieselbe ≤ 10-Handelstage-Slice. Kein zusätzlicher yf-Call, additiv (kein v4-Bump). | `None` (noch nicht berechnet; seit 05.11.2026, vorher `0.0`) |
| `market_regime` | Str | SPY 50-Trading-Day-Trend zum Entry-Tag: `bull` (>+5 %), `bear` (<−5 %), `neutral` — wie `vix_level` aus dem letzten Wert zum Laufzeitpunkt (Postclose = Tagesschluss) | aus `_market_regime_from_spy()` |
| `vix_level` | Float \| None | ^VIX **zum Laufzeitpunkt** des schreibenden Laufs (letzter `Close` eines 5-Tage-Downloads): Postclose ab 16:20 ET = Tagesschluss; in der US-Sitzung Intraday-Stand, vor der Öffnung Vortagsschluss (betrifft Altzeilen vor 12.05.2026). Klarstellung 10.11.2026 — vorher hier als „VIX-Schluss“ beschrieben. | `_vix_close()`, None bei Fehler |

### Persistenz-Logik

- **Neue Einträge** (heute): `market_regime` + `vix_level` als Snapshot
  zum Entry-Zeitpunkt fest persistiert (immutable). `max_drawdown_pct`
  + `max_gain_pct` + `max_gain_pct_net` starten bei `None` (Key vorhanden,
  damit die Rolling-Guards `"<feld>" in e` greifen).
- **Rolling Update** (bis Tag 10 final, seit 13.11.2026): pro
  Daily-Run werden `max_drawdown_pct` UND `max_gain_pct` über
  `_compute_max_drawdown()` / `_compute_max_gain_pct()` neu berechnet
  via **gemeinsamem** Batch-yfinance-Download aller aktiven Ticker
  (dieselbe `df_since`-Slice, kein zusätzlicher Roundtrip;
  `_apply_rolling_window`). Aktiv solange `D ≤ letzter finaler Schluss ≤
  Tag 10 + ROLLING_WINDOW_GRACE_DAYS (7)` (`_rolling_window_active`; Tag 10
  aus dem Handelskalender `trading_date.nth_trading_day_after`, „final“ über
  `last_final_close_date`) und das Fenster noch nicht vollständig ist —
  unabhängig von Kalendertagen und Laufzeitpunkt.
  `rolling_window_n` hält die Zahl der **vollständigen** Zeilen (endliches
  High/Low/Close; 11 = vollständig); ein kürzeres Fenster überschreibt nie ein
  längeres. **Halbzeilen-Schutz (12.11.2026):** vollständig erst, wenn
  zusätzlich der letzte finale Schluss **nach** Tag 10 liegt — ein Postclose um
  ~20:28 ET lieferte am 10.11.2026 bei 74/78 Tickern eine halbe Tageszeile
  (open_item `postclose-halbzeilen-2028et`); ohne diese Regel hätte der Export
  das Fenster mit fehlendem Tag 10 eingefroren. Der Export
  (`matured_export`) übernimmt die Zeile erst bei vollständigem Fenster oder
  nach der Nachfrist. **Lesegrenze endgültig (seit 27.12.2026, open_item
  `rolling-tag10-nicht-endgueltig`):** das Fenster zählt eine Tageszeile erst, wenn
  ihr Schluss endgültig ist (`last_settled_close_date`, ab 07:00 ET des Folgetags);
  die AKTIV-Regel bleibt bei 16:20 ET. Vorher las der Lauf am Abend von Tag 10
  dessen Zeile, und der Lauf an Tag 11 hielt das Fenster für fertig, ohne neu zu
  lesen (Belege ADTN 03.12., FLWS 04.12.2026). Folgen: erste Werte einen Lauf
  später (D+2 statt D+1), Tag 10 frühestens im Lauf an Tag 11. Zeilen, deren
  Fenster so vollständig wurde, tragen `rolling_tag10_endgueltig = true`
  (S10_OBSERVED; Naht je Zeile, auch im Export). Fertige Fenster und Export-Zeilen
  werden nicht neu gelesen; offene Fenster laufen mit der neuen Grenze weiter.
  **Vorher** (bis 12.11.2026) endete das Update nach 14
  Kalendertagen (UTC-Datum) — Fenster blieben teils vor Tag 10 stehen
  (open_item `max-gain-rolling-fenster-abgeschnitten`, Wächter S17).
  Altbestand ohne `rolling_window_n` läuft bis zum Herausfallen nach der alten
  Regel; bereits herausgefallene Zeilen werden nicht wieder aufgenommen.
  **Einmalige Ausnahme von der append-only-Garantie des Exports (Easy-Entscheid
  12.11.2026, Variante A):** `scripts/maxgain_export_correction.py` + Workflow
  `maxgain_export_correction.yml` (nur Hand-Start, `dry-run`/`apply`) ersetzen in
  `matured_backtest_export.jsonl` einmalig NUR abgeschnittene
  `max_gain_pct`/`max_drawdown_pct` (S17-Regel; `max_gain_pct_net` abgeleitet,
  `rolling_window_n` falls vorhanden) nach Neuberechnung aus yfinance mit
  Gegenprobe gegen `outcome_path.jsonl` (0,02 pp). Alle anderen Zeilen/Felder
  byte-gleich; Ausgabe nur Zählungen; idempotent. Protokolliert in den
  Freeze-Blöcken Replikation / „Paper C handelbar“ und im Paper-C-Protokoll. Jede
  WEITERE Änderung am Export bleibt ausgeschlossen.
- **Legacy-Einträge** ohne `max_drawdown_pct`/`max_gain_pct`-Feld
  bleiben unangetastet (Backwards-Compat, per-Feld-Guard
  `if "<feld>" in e`); nur neue Einträge ab jeweiligem Deploy bekommen
  die Felder. Asymmetrie zwischen Records mit nur `max_drawdown_pct`
  (Alt-Bestand vor 02.07.2026) und Records mit beiden Feldern ist
  **harmlos und selbstheilend** — Alt-Records fallen nach 14 Tagen
  aus dem Rolling-Fenster.

**Semantik (seit 05.11.2026, open_item `daily-maxgain-null-statt-0`):**
`None` = „noch nicht / nicht berechenbar" (< 2 finale Tageszeilen im
Fenster, keine Kursdaten). `0.0` bedeutet nur noch „wirklich kein
Gewinn/Drawdown im Fenster". Vorher lieferten die Helper bei < 2 Zeilen
`0.0`; weil der Postclose-Lauf meist nach Mitternacht UTC läuft (Alter
per `date.today()`), bekamen frische Einträge im selben Lauf 0.0/0.0
und ein erfundenes `max_gain_pct_net = −3,92`. Bei `None` bleibt ein
früherer echter Wert stehen (Guards `if dd/mg is not None`).
`max_gain_pct_net` wird nur aus einem berechneten `max_gain_pct`
abgeleitet. Ein Fenster ist erst nach ≥ 10 Handelstagen vollständig —
Auswertung braucht weiter den Reifegrad-Filter.

### Helper

- `_market_regime_from_spy(spy_hist)` — pure, fail-soft → "neutral"
- `_vix_close()` — None bei Fetch-Fehler
- `_compute_max_drawdown(df_window)` — pure, akzeptiert max-10-Tage-Slice
- `_compute_max_gain_pct(df_window)` — pure, Spiegel zu Drawdown-Helper,
  identische Guards (`len < 2`/leer/None → `None` seit 05.11.2026,
  Exception → `None`).

---

## Backtest-Schema (Stufe A — Hypothese-A-Vorbau, entry_past_return_5d)

Ein additives Feld pro `backtest_history.json`-Eintrag ab 05.07.2026 (PR
#402), für die spätere **Reversal-Entry**-Auswertung: „trennt schwacher
Past-Return bessere Forward-Returns?".

| Feld | Typ | Bedeutung | Initialwert |
|---|---|---|---|
| `entry_past_return_5d` | Float \| None | 5-Trading-Day-Past-Return VOR Entry: `(close_at_entry / close_5td_before_entry − 1) × 100` in %. Adj-Close beidseitig aus derselben `_hist_stats`-yfinance-Fetch (`auto_adjust=True`) → **Split-Konsistenz-safe** (Reverse-Splits bei Squeeze-Small-Caps häufig). | aus `_compute_entry_past_return_5d(s["price"], s["close_5td_before_entry"])`, `None` bei < 6 Bars vor Entry (IPO) oder Delisting. |

### Persistenz-Logik

- **Neue Einträge (ab Deploy):** `entry_past_return_5d` wird beim Append
  einmalig gesetzt und **zum Entry gefroren**. Kein Rolling-Update-Loop
  (im Gegensatz zu `max_gain_pct` / `max_drawdown_pct` — dort rollend
  über 10 Trading-Days; hier ist der Past-Return zum Entry-Zeitpunkt
  fix).
- **Live-Vorwärts-Pfad:** nutzt bereits vorhandene 1-Jahr-yfinance-
  Historie aus `_hist_stats` (`generate_report.py:980-982`), **kein
  zusätzlicher yf-Fetch**. `close_5td_before_entry` = `df["Close"].
  iloc[-6]` bei `len(df) >= 6`, sonst `None`. Batch UND Singleton-
  Fallback beide angepasst.
- **Legacy-Einträge** ohne das Feld bleiben unangetastet (Backwards-
  Compat). Backfill der ~420 v4-Alt-Records = separater **Stufe-B-PR**
  bei Bedarf (analog `backfill_max_gain_pct.py`-Muster, aber
  `fetch_start = earliest_edate − 14 Kalendertage`).

### None-Semantik STRIKT (seit 05.11.2026 wie bei max_gain/max_drawdown)

`entry_past_return_5d = None` bedeutet **immer** „nicht ableitbar"
(IPO < 6 Bars vor Entry, Delisting am Entry-Tag, Bar-Fetch fehlgeschlagen).
**Keine 0.0-Overload** (die frühere bei `max_gain_pct` / `max_drawdown_pct`
ist seit 05.11.2026 beseitigt): eine echte Null-Bewegung liefert `0.0`
numerisch. Auswertung filtert `None`-
Records; `0.0`-Records sind belastbar.

### Look-Ahead-Konvention (KRITISCH, einfroren)

Dieses Feld ist **REINE Analyse-/Outcome-Persistenz** für die spätere
Hypothese-A-Auswertung. Es darf **NIEMALS als Score-Feature / Filter-
Kriterium** in `score()` / `_compute_sub_scores` / `score_bonus` /
Push-Gating gelesen werden.

**Falls je live-scharfgeschaltet** (Reversal-Bonus im Score): der Score-
Input MUSS aus dem **Live-Enrichment-Dict** `stock["close_5td_before_
entry"]` gelesen werden, **NIEMALS** aus dem Backtest-Field
`entry_past_return_5d`. Sonst entsteht **Trainings-/Test-Overlap** bei
rückwärts backgefüllten Alt-Records (Overfitting auf das Backfill-
Sample = kein echter Out-of-Sample-Nachweis mehr).

**Verankert per Test** (`scripts/mock_test_entry_past_return_5d.py`
E1-E6): Grep über `generate_report.py` / `ki_agent.py` / `health_check.py`
muss `_compute_entry_past_return_5d(` UND Dict-Reads von
`entry_past_return_5d` leer bleiben. Auch bei künftigem Refactor mit
generischem `**entry`-Spread aus Backtest-Records erneut prüfen (Test
deckt heute nur Literal-Reads ab).

### Helper

- `_compute_entry_past_return_5d(close_at_entry, close_5td_before)` in
  `backtest_history.py` — pure, split-safe (beide Args müssen Adj-
  Close aus derselben `auto_adjust=True`-Fetch sein). None-strikt
  (`None` bei fehlendem/≤0-Nenner, KEINE 0.0-Overload).

### S10-Klassifikation

`entry_past_return_5d` ist **nur** in `S10_OBSERVED_FIELDS` (config.py),
NICHT in MUSS/LAG — `None` ist legitim bei IPO/Delisting, kein MUSS-
Enforcement möglich. Kein Reifegrad-Filter, weil Past ist Past (im
Gegensatz zu max_gain: 10 Trading-Days-Fenster).

Alle vier Helper leben in `backtest_history.py`. SPY wird einmal pro
Run gefetcht und an `_market_regime_from_spy` durchgereicht.

---

## Backtest-Schema (Stufe 4 — Earliness-Trend-Logging, prospektiv)

Vier neue Felder + Schema-Version-Marker pro neuem
`backtest_history.json`-Eintrag, persistiert ab dieser PR. **Reines
Logging** — kein Conviction-Effekt, kein Score-Effekt, kein Frontend-
Render. Zweck: nach 14–30 Tagen Live-Daten ein AUC-Vergleich gegen
`return_10d` für die drei Sub-Signale, die aus der heutigen Diagnose
13.05.2026 nicht rückwirkbar berechenbar waren (SI-Trend 5d-Slope,
RVOL-Build-up 5d, Vol-Stability/Coiled Spring).

### Schema-Version-Marker

`backtest_schema_version` ist die **kumulative Major-Version** des
Schemas:

| Version | Erweiterung | Wirksam ab |
|---:|---|---|
| 1 | Original (date, ticker, score, return_*d, …) | initial |
| 2 | Bahn B (score_struct/catalyst/timing, score_raw, combo_bonus, …) | ~PR #80 |
| 3 | Bahn A2 (max_drawdown_pct, market_regime, vix_level) | 01.05.2026 |
| **4** | **Earliness-Trend-Logging (4 Felder, prospektiv)** | **diese PR** |

Alte Einträge ohne den Marker bleiben unverändert (kein Backfill).
Reader sind null-tolerant via `e.get(...)`-Pattern — Schema-Version-
Check ist optional, nicht Pflicht für die bestehenden Konsumenten.

### Felder pro neuem Eintrag

| Feld | Typ | Bedeutung | None bei … |
|---|---|---|---|
| `si_trend_5d_slope` | Float \| None | `(si_neuestes − si_ältestes) / si_ältestes` über die ersten 5 Punkte in `finra_data.history` (sortiert neueste → älteste). Dimensionslos; > 0 = SI baut auf, < 0 = abnehmend. | < `EARLINESS_TREND_MIN_FINRA_POINTS` Punkten (= 5) oder `si_old ≤ 0` |
| `rvol_buildup_5d` | Float \| None | `mean(rvol_letzte_3T) / mean(rvol_erste_2T)` über das 5-Trading-Tage-Fenster. > 1 = Volumen baut auf, < 1 = abnehmend. | < 5 Tage `hist_5d` oder `avg_vol_20d ≤ 0` oder Division-by-zero |
| `vol_stability_5d` | Float \| None | ATR-Range / Mittelwert-Close über die letzten 5 Tage. Niedrig = stabile Range (Coiled-Spring-Substrat). | < 5 Tage `hist_5d` oder `avg_close ≤ 0` |
| `coiled_spring_score` | Float 0..100 \| None | Composite: `stability_inv × slope_norm × 100`. Niedrige Volatilität (cap `EARLINESS_TREND_VOL_STAB_CAP` = 0.10) **und** positiver SI-Slope (cap `EARLINESS_TREND_SI_SLOPE_CAP` = 0.20) ergeben hohe Werte. | Falls eine der beiden Eingaben None |

### Datenquelle `hist_5d`

`_hist_stats(ticker)` returnt jetzt am Tupel-Ende eine `hist_5d`-Liste
mit den letzten 5 Trading-Tagen als Dicts `{volume, high, low, close}`,
sortiert ältester → neuester. Bei < 5 Tagen → leere Liste. Der Caller
legt das auf das Stock-Dict als `s["hist_5d"]`; `_build_backtest_extension`
konsumiert daraus die Slope-/Buildup-/Stability-Berechnungen.

→ **Keine zusätzlichen yfinance-Calls.** Die Daten stammen aus dem
existierenden `hist_batch`-Download im Daily-Run.

### Pure-Function-Helpers

In `generate_report.py` direkt vor `_build_backtest_extension`:

| Helper | Signatur | Defensive |
|---|---|---|
| `_compute_si_slope_5d(finra_history)` | Liste → Float \| None | < 5 Punkte / `si_old ≤ 0` / fehlende Keys |
| `_compute_rvol_buildup_5d(volumes_5d, avg_vol_20d)` | Liste + Float → Float \| None | < 5 Volumes / avg_vol ≤ 0 / Division-by-zero |
| `_compute_vol_stability_5d(highs, lows, closes)` | Drei Listen → Float \| None | < 5 Werte / avg_close ≤ 0 / TypeError |
| `_compute_coiled_spring_score(vol_stability, si_slope)` | Float + Float → Float 0..100 \| None | Eingaben None / negativer Slope (→ 0 Beitrag) |

Alle Helper sind **pure** (kein State, kein I/O, keine Side-Effects)
und liefern bei jedem Edge-Case `None` zurück — keine Exceptions.

### Konstanten in `config.py`

```python
EARLINESS_TREND_LOG_WINDOW_DAYS    = 5     # 5-Trading-Tage-Fenster
EARLINESS_TREND_MIN_FINRA_POINTS   = 5     # Slope braucht ≥ 5 SI-Werte
EARLINESS_TREND_SI_SLOPE_CAP       = 0.20  # 20 % cap für coiled_spring-Norm
EARLINESS_TREND_VOL_STAB_CAP       = 0.10  # 10 % ATR/Close cap für coiled_spring-Norm
```

### Validierungs-Pfad (nach 14–30 Tagen Live-Daten)

1. `backtest_history.json` filtern auf Einträge mit
   `backtest_schema_version >= 4` UND `return_10d != null`.
2. Buckets: Gewinner (`return_10d ≥ +10 %`), Verlierer (`≤ −5 %`).
3. Mann-Whitney-U pro Sub-Signal: AUC zwischen Gewinner und Verlierer.
4. Falls AUC ≥ 0.70 für eines der vier Signale → Kandidat für
   Aufnahme in Earliness V3 (analog DTC in V2).

### Pflege

- Schwellen-Anpassung (`EARLINESS_TREND_*_CAP`) nur in `config.py`,
  Code-Logik liest rein über Konstanten.
- Bei Schema-Erweiterung: `backtest_schema_version` hochzählen, neuen
  Block in dieser Sektion ergänzen, `_test_extended_schema`-
  `expected_keys` synchron pflegen.
- Reader müssen weiterhin null-tolerant bleiben (`e.get("xyz")`-
  Pattern). Schema-Marker ist informativ, nicht enforcement.

---

## Drivers-Block & Synthese-Zeile (Detail-Ansicht)

Die alte einzeilige `.driver-row` (Risiko-Badge + freie ``short_situation``-
Prosa) ist ersetzt durch einen kategorisierten **Drivers-Block** mit
deterministischer **Synthese-Zeile** darüber. Quelle: rein die bereits
berechneten Score-Komponenten — keine LLM-Calls, kein zweiter Datenpfad.

### Helper-Trio (single source of truth)

- ``_drivers_breakdown(s) → {strengths: [...], risks: [...]}`` — liest
  dieselben Felder wie ``_compute_sub_scores()`` / ``score()``, klassi-
  fiziert jedes aktive Signal als Stärke oder Risiko und ordnet ein
  ``weight`` (Score-Beitrag in Punkten) zu. Sortiert nach ``weight`` desc.
- ``_drivers_synthesis_line(breakdown) → str`` — Format
  ``"Stark: <top-2>. Schwach: <top-2>."``. Liest die bereits sortierte
  Breakdown-Ausgabe — keine zweite Sortierung. Leer, wenn weder
  Stärken noch Risiken aktiv.
- ``_drivers_block_html(s) → str`` — komplettes HTML inkl. Risiko-Badge,
  Synthese-Zeile und zwei Kategorie-Listen (max 5 Items pro Kategorie).
  Leer, wenn beide Listen leer sind.

### Klassifikations-Regeln (deterministisch)

| Signal | Stärke (Bedingung) | Risiko (Bedingung) |
|---|---|---|
| Short Float           | ≥ 15 %             | — |
| Days-to-Cover         | ≥ 5                | — |
| Float-Größe           | ≤ 50 M             | — |
| SI-Trend              | up                 | down |
| Earnings (Tage)       | ≤ 14               | — |
| 13F-Insider           | sec_13f_note vorh. | — |
| Short-Druck-Muster    | ja                 | — |
| Gamma-Squeeze         | possible/likely    | — |
| Borrow-Rate (extrem)  | > 100 %/Jahr (`IBKR_BORROW_BONUS_EXTREME`) | — |
| Borrow-Rate (hot)     | > `IBKR_BORROW_HIGH` (50 %) bis ≤ 100 %/Jahr (`IBKR_BORROW_BONUS_HOT`) | — |
| Put/Call-Ratio        | < 0.5 (bullisch)   | > 1.5 (bärisch) |
| RVOL                  | ≥ 2.0×             | — |
| Momentum (rel. SPY)   | ≥ +5 %             | < −3 % (raw chg) |
| RS vs. SPY            | rs_pts > +0.5      | rs_pts < −0.5 |
| Float-Turnover        | turnover_pts > 0   | — |
| Gap & Hold            | strong_hold        | fail (Bull-Trap) |
| RSI                   | —                  | > 70 (überkauft) |
| Kurs vs. MA50         | —                  | < −5 % |

Keine Signale für Felder, deren Daten fehlen (None / 0) — graceful Fallback,
keine Pseudo-Treiber.

### Wiring

Beide Card-Pfade emittieren denselben HTML-Block:
- v1 (``_card`` f-String): Variable ``drivers_block_html`` ersetzt den
  alten Inline-``<div class="driver-row">``.
- v2 (``_build_card_ctx`` + ``card.jinja``): Key ``drivers_block_html``
  im Render-Context, Template-Stelle ``{{ drivers_block_html }}``.

Render-Test (``_render_test`` mit ``JINJA_RENDER_TEST=1``) muss byte-
identisch v1 == v2 bleiben — beide Pfade rufen dieselbe Helper-Trio.

### CSS-Klassen (in ``templates/head.jinja``)

``.drivers-block`` (Container, border-top), ``.drivers-header``
(Risiko-Badge rechts), ``.drivers-synthesis`` (Akzent-Bar links,
``syn-pos`` / ``syn-neg``-Spans), ``.drivers-cats`` (1-spaltig mobil,
2-spaltig ≥ 480 px), ``.drivers-strengths`` / ``.drivers-risks`` (links
grüner / roter 3 px-Border), ``.drv-w`` (gewichtete Punktzahl,
``tabular-nums``), ``.drv-lbl`` (Treiber-Label).

### Pflege

Bei jeder Änderung an Score-Komponenten (neuer Bonus, geänderter
Schwellenwert) — ``_drivers_breakdown`` mit anpassen, sonst driften
Detail-Ansicht und tatsächlicher Score auseinander. Klassifikations-
Tabelle oben gleichzeitig aktualisieren.

---

## Watchlist-Score Single Source of Truth

Watchlist-Tile (Mini-Ring) UND aufgeklappte Detail-Card müssen IMMER
denselben Setup-Score zeigen. Die displayte Wahrheit ist der
**post-smoothing-Score** (= Wert in ``s["score"]`` nach
``apply_score_smoothing`` + Trend-Bonus + Agent-Boost), exakt wie
in der gerenderten ``card_html`` zu sehen.

### Score-Quellen-Reihenfolge in `wlRender`

```
1. WL_TOP10[t].score         (in-page für heutige Top-10, smoothed)
2. window._WL_CARDS[t].score (app_data.json für Watchlist-Ticker
                              außerhalb Top-10, smoothed)
3. WL_SCORES[t]               (score_history.json Last-Entry, RAW
                              pre-smoothing — nur Fallback wenn weder
                              Top-10 noch Watchlist-Card-Daten da)
```

Helper: ``_wlScoreOf(t)`` in `wlRender` ist die einzige Stelle, wo
diese Priorität angewandt wird. ``buildWlSparkOnly`` nutzt
denselben Branch (für Tickern ohne enrichment-Daten).

### Re-Render-Hook

`wlRender` wird zweimal aufgerufen:
1. Bei `DOMContentLoaded` — vor dem `app_data.json`-Fetch.
   Tile zeigt zunächst WL_TOP10/WL_SCORES (Top-10 sofort korrekt;
   Non-Top-10 zeigt raw history-Score).
2. Nach `app_data.json`-Fetch (`_WL_CARDS` ist gesetzt) — Re-Render
   updated alle Tile-Scores auf den smoothed-Wert.

`window.wlRender = wlRender` exponiert die Funktion aus dem
Watchlist-IIFE.

### Bug-Verweis

Symptom (vor diesem Fix): Tile zeigte 80 (raw aus History), Card
zeigte 48.7 (smoothed). Ursache: `wlRender` las nur `WL_SCORES`
für Non-Top-10-Ticker; die nach Fetch verfügbaren `_WL_CARDS` mit
smoothed Scores wurden ignoriert.

### Pflege

- Score-Field in `_wl_card_payload` (= `_s.get("score", 0)`) ist
  der **smoothed**-Wert. Bei Refactor sicherstellen, dass diese
  Quelle nicht versehentlich auf `score_raw` umgestellt wird —
  sonst wäre das Tile + Card asymmetrisch zur restlichen Anzeige.
- Falls neue WL-Render-Funktionen hinzukommen: dieselbe 3-Stufen-
  Priorität nutzen, nicht direkt `WL_SCORES` lesen.

---

## Watchlist-Drawer Render-Pfad (Stale-Data-Fix Phase 1, 12.05.2026)

Der expandierte Watchlist-Drawer (Detail-Ansicht beim Aufklappen)
wird von `wlExpand(ticker, btn)` (`generate_report.py`-JS, Definition
unter `window.wlExpand = function`) gemanagt. Phase 1 adressiert zwei
Stale-Data-Symptome:

### Stufe 1 — `dataset.loaded`-Cache-Gate ENTFERNT

Vorher blockte ein `if (body.dataset.loaded) { … return; }` direkt
nach dem Open-Check den Re-Render. Folge: nach erstem Open lieferten
folgende Open-Vorgänge die eingefrorene HTML-Body-Snapshot — selbst
wenn `WL_TOP10` / `_WL_CARDS` zwischenzeitlich aktualisiert wurden.

**Nach dem Fix:** bei jedem Drawer-Open läuft
`buildWlDetails(ticker, d)` neu und liest den aktuellen Stand der
JS-Datenquellen. Der `body.dataset.loaded='1'`-Marker bleibt
**erhalten** — er hat keinen Funktions-Bypass mehr, dient aber als
selectorbarer „Drawer ist offen"-Marker für Stufe 2a.

### Stufe 2a — `_WL_CARDS`-Re-Assign nach ki_agent-Tick

Der KI-Agent-Trigger-Success-Handler (`_kiAgentSuccess`,
`generate_report.py:8580+`) fetcht `app_data.json` nach erfolgreichem
Workflow-Lauf und ruft `renderAgentSignals` für die Top-10-DOM-Patches.
Vorher fehlte das **Re-Assign von `window._WL_CARDS`** — folge: jeder
zukünftige Drawer-Open zog die alte Page-Load-Snapshot statt der
ki_agent-Updates.

**Nach dem Fix:** Reihenfolge im Then-Block ist hartcodiert:

1. `window._WL_CARDS = appData.watchlist_cards || {}` — frische
   Drawer-Daten verfügbar machen (null-Fallback robust).
2. `document.querySelectorAll('.wl-body[data-loaded]').forEach(b => delete b.dataset.loaded)` —
   `data-loaded`-Marker auf allen offenen Drawer entfernen. Funktional
   nach Stufe 1 redundant (Cache-Gate ist eh weg), aber forward-
   kompatibel zu Stufe 2c.
3. `renderAgentSignals(data)` — Top-10-DOM-Patches.

### Nicht in Phase 1

- **Stufe 2b** (komplettes Client-Side-Drawer-Render aus Live-Feldern):
  Statt eingefrorenen `card_html`-String würde der Drawer aus
  `_WL_CARDS[t].score`/`.price`/etc. dynamisch neu gebaut. Größerer
  Eingriff, eigene Session falls Phase 1 nicht reicht.
- **Stufe 2c** (auto-Re-Render offener Drawer bei ki_agent-Tick):
  `[data-loaded]`-Marker wird vom Selektor in 2a bereits ausgewertet —
  Stufe 2c würde danach `buildWlDetails` für jeden offenen Drawer
  aufrufen, statt nur das Attribut zu löschen.

### Verifikation

- `python scripts/mock_test_watchlist_drawer_stale_data.py` (Source-
  Inspektion, 9 Tests).
- Manuell am Browser: Drawer öffnen → ki_agent-Trigger ausführen →
  Drawer schließen + neu öffnen → Werte müssen den ki_agent-Updates
  entsprechen, identisch zu den frischen Top-10-Fliesen.

---

## Earliness-Indikator (V2 — DTC-Niveau-Basis, ohne Score-Effekt)

`compute_earliness_pts(stocks)` misst **Squeeze-Reife / Short-Stack-
Druck** — operationalisiert via DTC (Spot, Days-to-Cover). „Earliness"
heißt hier **nicht** „zeitliche Nähe zum Move", sondern „ist das
Substrat reif für eine Bewegung?". Hoher DTC = der Short-Stack ist
bereits aufgebaut = mehr potentieller Squeeze-Brennstoff.

**Datenbeleg (Diagnose 13.05.2026):** Mann-Whitney-U über 14
Trading-Tage, Gewinner (return_10d ≥ +10 %, n=34) vs. Verlierer
(return_10d ≤ −5 %, n=44): DTC liefert **AUC 0.77** (Median 10.05 vs
5.40). Die ursprünglichen V1-Sub-Signale (si_accel, si_shares_per_day,
PM-Volume) sind aus `backtest_history.json` nicht rückwirkbar
berechenbar — werden nicht weiter geführt.

### V2-Formel (aktiv, Default)

`EARLINESS_FORMULA_VERSION = 2`. Skala: 0..`EARLINESS_PTS_MAX` (= 100).

```
DTC-Bucket-Mapping  (s["short_ratio"])
  dtc < 3      →   0 Pkt   bucket=below_3
  3 ≤ dtc < 5  →  25 Pkt   bucket=3_to_5
  5 ≤ dtc < 8  →  50 Pkt   bucket=5_to_8
  8 ≤ dtc < 12 →  75 Pkt   bucket=8_to_12
  dtc ≥ 12     → 100 Pkt   bucket=ge_12

Late-Runner-Penalty   (s["rel_volume"])
  rvol > EARLINESS_LATE_RUNNER_RVOL_MAX (= 5)  →  pts × EARLINESS_LATE_RUNNER_FACTOR (= 0.5)
```

Schwellen in `config.py`: `EARLINESS_DTC_BUCKET_1_MIN = 3.0`,
`_2_MIN = 5.0`, `_3_MIN = 8.0`, `_4_MIN = 12.0`,
`EARLINESS_DTC_BUCKET_PTS = (0, 25, 50, 75, 100)`.

Bei fehlendem `short_ratio` / `rel_volume` → 0.0 als Default → Bucket 0
(graceful Fallback, keine Exception).

### Doppel-Penalty für Late-Runner (bewusst)

Es wirken **zwei eigenständige Late-Runner-Penalties parallel** — bewusste
Doppel-Bestrafung, weil ein Late-Runner zwei Probleme hat (Move schon
gelaufen UND Setup-Hot):

| Penalty | Trigger | Effekt | Implementierung |
|---|---|---|---|
| **Setup-Score-Penalty** (`apply_late_runner_penalty`) | `rsi14 > LATE_RUNNER_RSI_THRESHOLD` (75) ODER `chg2d > LATE_RUNNER_MOVE_2D_THRESHOLD` (20 %) | `s["score"] × LATE_RUNNER_PENALTY` (0.85, also −15 %) | `generate_report.py:2843+` |
| **Earliness-Penalty** (V2-intern) | `rvol > EARLINESS_LATE_RUNNER_RVOL_MAX` (5×) | `earliness_pts × EARLINESS_LATE_RUNNER_FACTOR` (0.5, also −50 %) | `_earliness_pts_v2` |

Beide treffen typischerweise denselben Stock-Typ (RSI hoch + RVOL-Spike
zusammen) — der kombinierte Conviction-Effekt ist beabsichtigt: dieser
Stock soll deutlich tiefer in der Top-10 landen.

### Version-Schalter / Notfall-Rollback

`EARLINESS_FORMULA_VERSION` in `config.py` (= 2 Default). Bei `= 1`
fällt `compute_earliness_pts` auf den alten V1-Pfad zurück (siehe
`_earliness_pts_v1` — `si_accel` + `si_shares_per_day` + PM-Vol-Komponente).
V1-Konstanten bleiben im config als `# V1-only` markiert, neue Pfade
sollen nicht darauf zugreifen.

Rollback-Kriterien (nach 30 Tagen Live-Daten reevaluieren): falls
die DTC-AUC auf < 0.55 einbricht oder Conviction-Median systematisch
> 80 driftet (Push-Inflation zurück), Version-Schalter auf 1 setzen
und Re-Kalibrierung diskutieren.

### Felder auf dem Stock-Dict (V2)

| Feld | Typ | Bedeutung |
|---|---|---|
| `earliness_pts`       | int 0..`EARLINESS_PTS_MAX` (= 100) | DTC-Bucket-Punkte, ggf. halbiert bei Late-Runner |
| `earliness_breakdown` | dict | V2-Keys: `version=2`, `dtc`, `rvol`, `dtc_bucket`, `base_pts`, `late_runner`, `final_pts` |

Bei `EARLINESS_FORMULA_VERSION = 1` enthält `breakdown` die V1-Keys
(`version=1`, `accel_match`, `velocity_match`, `pm_vol_match`).

`earliness_pts` und `earliness_breakdown` werden **immer** geschrieben
(auch bei `pts == 0`), so dass Konsumenten nicht zwischen „nicht
berechnet" und „berechnet, Bucket 0" unterscheiden müssen.

### Conviction-Integration (unverändert)

`compute_conviction_score` normalisiert `earliness_pts /
EARLINESS_PTS_MAX × 28` → Conviction-Earliness-Anteil 0..28. Die
Normalisierung ist **relativ**, der V1/V2-Schalter ist transparent für
diesen Code-Pfad (PTS_MAX ändert sich von 7 auf 100, Quotient bleibt
sinnvoll).

Erwarteter Effekt: Top-10-Median DTC ≈ 10 → `earliness_pts ≈ 75` →
Conviction-Earliness ≈ 21/28 (vorher in V1 systematisch 0/28). Die
Spitzen-Conviction wird häufiger ≥ 75 erreichen — Wirkung wird in der
„Conviction-Formel-Beobachtung Tag 3–6"-Wiedervorlage sichtbar.

### Pflege

- Schwellen-Anpassung (`EARLINESS_DTC_BUCKET_*_MIN`, `_PTS`,
  `EARLINESS_LATE_RUNNER_*`): nur in `config.py`, Code-Logik liest
  rein über Konstanten.
- Bei Erweiterung des V2-`earliness_breakdown`-Schemas (z.B. neues
  Feld `dtc_source`): gleichzeitig Mock-Test
  `scripts/mock_test_earliness_dtc.py` + diese Sektion + CLAUDE.md-
  Conviction-Tabelle prüfen.
- Score-Methodik-Sync-Regel: weiterhin **kein** Score-Effekt aus
  `earliness_pts` (nur via Conviction-Komponente). Bei späterer
  Aktivierung als on-top-Bonus in `score()` (analog `_float_turnover_pts`)
  diese Sektion oben „ohne Score-Effekt" → „mit Score-Effekt"
  umschreiben.
- V1-Pfad (`_earliness_pts_v1`) und V1-Konstanten **nicht entfernen**,
  bevor der Version-Schalter wieder ausgebaut wird — sonst kein
  Rollback-Pfad mehr.

### Bug-Verweis

Vor V2: Mittel-Refactor Stufe 1 lief seit ~30.04.2026 mit Logging-only
und lieferte in Top-10 systematisch `earliness_pts = 0` (V1-Sub-Signale
zu eng kalibriert, vor allem `EARLINESS_MAX_CHANGE_5D_PCT = 5 %` schloss
fast jedes Top-10-Setup aus). Conviction-Median lag deshalb dauerhaft
≈ 50 (medium) — Aktions-Pushes fehlten. V2 löst das datenbelegt.

---

## Score-Methodik-Panel UX (Accordion-Redesign)

Seit 16.05.2026 sind die 11 Sektionen des Methodik-Panels als
HTML5-`<details>`-Elemente gebaut. Jede `<div class="info-box">`
wurde zu `<details class="info-box methodology-card">` mit folgender
Struktur:

```html
<details class="info-box info-box--full methodology-card">
  <summary>
    <h4>Titel</h4>
    <span class="method-lead">Kernaussage in 1 Satz</span>
    <i class="method-caret" data-lucide="chevron-down"></i>
  </summary>
  <div class="method-content">
    <!-- bestehender Inhalt, byte-identisch -->
  </div>
</details>
```

**Default-State:**
- **Konfidenz der Scores**: `<details open>` — einzige Sektion mit
  run-frischen Werten (Tier-Stufen pro Score-Klasse).
- **10 andere Sektionen**: default closed.

**Erste Zeile im Panel**: `<p class="methodology-intro">` mit
„Tap eine Sektion zum Aufklappen." — Onboarding-Hinweis.

**CSS-Klassen** in `templates/head.jinja` direkt nach
`.info-box--full`:
- `.methodology-card` (Container, padding-0)
- `.methodology-card>summary` (Tap-Target ≥44 px, flex layout,
  cursor:pointer)
- `.method-lead` (dimmed, .78rem, flex:1)
- `.method-caret` (18 px Lucide-Icon, rotiert bei `[open]`)
- `.method-content` (top-Border als Trenner)

**Verschachtelte `<details>` in Sektion 8 (⚡ KI-Agent)**: das
bestehende `<details class="ki-pro-details">` für Profi-Details bleibt
**innerhalb** des `method-content`-Divs. Doppel-Click-Pattern: User
öffnet die ⚡-KI-Agent-Sektion, sieht Story-Text, kann optional
Profi-Details als Sub-Accordion auch noch erweitern.

**Score-Methodik-Sync-Regel UNVERÄNDERT** — die ZAHLEN/SCHWELLEN/
Texte sind byte-identisch in den `method-content`-Divs erhalten.
Nur die HTML-Struktur (Wrapping mit `<details>/<summary>`) hat sich
geändert. Auto-Generated `_methodology_*_rows`-Variablen sind
unverändert.

**Pflege**: Bei neuer Methodik-Sektion das gleiche Pattern nutzen
(details-summary-content). Default-Closed wenn Inhalt statisch, nur
default-open wenn Werte zwischen Daily-Runs wechseln.

### Schriftgrößen-Skalierung von Container-Paddings

Hintergrund: Schriftgrößen-Schalter setzt `--base-font-size` (13/15/17/19/21
px). Container, deren Inhalt mit Schrift skaliert (font-size in `rem`),
brauchen auch **proportionales Padding** — sonst werden Letzte-Zeile-
Inhalte vom iPhone-Home-Indicator / iOS-Bottom-Overlay überdeckt.

**Pattern für aufklappbare Mobile-Container** (z. B. `.ki-analyse-result`,
`.ki-truncated-notice`):

```css
.aufklappbarer-container{
  padding:0.7em 14px;                                   /* top/sides em */
  padding-bottom:max(3em, env(safe-area-inset-bottom)); /* em + iOS-Floor */
  font-size:.82rem;                                     /* skaliert mit Schrift */
}
```

- `padding-bottom: max(3em, env(safe-area-inset-bottom))` statt fest in px
- **Bei 15 px Schrift** ≈ 45 px (≈ vorheriges Verhalten)
- **Bei 21 px Schrift** ≈ 63 px (skaliert proportional, deckt iOS-Home-Indicator ab)
- iOS safe-area-inset-bottom-Floor garantiert Mindest-Abstand bei Notch-Devices

**Wann _NICHT_ em**: feste UI-Elemente wie `.sb-num{font-size:22px}`
(Score-Zahl) oder `.spark-wrap{max-height:90px}` (Sparkline-Größe)
sollen bewusst nicht skalieren.

**Erweitert 16.05.2026 (PR-Folge nach #179)**: gleicher Fix für die
Detail-Tabelle (`.details-body.open: max-height 1200px → 150em`) und
das News-Panel (`.news-panel: padding 12px 14px → 0.8em 14px`).
Beide Sektionen erscheinen in Top-10-Karten UND Watchlist-Drawer-
Karten — gleiche CSS-Klassen via `_wl_full_card_html`-Regex-Strip,
ein Fix wirkt für beide Card-Typen.

Pattern für aufklappbare Mobile-Container ist damit zementiert. Bei
neuen Container-Klassen mit Toggle-Logik (`.details-body`-artig):
**max-height in em (≥150em Safety-Margin), Padding in em, Sides
in px (Konsistenz)**.

### CSS-Spezifitäts-Scope für `.sb-*`-Klassen

Die `.sb-`-Klassen-Familie wird an zwei strukturell unterschiedlichen
Stellen verwendet:

| Konsument | HTML-Wrapper | Gedachte CSS-Regel |
|---|---|---|
| **Karten-Score-Block** (Top-10 + Watchlist-Drawer) | `<div class="sb-row" data-sb="...">` | `.sb-row .sb-lbl{...}` — Mini-Uppercase-Label (`.58rem`, letter-spaced, dim) |
| **Methodik-Panel-Listen** (Konfidenz-Tabelle, Score-Formel, Datenquellen, ⚡ KI-Agent — 8 `<ul>`-Blöcke) | `<ul class="score-block-list"><li>` | `.sb-lbl{grid-area:label;min-width:0}` — Normal-Größe (`.78rem`, mixed-case, Standard-Kontrast) |

**Pflicht-Regel:** Karten-Score-Block-spezifische CSS muss **immer**
mit `.sb-row`-Parent-Selektor gescoped sein (Spezifität 0,2,0). Sonst
bleed die Mini-Label-Properties (`font-size:.58rem`,
`text-transform:uppercase`, `letter-spacing:.4px`) auf die Methodik-
Tabelle und kollidieren mit den farbigen Tier-Dots (🟢/🟡/🟠/🔴) in
der Konfidenz-Sektion → visuelle Überlappung „Surobust" / „Emittel"
/ „KIheuristisch" auf iPhone bei größerer Schrift.

Identisches Pattern gilt für künftige `.sb-`-Klassen mit Karten-
spezifischer Optik (z. B. `.sb-num`, `.sb-fill` haben heute schon
Wrapper-Spezifität via `.sb-row[data-sb="..."]`-Modifier-Selektoren).

**`.sb-note`-Regel** liegt explizit unter `.score-block-list .sb-note`
(Methodik-Listen-Scope) — heute ist `.sb-note` nicht in Karten-Score-
Blöcken verwendet, der Scope macht Layout-Drift bei späteren Re-Uses
sicher.

**Lesson „CSS-Reste bei Feature-Migration"** (17.05.2026): wenn
Funktionalität migriert oder entfernt wird, **immer auch das
zugehörige CSS prüfen**. Beispiel: Setup-Score-Quick-Sort-Click
wurde irgendwann ins Hamburger-Menü migriert; das CSS-Trio
`.sb-row[data-sb="setup"] .sb-num{cursor:pointer; :hover; :focus-visible}`
blieb aber zurück und suggerierte fälschlich Click-Interaktivität.
Bei jeder Migrations-PR (Feature wandert woandershin oder wird
entfernt): grep nach `cursor:pointer`-/`:hover`-/`:focus-visible`-
Regeln auf den betroffenen Selektoren und mit-aufräumen.

### Methodik-Listen-Layout (CSS-Grid, 16.05.2026)

`.score-block-list li` ist seit Layout-Restrukturierung **CSS-Grid**
statt Flex. Hintergrund: Flex-Layout mit `flex:1;min-width:0` auf
`.sb-lbl` ergab pathologische Schrumpfung — bei langem `.sb-note`-
Inhalt bekam das Label **0 px Slack** (Shrink-Weight = `flex-shrink ×
flex-basis` = `1 × 0`) und der Browser wickelte den Label-Text
zeichenweise neben die Pts-Span. Sichtbares Symptom auf iPhone:
„S" + 🟢 + „robust" → „Surobust" (Line 1 von Label = `S`, danach
Baseline-aligned Pts-Span).

Grid-Layout pro `<li>`:

```css
.score-block-list li{display:grid;
  grid-template-columns:minmax(0, 1fr) max-content;
  grid-template-areas:"label pts" "note note";
  column-gap:8px;row-gap:2px;align-items:baseline;...}
.sb-lbl{grid-area:label;min-width:0}
.sb-pts{grid-area:pts;...}
.score-block-list .sb-note{grid-area:note;min-width:0;text-align:left;...}
```

Resultat: Row 1 hat `[label-flex] [pts-content]` mit pts content-
sized (`max-content`, schrumpft nicht), label nimmt den Rest und
wrapt nur bei echtem Platzmangel. Row 2 hat `[note]` über volle
Breite. Die 7 anderen `.score-block-list`-Blöcke ohne `<sb-note>`
zeigen nur Row 1 — `row-gap:2px` minimal sichtbar.

**Lesson (Layout-Bugs):** Source-Inspektion-Tests sind **notwendig,
nicht hinreichend**. CSS-Source kann grün sein während der Browser
ein pathologisches Computed-Layout rendert. Bei UX-Symptomen mit
Layout-Drift-Verdacht **immer Live-Verifikation auf iPhone vor
PR-Merge** — Mock-Tests sichern Regression der CSS-Source, nicht
der visuellen Output-Korrektheit. Pre-PR-#185-Theorie war
„Spezifitäts-Bleed" — tatsächliches Problem war Flex-Basis-0-Math.
Erst Diagnose-Runde 2 mit Browser-Inspect-Simulation an der
gerenderten `index.html` deckte die Pathologie auf.

**Pattern-Faustregel:** Grid statt Flex für **strukturierte 2D-
Layouts** (mehrere Items in feste Spalten/Reihen). Flex für
**eindimensionale Streams** mit homogenem Wrap-Verhalten. Konfidenz-
Tabelle ist konzeptionell 2D (Label-Pts auf Row 1, Note auf Row 2)
— gehört in Grid.

---

## Score-Methodik-Sync-Regel

Die **Score-Methodik & Filterkriterien**-Sektion in
`generate_report.py:4170+` (gerendert in der Info-Panel-Aufklappbox auf
der Website) **muss synchron mit dem Code bleiben**. Bei JEDER Code-
Änderung, die einen der unten genannten Bereiche berührt, wird die
Sektion **im selben Commit** mit aktualisiert — **ohne dass der User
explizit darum bittet**.

### Betroffene Bereiche

- **Filter-Schwellen**: `MAX_MARKET_CAP_B`, `MIN_SHORT_FLOAT`, `MIN_PRICE`, `MIN_REL_VOLUME`, `INTL_SCREENING_*`, manuelle Watchlist-Bypass-Logik
- **Score-Komponenten + Punkte**: `score()` Fall 1 / Fall 2 (Struktur/Katalysator/Timing-Gewichte), `_compute_sub_scores()` Sub-Score-Caps (`SUB_STRUCT_MAX`, `SUB_CATALYST_MAX`, `SUB_TIMING_MAX`)
- **Boni / Malus**: `COMBO_BONUS`, `SCORE_TREND_BONUS/MALUS`, `AGENT_BOOST_*`, `SQUEEZE_HIST_MALUS_*`, `FLOAT_TURNOVER_PTS_*`, `GAP_PTS_*`, `RS_SPY_PTS_MAX`
- **Monster-Score-Logik**: `apply_monster_score()` Faktoren (×1.20 / ×0.80 / neutral), Cap 100
- **KI-Agent-Boni**: StockTwits-Skala, RVOL High/Velocity, UOA Vol/OI + Call/Put, Gamma Squeeze, Perfect-Storm-Multiplikator, News-Decay-Gewichte, Insider-Punkte, FINRA-SSR
- **Push-Trigger**: `ANOMALY_*`-Schwellen (RVOL, UOA, Score-Sprung, Gap+Hold-Combo, Perfect Storm), `EARNINGS_IMMEDIATE_*`, `EXIT_*`-Trigger
- **Datenquellen**: neue API, entfallene Quelle, Provider-Wechsel (Yahoo, Finviz, FINRA, yfinance, Stockanalysis, EarningsWhispers, Sektor-ETFs, StockTwits, ntfy.sh, OpenInsider, SEC, FDA RSS, Anthropic Claude)

### Automatik-Workflow

1. **Diagnostizieren** ob die Code-Änderung die Methodik berührt (Liste oben).
2. **Identifizieren** der betroffenen Zeile(n) in der Sektion (`<li>`-Einträge in den vier `info-box`-Blöcken: Filterkriterien, Score-Formel, Datenquellen, ⚡ KI-Agent).
3. **Anpassen** im selben Commit — Zahlen, Komponenten-Listen, Boni-Reihenfolge, Push-Trigger entsprechend dem neuen Code-Stand.
4. **User nicht explizit fragen** — die Sync ist Pflicht-Bestandteil jedes Methodik-relevanten Commits.
5. **Commit-Body** kurz erwähnen: „Methodik-Sektion aktualisiert" (oder Detail welche Zeile betroffen ist), damit beim Review nachvollziehbar ist.

### Negativliste (kein Sync nötig)

- Reine Refactorings ohne Verhaltensänderung (z. B. Helper extrahieren, Funktion umbenennen)
- Frontend-CSS / Layout-Tweaks
- Workflow-File-Änderungen, die keine Code-Logik betreffen
- Bug-Fixes, die nur das dokumentierte Verhalten herstellen (ohne Schwellen zu ändern)
- Test-/Smoke-Code

### Auto-Generation für Score-Komponenten-Caps (seit 10.05.2026)

Die **Score-Formel-Box** (drei Sub-Score-Listen Struktur / Katalysator /
Timing) wird seit Code-Hygiene Punkt 5, Schritt 1 aus `config.py`-
Konstanten auto-generiert. Bei einer neuen oder geänderten Sub-Score-
Komponente:

- Punkt-Cap in `config.py` ergänzen (Naming: `SUB_<SIGNAL>_DISPLAY_PTS_MAX`,
  bei elif-Buckets `..._LOW`/`..._HIGH`).
- Tupel-Eintrag in der entsprechenden `methodology_*_rows`-Liste
  (`generate_report.py`) referenziert die Konstante per f-String —
  **kein manuelles Pflegen des Display-Werts mehr nötig**.

**Weiterhin manuell synchron** zu halten:

- Filter-Schwellen-Box (Filterkriterien)
- Boni / Malus / Monster-Score-Box (hardcodierte Werte +5 / ±3 / ×1.05 / −3/−5)
- ⚡ KI-Agent-Box

**Datenquellen-Liste — seit 02.06.2026 NICHT mehr voll-manuell, sondern
hybrid (Label-Map manuell, Status dynamisch):** Die Liste wird in
`_datasource_rows_html` (generate_report.py) **dynamisch** aus
`config.DATASOURCE_LABELS` (kuratierte Anzeige-Texte) + dem Liveness-Status
(`health_check.provider_liveness` über `provider_health.jsonl` + ENABLED-
Flags) generiert. Tote Quellen erscheinen automatisch als „(aus)" (config-
Flag False) bzw. „(aktuell keine Daten)" (Provider verstummt / N-in-Folge-
Fail). **Pflege:** bei neuer/entfallener Quelle nur den Eintrag in
`DATASOURCE_LABELS` ändern (Tuple `(anzeige_text, provider_keys, flag_name)`)
— der Status pflegt sich selbst. Quellen OHNE Provider-Key (static: Claude
Haiku, FDA RSS, FINRA Daily SSR, ntfy, Insider) sind immer „live" (kein
Tot-Signal verfügbar). Vollständig entfernte Quellen (z. B. Sektor-ETFs,
16.05.2026) gehören GANZ aus der Map, nicht als „stale". Fail-soft:
fehlendes/unlesbares `provider_health.jsonl` → statische
`_DATASOURCE_FALLBACK_HTML`. REIN ANZEIGE, kein Score-/Filter-Effekt.

Drift-Schutz für die Sub-Score-Caps ist damit strukturell gesichert,
solange `score()` und `_compute_sub_scores()` mit den gleichen
Konstanten arbeiten.

**AST-Sync-Test (seit 17.05.2026, erweitert um DRIVER_CLASSIFICATIONS)** —
`scripts/mock_test_score_multiplier_sync.py` prüft per AST-Inspektion,
dass jeder `SUB_*_DISPLAY_PTS_MAX`-Wert tatsächlich als Multiplier an
**drei Stellen** vorkommt: `score()`, `_compute_sub_scores()` UND
`DRIVER_CLASSIFICATIONS` (Driver-Breakdown-Single-Source-of-Truth).
Wenn jemand eine Konstante ändert ohne den hartcodierten Multiplier
an einer der drei Stellen mitzupflegen, schlägt der Test mit klarer
Drift-Meldung an. Test ist **drift-resistent**: liest aktuellen
Konstanten-Wert zur Laufzeit (keine hartcodierten Erwartungs-Werte
im Test). Akzeptiert sowohl int-Literale (`* 32`) als auch
Konstanten-Lookups (`* SUB_X_DISPLAY_PTS_MAX`) — zukunftssicher für
eine eventuelle Option-A-Migration auf reine Konstanten-Binding.

Zusätzlich prüft der Test:
- `FLOAT_WEIGHT == SUB_FLOAT_SIZE_DISPLAY_PTS_MAX` (redundante
  Konstanten dürfen nicht auseinander driften).
- Vollständigkeit: jede `SUB_*`-Konstante muss in mindestens einer
  der drei Stellen als Multiplier auftauchen — sonst ungenutzte
  Konstante zum Aufräumen.
- Catalyst-Werte (`SUB_EARN_NEAR_PTS`, `SUB_EARN_MID_PTS`,
  `SUB_INSIDER_PTS`) tauchen als hartcodierte Floats in den Driver-
  Weights auf.

**Präzise Lambda-Walker-Extraktion:** der DRIVER_CLASSIFICATIONS-
Walker erntet pro `weight`-Expression nur die unmittelbaren Multi-
plikator-Werte (BinOp-Mult-Operanden in Lambda-Bodies), **nicht**
beliebige `int`-Werte im Subtree. Damit werden Display-Only-Caps in
`min(..., 10.0)`-Inner-Args ignoriert — verhindert Falsch-positiv
wenn z. B. SUB_INSIDER_PTS=10 zufällig mit RSI-Cap-Wert 10 kollidieren
würde. Ausnahme: Float-Größe-Weight ist `lambda s: _fs_weight(...)`
mit `* 8` im Helper-Body — nicht sichtbar via DRIVER_CLASSIFICATIONS-
Walk, dafür durch Test #03 (`_compute_sub_scores` Z. 3637) abgedeckt.

Bei neuer `SUB_*_DISPLAY_PTS_MAX`-Konstante: Test-Eintrag in
`required_constants`-Liste in `mock_test_score_multiplier_sync.py`
ergänzen (Test #1, #3 oder #6 je nach Pfad).

### Bedingte Boni — Display-String muss Pfad-Vielfalt zeigen (10.05.2026)

Eine Komponente kann mehrere Punkt-Pfade haben (Standard-Wert UND
Bonus-Bedingung). Der Methodik-Display-String muss **alle aktivierbaren
Maxima** zeigen, sonst unterschätzt er den tatsächlichen Score-Beitrag.

Beispiele aktuell wirksam:

- **SI-Trend** (Struct): `5 Pkt (7 bei Beschleunigung)` — Sub-Score-Cap
  ist 5, aber `score_bonus()` addiert on-top 7 bei `si_accelerating=True`.
- **Agent-Boost** (Boni-Box): `×1.05–1.15 (je KI-Score-Stufe)` — nicht
  nur `×1.05`, sondern Bandbreite.

Pflege-Regel: bei jeder neuen oder geänderten Acceleration-/Multiplikator-
Logik den Display-String entsprechend ergänzen, nicht nur den Standard-
Wert zeigen.

Vollständig in der Boni-/Malus-Box gelistet (Stand 10.05.2026):

- **Kombinations-Bonus** (`COMBO_BONUS = 5`).
- **Score-Trend** (`SCORE_TREND_BONUS = 3`).
- **Agent-Boost** (`apply_agent_boost`, ×1.05–1.15).
- **FINRA Trend-Up Bonus** (`score_bonus()`, +5 / +7 bei Beschleunigung).
- **Historischer Squeeze** (`SQUEEZE_HIST_MALUS_30D / _90D`).
- **Late-Runner-Penalty** (`apply_late_runner_penalty`, ×0.85).

Im Zweifel: lieber Sync mit kurzem Hinweis im Commit-Body als Drift-Risiko.

---

## Score-Konfidenz-Stufen (Stufe 1, rein anzeigend)

> **⚠ ÜBERHOLT durch den Single-Source-Umbau (21.07.2026).** Die unten
> beschriebene Ein-Stufen-Logik (`robust`/`mittel`/`provisorisch`/
> `heuristisch` aus `compute_score_confidence`) hatte zwei Wahrheitsquellen
> für „Score-Vertrauen" (Panel-Stufe **+** die Karten-Badges aus
> `SCORE_STATUS_LABELS`), die drifteten — Setup zeigte im Panel „🟢 robust",
> auf der Karte aber „unvalidiert" (das Panel-`robust` maß in Wahrheit nur
> Datenmenge + eine hartcodierte `has_auc=True`-Annahme, die dem 30.06.-
> Befund AUC ~0.40 widersprach). **Jetzt gilt:**
> - **Eine** Validierungs-Wahrheit: `config.SCORE_STATUS_LABELS`
>   (`status` + `status_date` + `review_by`) — dieselbe Quelle für Panel,
>   Karten-Badges (PR B) und Karten-Wasserzeichen (`_conf_class`).
> - `compute_score_confidence` liefert **nur noch die Daten-Dimension**
>   (`n` gereift + `data_tier` groß/mittel/klein/keine) — KEINE Validierungs-
>   Stufe, kein `has_auc`, kein `robust` (Wort als Validierungs-Urteil
>   retired). Das Panel zeigt beide Dimensionen sichtbar getrennt
>   („🔴 unvalidiert" · „Datenbasis: n=… (…)").
> - Der Panel-Timestamp stempelt ehrlich nur die Daten-Dimension; jede
>   Status-Zeile trägt ihr eigenes `status_date`.
> - Karten-Wasserzeichen (`_conf_class`) spiegelt jetzt den VALIDIERUNGS-
>   Status: solange kein Score `validated: True` trägt, wird er gedimmt —
>   heute also alle vier (Setup nicht mehr scheinbar-vertrauenswürdig).
> - **Status-Drift-Wecker** (`status_review_reminder.py`, im täglichen
>   Daily-Run): erinnert per ntfy an fällige `review_by`-Termine
>   (gedrosselt via Montag-+postclose-Gate). Ändert nichts, erinnert nur.
> - **Pflege = EINE Liste**: bei jedem Re-Test-Befund `SCORE_STATUS_LABELS`
>   anpassen (status + status_date + review_by). Der Wecker meldet Fälliges.
>
> Der historische Abschnitt darunter bleibt als Kontext stehen.
>
> **Teil B (13.11.2026, Anzeige):** das Panel zeigt nach den sechs Scores die
> Befund-Zeilen aus `config.SCORE_STATUS_EXTRA_ROWS` (Paper C, H-I blau, H-G/H-K
> „Unklar“ grau); Kennzahlen kommen zur Render-Zeit aus `eval_results.jsonl`
> (`eval_ref`), die Kopfzeile zählt Tests/Belege dort (Platzhalter in
> `VALIDATION_SUMMARY_TEXT`). Dazu eine explorative Zeile ohne Status-Punkt
> (`K1_EXPLORATIVE_ROW`, „explorativ, 1 Fenster“). Inst-Beteiligung auf der Karte
> neutral mit Hinweis (`INST_OWNERSHIP_HINT`, Helfer `_inst_row_html`). GRÜN bleibt
> unvergeben. Test `scripts/mock_test_display_teil_b.py`.

Externe Methodik-Bewertung: solange Live-Datenmenge klein ist (heutige
Validierungs-Diagnose 13.05.2026: n=78 für Earliness V2), soll das
Tool transparent kommunizieren, **wie belastbar** die Scores
statistisch sind. Stufe 1 zeigt **eine** qualitative Konfidenz-Stufe
pro Score-Klasse im Methodik-Panel — keine Anzeige auf der Karte,
keine Score-Berechnungs-Beeinflussung.

### Vier Stufen (qualitativ, nicht prozentual)

Bewusste Wahl gegen prozentuale Anzeige — verhindert das
„85 %-Garantie"-Missverständnis.

| Stufe | Emoji | Bedeutung | Trigger |
|---|---|---|---|
| **robust**       | 🟢 | > 500 Backtest-Datenpunkte mit Returns + AUC-Test belegt | Setup-Score (heute n≈1200) |
| **mittel**       | 🟡 | 50–500 Datenpunkte mit AUC, oder ≥ 500 ohne AUC | Earliness V2 (heute), Monster-Score (Komposition) |
| **provisorisch** | 🟠 | 1–50 Datenpunkte mit AUC | (heute keine — Übergangs-Stufe nach Schema-Erweiterung) |
| **heuristisch**  | 🔴 | Keine Validierung, rein theoretisch zusammengesetzt | Conviction, KI-Score, Exit-Druck heute |

### Aktuelle Stufen pro Score (Stand 14.05.2026)

| Score | Tier | n | Anmerkung |
|---|---|---:|---|
| Setup-Score | 🟢 robust | ~1200 | Backtest-Bucket-Auswertung gegen `return_10d` |
| Earliness V2 | 🟡 mittel | 78 | Mann-Whitney-U 13.05.2026 (AUC 0.77); Re-Test in 14–30 d via Trend-Logging (PR #142) |
| Monster-Score | 🔴 heuristisch | 0 | unvalidiert — 30.06. AUC 0.76→0.51 kollabiert, kein belegter Prädiktor (Aggregations-Anzeige Setup × KI-Boost) |
| KI-Score | 🔴 heuristisch | 0 | Wirkt nur als Boost-Multiplikator ×1.05–1.15 |
| Conviction | 🔴 heuristisch | 0 | Keine Backtest-Persistenz; Komponenten-Konfidenz (Stufe 2) erst nach Schema-Erweiterung |
| Exit-Druck | 🔴 heuristisch | 0 | Closed-Trades-Snapshot-Schema offen |

### Implementations-Architektur

- **Berechnung**: `compute_score_confidence(backtest_history)` in
  `generate_report.py`. Pure Funktion — kein State, kein I/O,
  Stichprobe ist die übergebene `backtest_history`-Liste.
- **Modul-State**: `_SCORE_CONFIDENCE: dict` (analog `_FX_USD_EUR`).
  Gesetzt in `main()` direkt vor `generate_html` via
  `globals()["_SCORE_CONFIDENCE"] = compute_score_confidence(...)`.
- **HTML-Render**: `_score_confidence_rows_html(confidence)` baut die
  `<li>`-Liste für das Methodik-Panel. Bei leerem Snapshot →
  Hinweis-Zeile statt Crash.
- **Persistenz**: `app_data.json["score_confidence"]` — Frontend kann
  später Stufe 2 (Tooltip auf Conviction-Pill) daraus rendern.
- **Schwellen in `config.py`**: `SCORE_CONFIDENCE_N_ROBUST = 500`,
  `_N_MITTEL = 50`, `_N_PROVISORISCH = 1`,
  `_MAX_AGE_DAYS = 14` (Stale-Hinweis).
- **CI-Lint**: `scripts/lint_score_confidence_isolation.py` erzwingt,
  dass die Konfidenz NICHT in Score-Berechnungs-Pfaden gelesen wird.

### Phase 2 — Hybrid-Wasserzeichen auf der Karte (16.05.2026, live)

Macht die Konfidenz-Stufe pro Score-Klasse direkt auf jeder Top-10-
und Watchlist-Drawer-Karte sichtbar — **ohne neue Farben, ohne
Lesbarkeits-Verlust**.

**Design-Prinzip:** subtiles Dimming (nur opacity 1.00 / 0.85) plus
Unterstreichungs-Form als visuelle Hauptarbeit. Gepunktete Linie ist
im Webdesign etabliertes Signal für „Tooltip verfügbar / fragliche
Angabe" (analog Rechtschreibprüfung in Word). **Color-Blind-safe** —
kein Farb-Code, nur Opacity + Form-Code.

| Tier | CSS-Klasse | Opacity | Unterstreichung | Cursor |
|---|---|---:|---|---|
| robust | `.sb-conf-robust` | 1.00 | keine | default |
| mittel | `.sb-conf-mittel` | 0.85 | keine | default |
| provisorisch | `.sb-conf-prov` | 0.85 | durchgehend dünn | help |
| heuristisch | `.sb-conf-heur` | 0.85 | gepunktet | help |

CSS lebt in `templates/head.jinja` direkt nach den bestehenden
`.sb-*`-Klassen (~Z. 1019).

**Helper `_conf_class(score_class)`** in `generate_report.py` liest
aus dem Modul-State `_SCORE_CONFIDENCE`, liefert `(css_class, title,
aria_label)`. Bei tier=robust sind `title` und `aria_label` leer →
das HTML bekommt keine unnötigen Attribute. Sonst:

- `title="Konfidenz: heuristisch — Wirkt nur als Multiplikator ×1.05–1.15"`
- `aria-label="Konfidenz heuristisch"`

Fallback bei leerem `_SCORE_CONFIDENCE` oder unbekannter Stufe →
`heuristisch` (konservativ, signalisiert „nicht-validiert" statt
fälschlich Vertrauen). Doppelte Anführungszeichen in `note` werden
zu Single-Quotes konvertiert — schützt die `title="..."`-Attribut-
Syntax.

`_score_block_inner_html` wendet die Klasse auf **alle 4 sb-num-
Spans** an (Conviction / Setup / Monster / KI). Watchlist-Drawer-
Karten erben über `_wl_full_card_html` (regex-Stripping, gleiche
Render-Funktion).

**Verhältnis zum CI-Lint** `lint_score_confidence_isolation.py`:
`_score_block_inner_html` und `_conf_class` sind **Render-Funktionen**,
nicht in `_FORBIDDEN_FUNCS`. Konfidenz darf in Render-Pfaden gelesen
werden — verboten ist nur die Score-/Conviction-Berechnung selbst.

**Phase-2-Wiedervorlagen (jetzt umgesetzt):**

- Konfidenz pro Score-Row sichtbar ✓
- Tooltip mit Note ✓
- Color-Blind-sicher ✓

### Nicht in Phase 2 (Folge-PRs)

- **Auto-Hochstufung Earliness** nach 14–30 d Live-Daten:
  `compute_score_confidence` muss dann den Trend-Logging-AUC-Wert
  aus `backtest_history.{backtest_schema_version: 4}` rechnen.
  Aktuell ist die Earliness-Stufe **hartkodiert** auf `mittel` mit
  Hinweis auf den Re-Test-Termin.
- **Validierungs-Auto-Refresh**: bei Stale (≥ `MAX_AGE_DAYS`)
  Hinweis „Konfidenz-Daten veraltet". Logik im Frontend, nicht jetzt.
- **Conviction-Komponenten-Aufschlüsselung im Tooltip**: Conviction-
  Component-Konfidenz (Setup-Anteil vs. Earliness-Anteil) als
  Detail-Tooltip. Erfordert Conviction-Backtest-Persistenz, die
  heute noch fehlt.

### Pflege

- Tier-Schwellen-Anpassung: in `config.py`. Code-Logik liest rein
  über Konstanten.
- Bei neuem Score: `compute_score_confidence`-Return-Dict ergänzen
  + `_score_confidence_rows_html`-`_labels` ergänzen + CLAUDE.md-
  Tabelle oben ergänzen.
- Bei Aufnahme eines neuen Backtest-Schemas, das Conviction-Werte
  persistiert: hardgecodete Heuristik-Stufe für Conviction durch
  Auswertungs-Helper ersetzen.

---

## Navigation (Hamburger-Drawer, universal)

Der Header (`<header class="app-hdr">`) ist `position:sticky;top:0` mit
`padding-top: env(safe-area-inset-top)` für iPhone-Notch. Beim Scrollen
über 5 px setzt JS die Klasse `.scrolled` (dezenter Box-Shadow als
visuelles Feedback). **Identisches Verhalten auf allen Breakpoints** —
Hamburger + Drawer auch auf Desktop, kein zweites Layout. Drawer-Breite
280 px mobile, 320 px ≥ 768 px (`@media`-Override). Desktop-Header-Layout
in einer Zeile: Title (links) | Timestamp (zentriert) | Hamburger (rechts);
auf Mobile wraps der Timestamp in Reihe 2.

### Struktur

- **Hamburger-Button** (`#hamburger-btn`, 44×44 Touch-Target) rechts in
  `.hdr-main`, ersetzt die alten Action-Tile-Blöcke `.hdr-btns` +
  `.hdr-icons`. Icon togglet zwischen `data-lucide="menu"` und `="x"`.
- **`.menu-drawer`** (280 px mobil / 320 px ≥768 px) fährt von oben
  rechts ein (`transform:translateY(-110%)` → `translateY(0)`).
- **`.menu-overlay`** (Backdrop) schließt bei Tap.
- **ESC-Taste** schließt ebenfalls.

### Menü-Inhalt (Reihenfolge fix)

| Position | Icon | Aktion |
|---:|---|---|
| 1 (Primär, cyan) | `refresh-cw`    | `reloadPage()` |
| 2 | `calculator`     | `triggerWorkflow()` |
| 3 | `zap`            | `triggerKiAgent()` |
| 4 | `bar-chart-3`    | `scrollToBacktesting()` (öffnet `#bt-section` + scroll) |
| 5 | `book-open`      | `scrollToMethodology()` (öffnet `details.info-panel` + scroll) |
| 6 | `arrow-up-down`  | Score-Sortierung-Submenu (Setup ✓ / KI ✓ / Conviction ✓) |
| 7 | `message-circle` | `toggleChat()` |

**Footer-Reihe** (4 Utility-Buttons): `minus` (A−) · `plus` (A+) ·
`settings` · `moon`/`sun` (Theme-Toggle).

**Token-Reset bewusst NICHT im Footer** — `rotate-ccw`-Icon (Refresh-
Pfeil) wurde von Usern für Reload mistappt → Token wurde versehentlich
gelöscht. Reset bleibt über das Settings-Panel zugänglich
(`clearGhToken`-Link). Zusätzlich hat `resetToken()` einen
`confirm()`-Dialog bekommen, falls die Funktion künftig wieder von
irgendwo getriggert wird.

### Score-Sortierung-Submenu

Auswahl persistiert in `localStorage['squeeze_sort_mode']` (unverändert
zur alten Logik). Drei Optionen: `setup` (Default) / `ki` / `conviction`.
Die frühere vierte Option `monster` ist entfernt (Easy-Entscheid
24.10.2026, Monster-Score von den Karten genommen) — ein weiterhin im
localStorage stehender Alt-Wert `monster` fällt fail-soft auf `setup`
zurück (`_SORT_VALID.indexOf('monster')` liefert `-1`). `_applySortMode(mode)`
aktualisiert zusätzlich:
- `#menu-sort-check-setup` / `#menu-sort-check-ki` / `#menu-sort-check-conviction` (`visibility`)

Submenu-Toggle schließt **nicht** den Drawer — Auswahl ist eine Aktion
INNERHALB des Sub-Menüs. Nach `selectSortMode()` schließt sich das
Submenu, der Drawer bleibt offen.

### Lucide-Icons

CDN: `<script src="https://unpkg.com/lucide@latest" defer>` in
`templates/head.jinja`. Icons via `<i data-lucide="name"></i>`. Aufruf
`lucide.createIcons()` an drei Stellen:
- `DOMContentLoaded`-Event
- `load`-Event (für Fall, dass CDN bei DOMContentLoaded noch nicht da)
- Nach jeder dynamischen Icon-Manipulation (z. B. Hamburger
  `menu`↔`x`-Toggle in `_setMenuOpen`)

Styling: `stroke-width:2`, Größe via Container (`.menu-icon-box i {width:18px}`,
`.hamburger-icon {width:24px}`). Farbe via `currentColor` von Parent.

### Wochenend-Banner

`#non-trading-banner` einzeilig: `⚠️ {reason} — Nächster US-Handelstag:
{date}`. Daten-Quelle-Hinweis impliziert, nicht mehr explizit.

### Bestehende Funktionen unverändert

`reloadPage()`, `triggerWorkflow()`, `triggerKiAgent()`, `toggleChat()`,
`changeFontSize()`, `setSortMode()`, `toggleSettings()`, `resetToken()`,
`toggleBacktesting()` werden vom Drawer aufgerufen, sind aber nicht
umbenannt — Rückwärtskompatibilität für direkte Aufrufer (Polling-Code
etc.). `toggleTheme()` bleibt definiert, ist aber aktuell nicht im
Drawer verlinkt; `theme-btn`-Lookups sind defensive (`if (tb)`).

---

## v1/v2 Render-Pfad

Es existieren zwei Render-Pfade für die HTML-Generierung — **v2 ist
nicht autark** und delegiert am Ende an v1.

- **v1** = f-String in `_card()` + `generate_html_v1()` (Outer-Page).
- **v2** = `templates/card.jinja` via `generate_html_v2()` — rendert
  **nur** die Karten-Snippets und schleust sie als `cards`-Key in
  v1's Context ein. Die letzte Zeile von `generate_html_v2()` ist
  `return generate_html_v1(stocks, report_date, _ctx=ctx_v2)` — die
  komplette umschließende Seite (Header, Watchlist-Section,
  Backtesting, Chat-Glue, JS, Footer) kommt weiterhin aus v1.
- Zusätzlich ruft `_wl_full_card_html()` direkt `_card(0, s)` auf und
  post-processed das HTML mit Regex-Stripping — der Watchlist-Drawer
  hängt also ebenfalls am v1-Pfad.

**Wer v1 löscht, killt v2 mit.** Eine vollständige Migration zu
reinem Jinja erfordert drei Schritte in einem Zug:

1. `templates/page.jinja` für die Outer-Page anlegen (Header,
   Watchlist-Section, Backtesting, Chat-Glue, JS, Footer aus v1's
   f-String herauslösen).
2. `_wl_full_card_html()` ohne Regex-Stripping neu aufbauen
   (eigene `wl_card.jinja` oder direkter Python-HTML-Zusammenbau aus
   dem Card-Context).
3. `generate_html_v2()` autark machen — kein
   `return generate_html_v1(...)` mehr.

Erst danach v1 entfernen. `JINJA_RENDER_TEST` muss vorher die
Outer-Page mit byte-vergleichen können — aktuell deckt der Test nur
die Karten-Snippets ab. Ein prominenter Architektur-Anker direkt vor
`generate_html_v2()` in `generate_report.py` wiederholt diese
Hinweise im Code.

---

## Live-Quote-Polling (Cloudflare-Worker-basiert)

Watchlist-Drawer und expandierte Top-10-Karten pollen Preis + Tages-
gewinn live alle **15 Sekunden** aus yfinance. Datenpfad:

```
Browser  ──GET QUOTE_PROXY_URL?ticker=DMRC──▶  Cloudflare Worker  ──▶  Yahoo v8 chart
   ▲                                                  │
   └────── JSON {ticker, price, change, …} mit CORS ──┘
                  + Edge-Cache 10s
```

**v8 statt v7:** Yahoo verlangt seit Mai 2026 für den v7-Quote-
Endpoint einen Crumb-Auth-Token (HTTP 401 ohne). v8-Chart ist
öffentlich, liefert `meta.regularMarketPrice` + `meta.chartPreviousClose`
— daraus rechnet der Worker `change_abs` und `change` (Tages-Prozent).

**Single-Ticker pro Request:** v8 ist nicht batch-fähig. Mehrere
Tickers parallel = Frontend macht `n` separate Fetches in `Promise.all`
(typisch 1 Fetch pro offenem Drawer / aufgeklappter Top-10-Karte).

### Setup (User-Action, einmalig)

1. `cloudflare/quote-proxy/README.md` durchlesen
2. `wrangler login` + `wrangler deploy` aus `cloudflare/quote-proxy/`
3. Worker-URL kopieren (z.B. `https://quote-proxy.<account>.workers.dev`)
4. Repo-Secret `QUOTE_PROXY_URL` setzen
5. Nächster Daily-Run injiziert die URL als JS-Konstante in `index.html`

Bei leerem `QUOTE_PROXY_URL` ist `_startQuotePoll` no-op — Frontend
bleibt funktional, eingebrannte Werte bleiben sichtbar (kein UI-Bruch).

### URL-Sanitize

`_qp_raw` aus ENV wird gegen
`^https://[A-Za-z0-9.\-]+(/[A-Za-z0-9._\-/]*)?$` validiert. Pfad und
Subdomain erlaubt, aber **kein Query/Anker** (Polling hängt
`?symbols=…` selbst an). Max 256 Zeichen.

### DOM-Patches

`_quotePatchScope(scope, ticker, price, change)` überschreibt
(Argument `change` = Tages-Prozent, kommt 1:1 aus dem Worker-Feld
`change`):

- **Preis**: alle `.price-tag` im scope (Top-10-Header + Drawer-Header)
- **Momentum-Box**: `.metric-box` mit `.m-lbl=Momentum` (`.m-val`-Inhalt
  ersetzen, `change_5d`-Sub-Span konservieren — identische Logik zu
  `_patchWlMomentumLive`)

Andere Felder (Score, RVOL, DTC, Float, SI-Trend) bleiben eingebrannt
— Polling deckt nur die zwei Echtzeit-relevanten Felder ab.

### Lifecycle

| Konsument | Open-Trigger | Close-Trigger |
|---|---|---|
| **Watchlist-Drawer** | `wlExpand(ticker, btn)` mit `opening=true` → `_startQuotePoll(body, ticker)` | `wlExpand` mit `opening=false` → `_stopQuotePoll(ticker)` |
| **Top-10-Karte** | `toggleDetails(id)` mit neuem `open=true` → `_startQuotePoll(card, ticker)` (Live-Dot wird lazy in `.score-block` injiziert beim ersten Open) | `toggleDetails(id)` mit `open=false` → `_stopQuotePoll(ticker)` |

`_quotePollers: Map<ticker, {intervalId, scope}>` — pro Ticker genau
ein Eintrag. Doppel-Open für denselben Ticker stoppt zuerst den
bestehenden Poller, dann startet einen neuen (verhindert
verwaiste Intervalle).

### visibilitychange-Handling

Globaler `visibilitychange`-Listener (lazy via
`_ensureQuoteVisibilityHook`):

- Tab wird **hidden** → alle aktiven Intervalle gestoppt, Indikatoren
  auf `paused` (gedimmtes Grün).
- Tab wird wieder **visible** → sofortiger Fetch + neues Intervall pro
  Eintrag in `_quotePollers`.

Das deckt Tab-Wechsel, Browser-Background, iPhone-Lock-Screen ab —
kein Hintergrund-Verkehr im inaktiven Tab.

### Live-Indikator (`.quote-live-dot`)

8-px-runder Dot, drei Zustände (CSS in `templates/head.jinja`):

| Klasse | Farbe | Bedeutung |
|---|---|---|
| (default, kein Modifier) | `#475569` | Polling noch nicht gestartet / inaktiv |
| `.quote-live-on` | `#22c55e` + Pulse-Animation 2s | Polling aktiv, letzter Fetch erfolgreich |
| `.quote-live-stale` | `#94a3b8` static | Worker/Yahoo nicht erreichbar — eingebrannte Werte stehen sichtbar |
| `.quote-live-paused` | `#22c55e` opacity 0.4 | Tab inaktiv, Polling pausiert |

Bei Fetch-Fehler **kein Toast** (Spec — Push-Müll vermeiden), nur
Indikator-Update.

### Worker-Code

Lebt in `cloudflare/quote-proxy/`. Single-Source-of-Truth für die
Yahoo-Backend-Mapping-Logik:

- `worker.js`: Fetch-Handler, CORS-Allow-List (default
  `https://easywebb911.github.io`), Edge-Cache 10s, max 10 Symbole
  pro Request.
- `wrangler.toml`: minimal-config; account_id auto via `wrangler
  login`, Custom-Domain optional.
- `README.md`: Deploy-Schritte, Free-Tier-Quota-Check, Fail-Modes.

### Quoten-Rechnung

Cloudflare-Workers-Free: 100 000 Req/Tag.
- 1 Drawer × 4 Polls/min × 60 min × 24 h = **5 760 Req/Tag**.
- 4 parallele Drawer × 24 h = **23 040 Req/Tag** — entspannt im Limit.
- Yahoo selbst: Edge-Cache 10s reduziert Backend-Load drastisch
  (Symbol-Sets sind sortiert+dedupliziert für höhere Hit-Rate).

### Pflege

- Bei Schema-Änderung der Worker-Response (`{ticker, price, change,
  change_abs, volume, market_state, prev_close, ts}`): gleichzeitig
  `_quoteFetchOnce` (Browser-Reader) und `worker.js` (Server-Mapper)
  anpassen. Tests in `scripts/mock_test_quote_polling.py` decken
  beide Seiten ab.
- Bei Yahoo-Endpoint-Break (z.B. `chart.result[0].meta` weg): Worker
  antwortet `HTTP 502 yahoo_no_meta`, Frontend zeigt
  `.quote-live-stale` — kein UI-Crash. Diagnose via `wrangler tail`.
- Bei zusätzlichen Live-Feldern (z.B. RSI live): NICHT in dieser
  Architektur — RSI braucht historische Bars, nicht echtzeit-snap.
  Eigener Pfad notwendig.
- Score-Methodik-Sync ist **nicht betroffen** — reines Frontend-
  Anzeige-Feature, keine Score-/Filter-Logik berührt.

---

## Health-Check (Phase 1 — State-Invariants)

Frühwarnsystem für stille Datenausfälle. Pipeline-Code läuft grün,
aber das geschriebene Artefakt verhält sich falsch (Bug-Klasse PR #119
score_history-Pruning, KI-Score-Drift 14.05.2026). Spec ist
**Single-Source-of-Truth** in ``docs/health_check_spec.md`` — diese
Sektion ist nur ein CLAUDE.md-Anker auf das Doku-File.

### Architektur (Phase 1)

- **Modul:** ``health_check.py`` im Repo-Root (analog
  ``score_inflation_log.py``, ``push_history.py``).
- **Persistenz:** ``health_check_log.jsonl`` (append-only, JSONL,
  ``HEALTH_CHECK_CUTOFF_DAYS = 30`` Tage Prune). Atomic
  ``tmp + os.replace``-Write beim Pruning; kaputte Zeilen bleiben
  erhalten.
- **Schema-Marker:** ``schema_v: 1`` pro Eintrag.
- **Alarm-Modus:** silent Logging — kein Push in Phase 1. Phase 3
  liest die Datei und sendet Daily-Digest (08:47 UTC, separater
  Workflow).
- **Hook-Points:** Ende ``main()`` in ``generate_report.py`` (nach
  ``process_exit_signals``) und Ende ``main()`` in ``ki_agent.py``
  (nach ``save_state``). Fail-soft via ``run_and_record`` —
  Daily-Run/KI-Agent crashen nie wegen Health-Check.

### 17 State-Invariants (Phase 1 S1–S7 + S8 ab 16.05. + S9–S13 + S14 + S15 ab 06.11. + S16 ab 08.11. + S17 ab 13.11.)

Voller Detailtext + Schwellen-Tabelle in
``docs/health_check_spec.md``. Hier nur Kurz-Übersicht. **Lauf-Kontext:**
S2/S3/S6/S8/S14 laufen in BEIDEN Pfaden (Daily-Run + ki_agent-Tick), alle
übrigen nur im Daily-Run (``if not ki_agent_only``).

| ID | Severity | Lauf | Was wird geprüft |
|----|----------|------|------------------|
| S1 | crit | Daily | ``score_history.json`` hat heutigen Eintrag pro Top-10-Ticker |
| S2 | crit | beide | ``app_data.setup_scores`` hat ≥ ``HEALTH_CHECK_S2_MIN_TICKERS`` (8) Tickers |
| S3 | crit | beide | Aktive Positionen haben ``current_price != None`` |
| S4 | warn | Daily | ``backtest_history`` hat heutigen Eintrag im ``postclose``-Pfad (Tages-Invariante). premarket-Pfad bleibt Run-basiert: WARN wenn dieser Run fälschlich appended. Wochenend- **+ US-Feiertags-Skip** (``config.US_MARKET_HOLIDAYS``, seit #381) — kein Fehlalarm an Nicht-Handelstagen. |
| S5 | warn | Daily | ``score_inflation_log`` bekommt ≥ ``HEALTH_CHECK_S5_MIN_INFLATION_LINES`` (10) neue Zeilen |
| S6 | warn | beide | ``monster_scores`` ≥ ``HEALTH_CHECK_S6_MIN_MONSTER_NONZERO`` (3) Tickers > 0 |
| S7 | warn | Daily | ``agent_signals`` ∩ Top-10 ≥ ``HEALTH_CHECK_S7_MIN_AGENT_OVERLAP`` (5). **Race-Gate (23.06.2026):** SUPPRESS bei niedriger Überlappung, WENN seit dem vorigen Daily-Run schon ein ki_agent-Tick lief (``agent_signals.updated`` > ``app_data.last_daily_run_ts``) — das ist die erwartete Top-10-Rotation, kein Drift. FEUERN nur wenn kein Tick seit vorigem Run (Auto-Trigger-Kette gebrochen, 14.05.-Bug-Klasse) ODER ein Timestamp fehlt/unparsebar (konservativ). Mehrtages-Ausfall zusätzlich von S8 (26h) gefangen. ``last_daily_run_ts`` schreibt der Daily-Run in ``app_data.json``; ki_agent preserviert es via ``**existing``. |
| S8 | warn | beide | ``last_successful_run`` in ``health_check_digest_state.json`` ist ≤ ``HEALTH_CHECK_S8_MAX_AGE_HOURS`` (26) Stunden alt (Referenz-Wechsel #274 — vorher ``last_digest_sent``) |
| S9 | crit/warn | Daily | HTML-Sanity-Check des gerenderten ``index.html`` (DOM-Klassen-Counts via ``check_html_assertions``). crit wenn HTML-Fail crit, sonst warn; Check-Eigenfehler → warn. **Einziger CRIT-Block-Pfad** (``sys.exit`` bei id=="S9"-crit). |
| S10 | warn/crit | Daily | Daten-Integrität ``backtest_history`` (schema_v==4): MUSS-Felder dauerhaft null (crit/warn je Schwelle), LAG-Felder ohne Outcome nach Trading-Tag-Lag (warn), Auto-Detect unklassifizierter Felder (warn) |
| S11 | warn | Daily | kein echter premarket-Run (``run_phase==tsp=='premarket'``) seit > ``HEALTH_CHECK_S11_MAX_WORKDAYS_NO_PREMARKET`` (5) Werktagen — Quelle ``score_inflation_log`` |
| S12 | crit | Daily | kein echter postclose-Run (``run_phase=='postclose'`` mit tsp ``postclose`` oder Nachtlauf vor 09:30 ET = tsp ``premarket``, Variante A; seit 03.12.2026) seit > ``HEALTH_CHECK_S12_MAX_WORKDAYS_NO_POSTCLOSE`` (2) Werktagen. **crit = NUR-REPORTING** (blockiert NICHT — S9-Exit-Pfad filtert strikt id=="S9") |
| S13 | warn | Daily | **Doppel-Baustein.** (a) **Daten-Reife-Gate** (#297): laufender Status der 3 30.06.-Auswertungen (Setup-Edge ≥70/schema_v4, Entry-AUC, CTB-Edge) je vorhanden/reif_5d/reif_10d — Status-Zeilen via log.info, kein Fail. (b) **Konsistenz-Wächter** (Projekt C, #298): Soll-Ist-Drift je config-Konstante aus ``CONSISTENCY_EXPECTED_STATE`` — ein warn pro Drift |
| S14 | warn | beide | ``last_successful_gist_pull`` in ``gist_pull_state.json`` ≤ ``HEALTH_CHECK_S14_MAX_AGE_HOURS`` (26) Stunden alt. **COMPOSITE-Liveness** — Detail-Text sagt „Gist-Pull seit N h nicht erfolgreich", NICHT „Token tot": altert sowohl bei totem ``GIST_TOKEN`` (Gist-Read scheitert über Zeit, Stille-Tod 02.06.) ALS AUCH bei mehrtägigem ki_agent-/daily-Cron-Drop. Marker NUR im HTTP-Gist-Erfolgszweig von ``pull_gist_data.py`` geschrieben (#310). Fehlende Datei / null → SKIP (analog S8). Beide Pfade: im ki_agent-Tick liest der Hook den nicht-aktualisierten alten Working-Tree-Marker → ~1 h Detektionslatenz statt ~1 Tag. **Body-Korruption** (HTTP-200 + kaputtes/leeres/truncated ``squeeze_data.json``) seit dem ``pull_gist_data._extract_data``-Body-Sanity-Gating (``body_ok``, positions-Key-Präsenz vor der ``or "{}"``-Maskierung) MIT erkannt → Marker NICHT gesetzt → S14 fängt es. Restkante (Folge-PR): Recovery-Umleitung bei Korruption (Schadens-Vermeidung statt nur Detektion). |
| S15 | warn | Daily | Postclose des **letzten US-Handelstags vor dem heutigen ET-Tag** fehlt: keine Nicht-Bootstrap-Einträge mit dessen Datum in ``backtest_history.json`` (Feiertage über ``config.US_MARKET_HOLIDAYS``, wie S4). Nur wenn der Hook ``backtest_path`` übergibt (Daily-Run); Tag älter als der älteste Eintrag (90-Tage-Prune, alte Test-Daten) / Datei fehlt / kaputt → SKIP. Bewusst **warn**, nicht crit: zum Meldezeitpunkt ist der Tag nicht mehr sauber nachholbar (Berichtsdatum = heutiger ET-Tag) — es geht um ehrliche Sichtbarkeit; S12 bleibt der crit-Alarm für mehrtägige Ausfälle. Im OK-Digest als Hinweis-Zeile „🟡 S15: …“ (allgemeine Regel für aktive warns seit 07.11.2026, Titel bleibt OK). Anlass: Postclose 04.11.2026 (Cron-Wechsel #656) und 27.08.2026 (Lauf nach 00:00 ET). Seit 14.11.2026 zusätzlich: zeitbedingter Postclose-Verwurf (pre_open/before_close/after_window) im `vintage_guard_log.jsonl` der letzten 26 h → warn (Rückfall der Berichtsdatum-Falle); ebenso entfallene Einträge mit Grund `zeile_nicht_fuellbar` (Fix B, eigener warn). |
| S16 | warn/crit | Daily | **Wahrheits-Abgleich** (08.11.2026): liest nur ``truth_check_log.jsonl`` (kein Netz). warn ab 1 Abweichungs-Zeile; crit ab ``HEALTH_CHECK_S16_CRIT_ROWS`` (3) in einem Lauf oder dieselbe Abweichung in 2 Läufen hintereinander; warn bei > 30 % unbekannt oder derselbe Ticker 5 geprüfte Läufe in Folge unbekannt; warn „läuft nicht“ ohne Log oder Lauf > 2 US-Handelstage alt. ``neu_adjustiert`` ist kein Fail. Seit 14.11.2026 zusätzlich Score-Abgleich (Fix B): warn ab 1 Zeile |Δ| ≥ 0,5, crit ab 3 oder Wechsel um 70 mit |Δ| ≥ 0,5. Details: Abschnitt „Wahrheits-Abgleich“ unten. |
| S17 | warn | Daily | **Rolling-Fenster abgeschnitten** (13.11.2026): vergleicht gereifte Zeilen in ``matured_backtest_export.jsonl`` mit der Neuberechnung aus ``outcome_path.jsonl`` (OHLC Tag 0–10). Abgeschnitten = ``max_gain_pct`` kleiner bzw. ``max_drawdown_pct`` weniger negativ als das volle Fenster (> 0,5 pp) UND passend (± 0,3 pp) zu einem kürzeren Fenster D..Tag k. warn nur ab ``ROLLING_WINDOW_FIX_FROM`` (Rückfall) oder bei Export-Zeilen mit ``rolling_window_n`` < 11; ältere Fälle nur als „Altbestand“-Zahl. **Nur Zählungen** (Blindheit Replikation), kein Netz. Nur mit Hook-Pfaden, sonst SKIP. **Seit 14.11.2026 zusätzlich (Schritt 2):** Export-Zeilen mit ``entry_price`` ≠ ``close_d`` aus ``outcome_path.jsonl`` (> ``TRUTH_CHECK_ENTRY_PRICE_TOL_PCT`` 0,02 %; ``close_d`` ist bereinigt — mit Split/Dividende im Fenster Tag 0–10 nur gezählt, eine Maßnahme nach Tag 10 kann als Preis-Fund erscheinen) und Zeilen mit Datum an einem Nicht-Handelstag (Wochenende, ``US_MARKET_HOLIDAYS``); eigenes warn nur für Einstiege ab ``TRUTH_CHECK_ENTRY_PRICE_FROM`` (05.11.2026), ältere als Altbestand (Stand 14.11.: 54 Preis-Abweichungen ohne Kapitalmaßnahme im Fenster, 0 Datums-Funde). |


**S8** (16.05.2026) erkennt silent Digest-Push-Fails (gestern 15.05.:
ntfy-Send fehlgeschlagen, Workflow lief grün durch, keine Push-Email).
Wenn ``last_digest_sent`` > 26 h alt ist, wurde mindestens ein geplanter
Cron-Slot verpasst — wird im nächsten Daily-Run als warn protokolliert
und damit im nächsten erfolgreichen Digest-Push sichtbar. Erstaufsetz-
sicher: fehlende Datei / ``null``-Wert → kein Fail.

### ki_agent-Tick-Coverage

Der ki_agent-Hook übergibt ``ki_agent_only=True`` —
``evaluate_state_invariants`` prüft dann **nur S2/S3/S6**:

- **S1** Daily-Run-Output (``score_history.json``-Schreibe).
- **S4** Backtest-Append nur im Daily-Run.
- **S5** ``score_inflation_log``-Persistenz nur im Daily-Run.
- **S7** Tautologie — ki_agent schreibt ``agent_signals.json`` selbst
  und arbeitet per Definition auf der Top-10, die er aus
  ``index.html`` zieht.

### Auto-Trigger des KI-Agent (gegen S7-Drift, 14.05.2026)

``daily-squeeze-report.yml`` triggert am Ende automatisch einen
ki_agent-Tick via ``gh workflow run ki_agent.yml --ref main``
(non-blocking, ``continue-on-error: true``). Brauchst Workflow-
Permission ``actions: write`` zusätzlich zu ``contents: write``.

Damit: jeder Daily-Run-Cron und jeder manuelle ``workflow_dispatch``
und jeder Re-Run nach Code-Merge feuert einen frischen ki_agent-Tick
auf die heutige Top-10 → ``agent_signals.json`` enthält im nächsten
Daily-Run die richtigen Tickers → KI-Score auf allen Karten sichtbar.

S7 ist das Restrisiko-Netz (Trigger fehlgeschlagen / ki_agent-Cron
gedropt / ki_agent crasht silent).

### Pflege

- Schwellen-Anpassung: nur in ``config.py`` (``HEALTH_CHECK_*``-
  Block). Code-Logik liest rein über Konstanten.
- Bei neuer State-Invariant S8: ``evaluate_state_invariants``
  erweitern + Konstante + Spec-Tabelle + Mock-Test pro Fail/Pass-
  Pfad ergänzen + diese CLAUDE.md-Tabelle aktualisieren.
- Schema-Änderung am JSONL-Eintrag: ``SCHEMA_V`` in ``health_check.py``
  hochzählen + Migrations-Pfad im Reader dokumentieren (Phase 3
  Digest-Workflow).
- Score-Methodik-Sync **nicht betroffen** — reines Logging-Feature,
  keine Score-/Filter-Logik berührt.

### Phase 2 — Provider-Health (PR 1: Tier 1)

Ergänzt State-Invariants um Provider-Latenz/Coverage-Telemetrie.
Schema gemäß ``docs/health_check_spec.md`` Z. 86–101, persistiert
in ``provider_health.jsonl`` (Append-Only, 30-Tage-Cutoff analog
``health_check_log.jsonl``).

**Helper in ``health_check.py``:**
- ``record_provider_call(provider, tier, latency_ms, http_status,
  item_count, error, coverage_pct, nan_pct, run_phase, run_ts, path)``
- ``prune_provider_log(max_days, path)``
- ``read_all_provider(path)`` (Diagnose-Helper)
- ``SCHEMA_V_PROVIDER = 1``, ``LOG_FILE_PROVIDER =
  "provider_health.jsonl"``

**PR 1 Scope — vier Tier-1-Provider:**

| Provider-Key | Tier | Quelle | Coverage |
|---|---:|---|---|
| ``yahoo_screener`` | 1 | ``get_yahoo_screener_candidates()`` (1 Call/Daily-Run) | Pool-Größe variabel, ``coverage_pct=null`` |
| ``finviz`` | 2 | Aggregat aus ``get_finviz_candidates`` (v161), ``get_finviz_screener_v111`` (v111), ``_fetch_short_float_finviz`` (Quote-Page-Fallback, N×Top-10). Akkumulator ``_FINVIZ_ACCT`` summiert Latenzen + Item-Counts; main() emittiert 1 Zeile am Ende. **Herabgestuft 19.05.2026 von Tier 1 → Tier 2** — Stufe-3-Fallback in der SF-Kette (`yfinance → screener-Cache → finviz → stockanalysis`), nicht primäre Datenquelle; 50-60 % Quote-Page-Fail-Rate ist Coverage-Lücke obskurer Pool-Smallcaps, kein Provider-Bug. | ``item_count = len(v161 ∪ v111)``; ``coverage_pct=null`` |
| ``yfinance_batch`` | 1 | ``get_yfinance_batch(pool_tickers)`` (1 Call/Daily-Run, Z. ~14409) | ``coverage_pct = ok_items / pool_size × 100`` |
| ``yfinance_singletons`` | 1 | 2 Emissions: Daily-Run schreibt 1 Zeile für SPY + FX, KI-Agent schreibt 1 Zeile für VIX. Beide Zeilen tragen denselben Provider-Key. | ``coverage_pct`` pro Zeile: Daily-Run 0/50/100 %, KI-Agent 0 oder 100 %. Phase-3-Digest aggregiert. |

**Konstanten in ``config.py``:**
- ``HEALTH_CHECK_PROVIDER_TIER = {"yahoo_screener": 1, "finviz": 1,
  "yfinance_batch": 1, "yfinance_singletons": 1}`` (Tier 2/3 in
  Folge-PRs ergänzt)
- ``HEALTH_CHECK_PROVIDER_EXPECTED = {"yahoo_screener": None,
  "finviz": None, "yfinance_batch": None, "yfinance_singletons": 3}``
  (``None`` = variabel, Coverage übersprungen)

**Pflege:**
- Bei Schema-Erweiterung am ``provider_health.jsonl``-Eintrag:
  ``SCHEMA_V_PROVIDER`` in ``health_check.py`` hochzählen +
  Reader-Migrationspfad dokumentieren.
- Bei neuem Provider: ``HEALTH_CHECK_PROVIDER_TIER``-Eintrag +
  Instrumentierungs-Spot + Mock-Test (Fail/Pass-Pfad).
- ``yfinance_singletons`` ist ein **Multi-Emitter-Provider**
  (Daily-Run + KI-Agent emittieren je eine Zeile). Bei
  Digest-Workflow (Phase 3) muss die Aggregation pro Tag über
  beide Quellen joinen.
- Score-Methodik-Sync **nicht betroffen**.

**Nicht in PR 1:**
- Tier-2 (FINRA, Finnhub, Stockanalysis, EarningsWhispers) — eigener
  Folge-PR. Tier-2-Trigger-Bedingung „3 in Folge" erfordert
  Counter-State in ``agent_state.json[provider_health_state]``.
- Tier-3 (StockTwits, UOA, News-RSS, EDGAR-Set) — eigener Folge-PR.
- Digest-Workflow 08:47 UTC — Phase 3.

### Phase 2 — Provider-Health (PR 2: Tier 2)

Vier Tier-2-Provider ergänzen die Telemetrie. Trigger-Semantik laut
Spec: „warn, erst bei 3-in-Folge-Fail" (Konsekutiv-Counter persistiert
erst in Phase 3 im Digest-Workflow — PR 2 sammelt nur die Rohdaten).

| Provider-Key | Quelle | Special |
|---|---|---|
| ``finra`` | ``fetch_finra_ssr(tickers)`` — KI-Agent-Tick (ki_agent.py:2805), 3 parallele File-Downloads T/T-1/T-2 als Fallback | run_phase=``ki_agent_tick`` (eigene Zeile pro KI-Agent-Tick) |
| ``finnhub`` | **ENTFERNT (Aufräum-Welle):** der frühere optionale Finnhub-Earnings-Fallback (``_fetch_finnhub_next_earnings`` + ``_FINNHUB_ACCT`` + Provider-Emit) ist gestrichen. ``FINNHUB_API_KEY`` war in **keinem** Prod-Workflow gemappt (nur im Diagnose-Workflow ``diagnose_finra_si_probe.yml``), faktisch dormant; yfinance ``Ticker.calendar`` trug den Katalysator-Trigger durchgehend. ``finnhub`` ist aus ``HEALTH_CHECK_PROVIDER_TIER``/``_EXPECTED`` entfernt. (Historie: PR #153 führte ihn ein, Skip-Logging-Fix 16.05.2026; Option B aus dem Diagnose-Memo hier umgesetzt.) | — (entfernt) |
| ``stockanalysis`` | Aggregat aus ``fetch_borrow_metrics`` (SI-Borrow per Top-10) + ``fetch_stockanalysis_si`` (Short-Int per US-Top-10, ThreadPoolExecutor). Wrapper via ``_instrument_provider_call(_STOCKANALYSIS_ACCT, …)``. main() emittiert Zeile nur wenn ``calls > 0``. Latency-Note: Borrow-Pfad misst ``fetch_borrow_metrics`` inkl. IBKR-Fallback (sub-ms-Lookup, akzeptable Näherung). | ENABLED-Gating (``STOCKANALYSIS_BORROW_ENABLED`` + ``STOCKANALYSIS_SI_ENABLED``) |
| ``earningswhispers`` | ``fetch_earningswhispers_rss()`` — **DEAKTIVIERT 18.05.2026** (``EARNINGSWHISPERS_ENABLED=False``). RSS-Endpoint seit Mai 2026 tot (HTTP 302 → 404), keine maschinen-lesbare Alternative-API gefunden (Probes 12/13). Fetcher returnt unconditionally ``{}``, Caller-Gate in ``main()`` umgeht den ``record_provider_call``-Block → keine ``provider_health.jsonl``-Zeile mehr. yfinance-Fallback im Consumer trägt Earnings-Date-Use-Case. | ENABLED-Gating (``EARNINGSWHISPERS_ENABLED``); ``nan_pct``-Persistenz |

**Wrapper-Helper ``_instrument_provider_call(acct, fn, *args, **kw)``**
in ``generate_report.py`` ist Wiederverwendung-Bausstein für alle
per-Call-aggregierten Provider (heute Stockanalysis + Borrow; Finnhub
war früher ein Konsument, in der Aufräum-Welle entfernt). Pattern:
``try: result = fn(...); return result; except Exception: raised=True; raise;
finally: record(latency, success)``.

**Success-Heuristik im Helper:** Erfolg = nicht raised AND
``result is not None`` AND (für dict/list/tuple/set: nicht leer; sonst:
truthiness). Damit zählt ein ``return None`` oder ``return {}`` aus
einem fail-soft-Pfad als Failure — sauberes Coverage-Signal.

**Konstanten-Erweiterung in ``config.py``:**
- ``HEALTH_CHECK_PROVIDER_TIER`` ergänzt: finra/finnhub/stockanalysis/
  earningswhispers = 2
- ``HEALTH_CHECK_PROVIDER_EXPECTED``: alle vier mit ``None`` (variable
  Coverage)

**Nicht in PR 2:**
- Konsekutiv-Persistenz (``agent_state.json["provider_health_state"]``
  Counter pro Provider) — Phase 3 (Digest-Workflow)
- Push-Aggregation, ntfy-Trigger bei „3-in-Folge"
- Tier 3 (StockTwits, UOA, News-RSS, 4× EDGAR) — PR 3

### Phase 2 — Provider-Health (PR 3: Tier 3) — Phase 2 abgeschlossen

Sieben Tier-3-Provider ergänzen Tier 1 + 2. Klärung 15.05.2026:
getrennte Provider-Keys statt Spec-Wortlaut-Aggregate für saubere
Coverage-Granularität.

**Helper-Refactor** (PR 3): ``_provider_acct_reset``,
``_provider_acct_record``, ``_instrument_provider_call`` von
``generate_report.py`` nach ``health_check.py`` umgezogen (Reuse
von ``ki_agent.py`` aus). Backward-compat-Aliase in
``generate_report.py`` (Underscore-Prefix bleibt für PR-2-Aufrufer).
``instrument_provider_call`` bekommt optional ``success_check``-
Kwarg für Tier-3-Provider mit reichhaltigen fail-soft-Returns
(``(False, "", None)``, ``{"n_total": 0, …}``, ``(0, [], {})``).

| Provider-Key | Quelle | success_check (seit 16.05.2026) |
|---|---|---|
| ``stocktwits`` | ``fetch_stocktwits_sentiment(ticker)`` — **DEAKTIVIERT 18.05.2026** (``STOCKTWITS_ENABLED=False``). Fetcher returnt unconditionally ``None``, Caller-Gate in ``_process_ticker`` umgeht den Wrapper komplett → keine ``provider_health.jsonl``-Zeile mehr. Re-Aktivierung erst nach Schema-Drift-Fix oder Provider-Wechsel. | ``r is not None`` |
| ``uoa`` | ``fetch_uoa_signal(ticker)`` in ``_process_ticker`` — Return-Tuple ``(score, drivers, meta)`` | ``bool(r[1])`` (drivers-Liste non-empty signalisiert detected UOA) |
| ``news_rss`` | ``fetch_yahoo_news`` + 5× ``fetch_rss_news`` in ``_process_ticker``. Gemeinsamer Akkumulator → 1 Zeile pro KI-Agent-Tick für alle 6 RSS-Quellen × N Top-10 = 60+ Calls aggregiert | Default (``len(list) > 0``) |
| ``edgar_13f`` | ``fetch_sec_13f`` im Daily-Run-ThreadPool (US-Top-10, ``SEC_13F_ENABLED``-gated). 1 Zeile pro Daily-Run mit ``run_phase=premarket/postclose`` | Default (``str is not None``) |
| ``edgar_8k`` | ``fetch_sec_8k(ticker)`` in ``_process_ticker`` — Return-Tuple ``(has_8k, sec_title, sec_8k_dt)`` bei Erfolg (auch ``(False, "", None)`` = legitim keine 8-K), **None bei HTTP 403/4xx/5xx/Timeout**. | ``r is not None`` |
| ``edgar_form4`` | ``fetch_sec_form4(ticker)`` in ``_process_ticker`` — Return-Tuple ``(has_form4, form4_title)`` bei Erfolg, **None bei Provider-Fehler**. | ``r is not None`` |
| ``edgar_13d_g`` | ``fetch_edgar_filings(top10)`` — 1× pro KI-Agent-Tick. Liste bei Erfolg (auch ``[]`` = legitim leer), **None bei HTTP non-200 / Parse-Error**. | ``r is not None`` |

**EDGAR Fix (a) (18.11.2026, Easy-Entscheid):** ``fetch_sec_8k``/``fetch_sec_form4``
werten jeden HTTP-Status != 200 als Provider-Fehler und halten den Grund (Status +
Textanfang bzw. Ausnahme, „erster Fehler: <Ticker>“) über ``_sec_note_error`` im
Akkumulator fest → ``error`` in ``provider_health.jsonl`` und im Digest; je Lauf eine
``log.warning`` „edgar_8k: N/M SEC-Abrufe fehlgeschlagen — …“. Ein 8-K-Provider-Fehler
setzt ``sec_ok`` False. ``config.SEC_HEADERS`` liest den User-Agent aus dem Secret
``EDGAR_USER_AGENT`` (keine feste Kontaktadresse im Repo). Anlass: Ausfall 16./17.11.2026
(HTTP 400 „Invalid count“, nur auf ``debug`` geloggt). Test ``scripts/mock_test_edgar_fix_a.py``.
**Lehre (Easy 22.11.2026):** die SEC verlangt im User-Agent eine **echte, erreichbare
Kontaktadresse** — eine anonyme GitHub-noreply-Adresse wurde mit HTTP 403 abgewiesen (alle
SEC-Abrufe 20.11. ~20:20 UTC, erster Lauf nach Fix (a), bis 21.11. 17:33 UTC). Das Secret ``EDGAR_USER_AGENT`` trägt deshalb eine
Projekt-Adresse; Platzhalter (``example.com``) nur in Tests/Diagnose. Rest-Befund 21./22.11.:
je Lauf 2/13 ``ParseError`` (VEEA, MPT) — ``browse-edgar?CIK=<Ticker>`` löst diese Ticker nicht
auf, obwohl sie in ``company_tickers.json`` stehen (vermutlich HTML-Seite statt Atom, nicht direkt
abgerufen); Lösung ist Fix (b) (Abruf per CIK).

**EDGAR Fix (b) (Easy-Entscheid 22.11.2026):** ``fetch_sec_8k``/``fetch_sec_form4`` lesen aus
``data.sec.gov/submissions/CIK##########.json`` (EIN Abruf je Ticker, geteilt; CIK aus
``company_tickers.json``, einmal je Lauf, ``material_8k.build_cik_index``/``resolve_cik``) statt aus
``browse-edgar?CIK=<Ticker>``. **KI-Score unverändert (Freeze):** Auswahl und Titel bilden die alte
Quelle exakt nach (``sec_meldungen.py``): Präfix-Suche wie früher (``type=4`` zählte auch Form 425),
Fenster nach Annahmezeit (``acceptanceDateTime`` = UTC; Beleg NTLA ``22:05:40Z``), Titel im alten
Atom-Wortlaut („8-K  - Current report“, „4  - Statement of changes …“, „425  - Prospectuses …“),
unbekannte Formen ohne Stichwort → ``compute_signal`` vergibt identische Punkte. Neu gefunden werden
Ticker, die browse-edgar nicht auflöste (VEEA, MPT) — nur deren Score kann sich ändern. Keine CIK oder
Abruf-Fehler → ``None`` (unbekannt) mit lesbarem Grund („keine eindeutige CIK …“, „Tickerliste: HTTP …“,
„Meldungsliste: …“); ein Fehler der Tickerliste wird je Lauf gemerkt (kein Retry). **Rohdaten**
(Form, Annahmezeit, Meldedatum, Beschreibung, bei 8-K die Item-Nummern, Accession) der Meldungen im
jeweiligen Fenster → ``sec_meldungen.jsonl`` (nur angehängt, Dublette = Ticker + Accession, nur
Felder der öffentlichen SEC-Quelle, kein Score-Leser). Befund „Titel-Boni greifen nie“: open_item
``ki-score-titel-boni-tot``. Test ``scripts/mock_test_edgar_fix_b.py``.

**Haiku-Sichtbarkeit (seit 22.11.2026, Easy-Entscheid, rein beobachtend):** `ki_agent.claude_sentiment_score`
zählt Versuche/Erfolge je Lauf (`_KI_SENTIMENT_CALLS`) und loggt beim ERSTEN Parse-Fehler je Lauf den
Anfang der Rohantwort (80 Zeichen, nur Modell-Text). Am Lauf-Ende eine `provider_health`-Zeile
`ki_sentiment` (bestehendes Schema; `http_status` 200, sobald die API erreicht wurde → reine
Parse-Fehler lösen keinen Provider-Alarm aus; Fehlertext `parse_error X/N`). Digest-Zeile „🤖 Haiku:
X/N Parse-Fehler (letzter Lauf …) · 24 h: …“ (`health_check.ki_sentiment_digest_line`). max_tokens,
Prompt, Parser und `compute_signal` unverändert (KI-Score im Freeze; Reparatur erst nach Freeze-Ende,
open_item `ki-score-schwaechen`). Test `scripts/mock_test_ki_sentiment_zaehler.py` (alt == neu).

**Tier-3-success_check-Recalibration (16.05.2026)** — Hintergrund:
vier Tier-3-Provider (edgar_8k/form4/13d_g/stocktwits) zeigten 100 %
Fail-Rate im Provider-Health-Log, weil die alten success_check-
Lambdas „Daten gefunden" prüften statt „Call funktioniert". Legitim
„kein Filing für Ticker X" wurde als Outage gezählt.

**Neue Semantik:** Fetcher returnen **None** bei echtem Provider-
Fehler (HTTP 403/4xx/5xx, Timeout, Parse-Error). Legitim leer returnt
den bestehenden Default (``(False, "", None)`` / ``[]`` / Dict mit
``n_total=0``). success_check vereinfacht auf ``lambda r: r is not None``
— „Call funktioniert" statt „Daten vorhanden". Caller-Pipeline-Werte
bleiben unverändert via Helper ``_unpack_or_default(result, default)``.

**Wirkung:** Provider-Health-Fail-Rate fällt von 100 % auf den
realistischen Outage-Anteil (Erwartung 0–15 %, je nach Wochenende /
Werktag). Digest-Push zählt nur noch echte Provider-Outages.

**Akkumulator-Architektur** (ki_agent.py):
``_STOCKTWITS_ACCT``, ``_UOA_ACCT``, ``_NEWS_RSS_ACCT``,
``_EDGAR_8K_ACCT``, ``_EDGAR_FORM4_ACCT``, ``_EDGAR_13D_G_ACCT`` —
plus ``_reset_tier3_accumulators()`` am main()-Start.
generate_report.py: ``_EDGAR_13F_ACCT`` analog für den Daily-Run-Pfad.

**EDGAR 403-Behandlung**: SEC-Rate-Limit returnt leere Liste/Tuple →
Default-/Custom-success_check markiert als failure → Record-Eintrag
mit ``http_status=null`` + ``error="N/N calls failed"``. Phase-3-
Digest erkennt das als „3-in-Folge"-Trigger-Kandidat.

**Konstanten-Erweiterung in ``config.py``:**
- ``HEALTH_CHECK_PROVIDER_TIER`` ergänzt: alle 7 Tier-3-Keys = 3
- ``HEALTH_CHECK_PROVIDER_EXPECTED``: alle 7 mit ``None`` (Coverage
  pro-Ticker-variabel)

**Phase 2 ist mit PR 3 abgeschlossen.** Folgendes bleibt für Phase 3:
- Konsekutiv-Counter-State in ``agent_state.json["provider_health_state"]``
- Daily-Digest-Workflow 08:47 UTC mit ntfy-Push
- „3-in-Folge"-Trigger-Logik für Tier 2 + 3 Pushes

### Phase 3 — Daily-Digest-Workflow

Liest täglich um **08:47 UTC** die letzten 24 h aus
``health_check_log.jsonl`` + ``provider_health.jsonl``, aggregiert
State-Fails + Provider-Fails (mit Konsekutiv-Counter für Tier-2/3)
und sendet **einen** ntfy-Push.

**Cron-Offset-Historie:**

| Iteration | Offset | Datum | Ergebnis |
|---|---|---|---|
| Spec | ``0 8 * * *`` | initial | — (nie deployt) |
| #1 | ``13 8 * * *`` | bis 15.05.2026 | gedropt — State-Commit 10:37 UTC statt 08:13 UTC (Drift > 2 h) |
| #2 | ``21 8 * * *`` | 15.–16.05.2026 | gedropt — 08:21-Slot am 16.05. komplett ausgefallen |
| **#3** | **``47 8 * * *``** | **ab 16.05.2026** | aktive Version, deutlich näher zur Stunden-Mitte, analog ki_agent-Pattern; seit 17.11.2026 nur noch Rückfall (Hauptauslöser: Anstoß nach dem Postclose) |

**Fail-Visibility-Fix (16.05.2026):** Wenn ``_ntfy_send`` False zurück-
gibt UND ``NTFY_TOPIC`` gesetzt ist, beendet ``health_check_digest.py``
mit ``sys.exit(1)``. Der Workflow-Commit-Step trägt ``if: always()``,
damit der State trotzdem persistiert wird (Cooldown-Logik bleibt
intakt). GitHub markiert den Run als failed → Email-Notification an
den User. Vermeidet Silent-Fails wie am 15.05.2026 (ntfy-Send
gescheitert, Workflow grün, kein Push, kein Hinweis).

**Unicode-Encoding-Diagnose (16.05.2026, Punkt D):** Ursache des
15./16.05.-Silent-Fails war ein ``UnicodeEncodeError`` im requests-
Stack: Title-Strings wie ``⚠️ Health-Check-Digest`` /
``✅ Health-Check OK`` / ``📭 Health-Check ohne Daten`` enthalten
Emojis. HTTP-Header sind per RFC 7230 latin-1-only — Emojis im
``Title``-Header werfen Exception, ``_ntfy_send`` catched generic
``Exception`` → returnt ``False`` ohne Aufklärung.

**JSON-API-Versuch und Rollback (16.→17.05.2026):** PR #168
versuchte den Fix per Wechsel auf ntfy JSON-API
(``POST https://ntfy.sh/`` mit allen Feldern im JSON-Body). Diese
Variante hat auf ntfy.sh **nicht zuverlässig** gepusht —
``last_digest_sent`` blieb über mehrere Tage trotz Workflow-Runs
auf ``null``. Diagnose 17.05.: keine andere ntfy-Stelle im Tool
nutzt die JSON-API — alle funktionierenden Sender
(``ki_agent._send_anomaly_ntfy``, ``_send_exit_p2_push``,
``send_ntfy_alert``, ``generate_report._send_exit_ntfy``) nutzen
das **URL-Pattern** (``POST https://ntfy.sh/{topic}`` + ``data=``-
Body + Title/Priority/Tags-Header).

**Endgültige Lösung (17.05.2026):** ``_ntfy_send`` in
``scripts/health_check_digest.py`` adoptiert das URL-Pattern analog
``ki_agent``. Title wird vor Send via
``.encode("ascii", "ignore").decode("ascii").strip()`` zu ASCII
gestrippt (Emoji-Reste raus, Text-Kern bleibt) — verhindert den
ursprünglichen latin-1-Header-Bug ohne JSON-API-Komplexität.
``format_digest_body`` darf weiterhin Emoji-Titel produzieren — sie
sind im Body sichtbar (UTF-8 erlaubt), nur der Title-Header wird
ASCII-clean. Body bleibt vollständig UTF-8 (läuft als ``data=``).

**Faustregel für künftige ntfy-Sender:** **immer URL-Pattern**,
ASCII-only Title, UTF-8 Body, Tags als komma-getrennter String im
Header. JSON-API wird im Tool nicht mehr verwendet. **Body unter 4096
Bytes halten:** längere Nachrichten macht ntfy NICHT zu HTTP 413, sondern
zu einem Anhang „attachment.txt“, der auf ntfy.sh nach **3 h verfällt**
(ntfy `docs/publish.md`, `server/config.go`).

**Kurzfassung + Volltext-Ablage (seit 17.11.2026):** Befund 16.11.2026 —
der Montags-Digest (Wochenblock) war 6189 Bytes lang, kam als Anhang an
und war verfallen; darin stand eine aktive S8-warn. Seitdem sendet der
Digest nur noch eine **Kurzfassung ≤ `DIGEST_PUSH_MAX_BYTES`** (3500 =
`NTFY_MESSAGE_LIMIT_BYTES` 4096 − `DIGEST_PUSH_MARGIN_BYTES` 596, in
UTF-8-Bytes): Status · **alle** crit-/warn-Zeilen vollständig
(`digest_alarm_lines`: crit State → crit Provider → warn State → warn
Provider → Abdeckungs-/Watchdog-Warnzeilen) · Zähler (Freeze, SUW,
Wahrheits-Abgleich, Treffer-Score, Datenprüfung Short Float,
ApeWisdom-Schatten) · bei crit der Diagnose-Prompt, falls Platz · als
letzte Zeile „vollständiger Digest: <Link>“. Passen nicht alle Alarme:
„… und N weitere Alarme, siehe Link“ (nie stilles Kürzen; ein einzelner
überlanger Alarm wird mit „… (vollständig im Link)“ gekürzt).
`compose_digest_push` ist pure und deterministisch. Der Volltext liegt
je Tag in `health_check_digests/JJJJ-MM-TT.txt` (nie gelöscht, Verlauf
zusätzlich über die Git-Historie), Link
`https://raw.githubusercontent.com/easywebb911/Aktien-Update/main/health_check_digests/<Datum>.txt`
(öffentliches Repo, ohne Anmeldung, verfällt nicht; kein Topic, keine
Secrets im Text; Positions-Ticker aus S3/Watchdog sind in Ablage und
Workflow-Log durch „[Position]“ ersetzt — `mask_tickers`, Quelle
`app_data.json` positions; die Push-Kurzfassung behält sie). Workflow-Ablauf: `--phase prepare` (rechnen, Volltext
ablegen + ins Log, Kurzfassung in eine Outbox in `$RUNNER_TEMP`) →
„Publish full digest“ (eigener Worktree, pusht nur
`health_check_digests/`, setzt `published=true`) → `--phase send`
(Link nur bei `published=true`, sonst Hinweis „nicht abgelegt“ statt
totem Link; Exit 1 bei Versand-Fehler) → State-Commit (sichert die
Ablage ein zweites Mal); scheitert die Ablage, wird der Lauf am Ende rot. `main()` ohne Phase (Tests, Hand-Aufruf) sendet
die Kurzfassung ohne Ablage. Test `scripts/mock_test_digest_push_short.py`.
**Rückweg:** Revert; `health_check_digests/` darf liegen bleiben.

**Anstoß nach dem Postclose (seit 17.11.2026, Easy-Entscheid):** GitHub startet
geplante Läufe hier 6–10 h zu spät (Digest 30.10.–16.11.: 14:43–19:06 statt 08:47
UTC). Hauptauslöser ist deshalb der letzte Schritt vor dem Totmann-Ping in
`daily-squeeze-report.yml` („Health-Check-Digest anstoßen (nach Postclose)“):
`if: always()` + Postclose-Erkennung (Zeitplan `37 21`/`17 21` oder
`RUN_PHASE == postclose`), `gh workflow run health_check_digest.yml` mit
`upstream_status` = `job.status` und `upstream_run` (nur über env). Ein nicht
erfolgreicher Postclose erscheint im Digest als crit „🔴 POSTCLOSE: Postclose-Lauf
fehlgeschlagen/abgebrochen (Run …)“ (`upstream_fail`, auch in der Klasse „ohne
Daten“). Der Zeitplan 08:47 UTC bleibt Rückfall (Wochenende, Postclose nie
gestartet, Anstoß fehlt). **Digest-Tag** (`digest_day`) beginnt um
`DIGEST_DAY_START_UTC_HOUR` = 21 UTC: ein Postclose-Ende vor oder nach Mitternacht
UTC zählt zum Folgetag, der verspätete Rückfall desselben Tags sendet nicht
doppelt. Ein übersprungener Lauf („heute schon gesendet“) setzt
`last_successful_run` auf den letzten Pipeline-Lauf aus den Logs (S8 misst weiter
die Pipeline, kein Fehlalarm am Wochenende). Ein nicht erfolgreicher Postclose
durchbricht die Tages-Sperre (sein Alarm wird nie verschluckt). `concurrency`
`health-check-digest` (kein Abbruch). healthchecks.io: der Digest wird dort nicht
überwacht, keine Änderung nötig. Test `scripts/mock_test_digest_after_postclose.py`.
**Rückweg:** Revert — der Zeitplan 08:47 läuft unverändert weiter.

**Komponenten:**

| Datei | Zweck |
|---|---|
| ``.github/workflows/health_check_digest.yml`` | Cron + ``workflow_dispatch``, ``timeout-minutes: 3``, ``permissions: contents: write``, JSON-Konflikt-Recovery analog ki_agent |
| ``scripts/health_check_digest.py`` | Tool-Skript (KEIN Laufzeit-Modul). ``main(now_ts, force, dry_run)`` lädt JSONL-Window, aggregiert, sendet ntfy, schreibt state |
| ``health_check.py`` neue Helper | ``aggregate_state_fails``, ``aggregate_provider_fails(counters, tier_map)``, ``format_digest_body`` — pure |
| ``health_check_digest_state.json`` | State-Datei (separater Slot statt ``agent_state.json``, race-frei) |

**Drei Push-Klassen:**

| Bedingung | Title | Priority | Tags |
|---|---|---|---|
| ≥ 1 crit ODER ≥ 3 warn | ``⚠️ Health-Check-Digest`` | ``high`` | ``warning`` |
| Sonst (0 Fails, n_runs > 0) | ``✅ Health-Check OK`` | ``default`` | — |
| ``n_runs == 0`` (leere JSONL) | ``📭 Health-Check ohne Daten`` | ``high`` | ``warning`` |

OK-Push ist **bewusst täglich**, dient als Liveness-Check für die
Push-Pipeline selbst — wenn er ausbleibt weiß Easy, dass Workflow
oder ntfy hakt.

**Aktive warns im OK-Digest (seit 07.11.2026):** Die OK-Klasse gilt auch
bei 1–2 aktiven warns (Schwelle oben). Diese erschienen bis dahin **gar nicht**
(Beleg: S8 an 12.10./19.10./01.11.2026 unsichtbar). Jetzt steht je aktive warn
(State + Provider) eine Zeile „🟡 <id>: <detail>“ im OK-Body; Titel und
Priorität bleiben. Detail je Zeile auf 240 Zeichen gekappt; überschreitet der
Body `DIGEST_BODY_SAFE_BYTES` (3800), werden warn-Zeilen bis auf die erste durch
„🟡 +N weitere warn“ ersetzt. crit-/warn-Klasse und #516-Diagnose-Prompt
unverändert. Test `scripts/mock_test_digest_warn_visible.py`.

**State-Datei-Schema ``health_check_digest_state.json``:**

```json
{
  "consecutive_failures": {"finra": 0, "finnhub": 3, ...},
  "last_seen":             {"stocktwits": "2026-05-15T07:17:00Z", ...},
  "last_digest_sent":      "2026-05-15",
  "last_successful_run":   "2026-05-15T07:17:00Z"
}
```

Counter-Storage absichtlich in eigener Datei (statt
``agent_state.json["provider_health_state"]`` laut Spec): die
Spec-Variante hätte Race-Conditions zwischen ki_agent (stündliche
Schreibe), Daily-Run (2× pro Tag) und Digest-Workflow (1× pro Tag)
auf demselben State-Slot erzeugt. Die separate Datei wird nur vom
Digest-Workflow geschrieben → write-once-Pattern.

**Schwellen pro Trigger-Klasse:**

| Klasse | Sofort-Trigger | 3-in-Folge-Trigger |
|---|---|---|
| State S1–S3 (crit) | bei einem Vorkommnis | — |
| State S4–S7 (warn) | — | ≥ 3 Vorkommnisse |
| Provider Tier 1 | ``http_status ≠ 200`` ODER ``coverage_pct < 80`` | — |
| Provider Tier 2/3 | — | ``http_status ≠ 200`` ODER ``coverage_pct < 50``, **3 Konsekutiv-Fails** |

**Konstanten in ``health_check.py``:**
- ``DIGEST_COVERAGE_THRESHOLD_TIER1 = 80.0``
- ``DIGEST_COVERAGE_THRESHOLD_TIER23 = 50.0``
- ``DIGEST_CONSECUTIVE_THRESHOLD = 3`` (3-in-Folge für Tier 2/3)
- ``DIGEST_STALE_DAYS = 7`` (Counter-Reset bei stale provider)

**Mehrfach-Trigger-Schutz:** state-Datei merkt sich
``last_digest_sent`` (YYYY-MM-DD). Zweiter Aufruf am selben Tag (z. B.
manueller ``workflow_dispatch``) skipt — außer ``--force``.

**7-Tage-Drift-Schutz:** Provider, die seit > 7 Tagen nicht in der
JSONL aufgetaucht sind (z. B. weil ``STOCKTWITS_ENABLED=False`` für
längere Zeit), bekommen ihren Counter auf 0 zurückgesetzt.

**Tests:** ``scripts/mock_test_digest.py`` — 31 Cases:
Aggregations-Logik per Invariant, Konsekutiv-Counter (3-in-Folge +
Reset-bei-Erfolg + Stale-Drift), Body-Format (4 Klassen),
``_load_jsonl_window`` Cutoff + kaputte-Zeile-Tolerance, Multi-
Trigger-Schutz, ntfy-POST monkey-patched (kein Netzwerk-Call),
YAML-Validität + Cron-Match + Permissions.

**Phase 3 abgeschlossen — Health-Check-Projekt komplett:**

| Phase | PR | Scope |
|---|---|---|
| 1 | #150 | 7 State-Invariants + Auto-Trigger KI-Agent |
| 2 PR 1 | #152 | Tier-1 Provider-Health (yahoo_screener, finviz, yfinance_batch, yfinance_singletons) |
| 2 PR 2 | #153 | Tier-2 Provider-Health (finra, finnhub, stockanalysis, earningswhispers) + ``_instrument_provider_call``-Helper |
| 2 PR 3 | #154 | Tier-3 Provider-Health (7 getrennte Keys: stocktwits, uoa, news_rss + 4× edgar) + ``success_check``-Param |
| 3 | (dieser PR) | Digest-Workflow + Konsekutiv-Counter + Daily-Push |

---

## Wahrheits-Abgleich (seit 08.11.2026, Health-Check S16)

**Zweck:** dauerhafter, **nur lesender** Wächter, ob die gespeicherten
Verhältnis-Felder noch zu Yahoo passen (Easy-Entscheid 08.11.2026, Variante A
der Diagnose vom 05.11.2026). Skript ``scripts/truth_check.py``, Workflow
``.github/workflows/truth_check.yml`` (werktags ``7 23 * * 1-5`` + Hand-Start).

**Geprüft** (nachgerechnet nach den Produktionsregeln, Toleranz
``TRUTH_CHECK_TOLERANCE_PP`` = 0,02): ``return_3d/5d/10d`` (+ ``_t1``, ``_net``,
``_vs_spy``) wie ``ki_agent.update_backtest_returns``; ``max_gain_pct`` /
``max_drawdown_pct`` nur bei Einträgen > 14 Tage, über ``_final_window`` — der
Zeitpunkt des letzten Rolling-Updates ist nicht gespeichert, deshalb gilt ein
Wert als bestätigt, wenn er zum Fenster eines **Präfixes** (≥ 2 Zeilen) passt;
``forward_3d/5d/10d`` (exit_shadow_log); ``vix_level`` und ``market_regime``
(SPY, 50 Handelstage, ±5 %) nach der **Produktions-Definition** (Wert zum
Laufzeitpunkt, Fix 10.11.2026): bestätigt, wenn in der Tagesspanne (Tief–Hoch)
des Entry-Tags, gleich dem Tagesschluss oder gleich dem Vortagsschluss (Lauf vor
Öffnung); seit 18.12.2026 bei Zeilen mit `nacht_lauf_et` (Postclose nach Mitternacht ET) auch
in der ^VIX-Tagesspanne des Folge-Handelstags (Regel `nachtlauf_folgetag`, Beleg 30.11.2026); Bestätigungen über diese Regel stehen mit Spanne in ``laufzeit_regel``;
``entry_past_return_5d`` (eigene Handelstage des Tickers). **Keine**
Preis-Felder, **keine** Bootstrap-Zeilen. Abweichung → Dividende/Split im
Fenster (aus derselben Kursabfrage, ``actions=True``)? ja → ``neu_adjustiert``,
sonst ``abweichung``.

**Einstiegstag fehlt (seit 27.12.2026):** `max_gain_pct`/`max_drawdown_pct` werden nur
nachgerechnet, wenn der Einstiegstag selbst mit Hoch oder Tief in Yahoos Reihe steht. Beginnt die
Reihe später (oder fehlt genau dieser Tag, oder er hat weder Hoch noch Tief), wäre „die ersten 11 Zeilen ab D“ ein anderes Fenster (Beleg PLCE,
8 Einstiege mit denselben Vergleichswerten) → Felder nicht verglichen, Zählung
`einstiegstag_fehlt` + Liste (Ticker, Datum) im Log, Digest „N Einstiegstag fehlt (Kursfelder
nicht prüfbar)“; ist sonst nichts vergleichbar, zählt die Zeile als `nicht_pruefbar`. Kein Alarm.
**Grenze:** fehlt der Tag ganz, sind auch Renditen und `entry_price` nicht nachrechenbar (schon
vorher so); die Zeile zählt dann meist über VIX/Regime als „stimmt“ — sichtbar ist die Lücke nur
über den Zähler. Steht der Tag mit Hoch oder Tief in der Reihe, gilt alles wie bisher. Ein
fehlender Tag MITTEN im Fenster verschiebt die Vergleichswerte weiterhin (nicht behandelt).

**Referenz-Grenze (seit 12.11.2026, #682):** verglichen wird nur gegen Tageszeilen
``<= trading_date.last_settled_close_date`` (Close endgültig ab 07:00 ET des Folgetags),
nicht mehr ``last_final_close_date`` (16:20 ET) — der Lauf 18:07 ET hätte sonst teils gegen
einen vorläufigen Abend-Close verglichen. Datum für die 14-Tage-Regel: ET statt UTC.

**Umfang je Lauf:** frisch gereifte Export-Zeilen (Zeilenzahl > State
``export_lines_seen``; der Erstlauf zählt den Bestand als gesehen), frisch
vollständige Exit-Shadow-Records, Wiederholungen (Abweichung im Vorlauf,
Yahoo-Fehler) und ``TRUTH_CHECK_ROTATION_N`` (10) Bestands-Ticker in fester
Rotation, dazu SPY und ^VIX. Max. ``TRUTH_CHECK_MAX_WORKERS`` (2) parallele
Abrufe; **Rate-Limit → kein Retry**, die übrigen Ticker zählen als
``unbekannt(rate_limit)``. Bekannt delistete Ticker
(``TRUTH_CHECK_DELISTED``) → ``nicht_pruefbar``, kein Abruf.

**Schreibt ausschließlich** ``truth_check_log.jsonl`` (eine Zeile pro Lauf:
Zähler stimmt/abweichung/neu_adjustiert/unbekannt{yahoo_fehler,
ausdruecklich_leer, rate_limit}/nicht_pruefbar, max |Δ|, Abweichungsliste
ticker/date/feld/alt/neu, max. 50) und ``truth_check_state.json``. Keine
Datendatei wird geöffnet zum Schreiben (Mock-Test prüft SHA + Quelltext).
Kein healthchecks.io-Ping (eigener Check wäre Easys Entscheidung).

**``entry_price`` (seit 14.11.2026, Schritt 2):** nur Einstiege ab ``config.TRUTH_CHECK_ENTRY_PRICE_FROM``
(05.11.2026, erster Postclose nach dem Cron-Wechsel auf 21:37 UTC). Gespeicherter Wert gegen den
Rohkurs-Schluss von D (bereinigter Schluss / Split-Faktor nach D), relative Abweichung in Prozent,
Toleranz ``TRUTH_CHECK_ENTRY_PRICE_TOL_PCT`` (0,02 %), Prozentwert in ``abw_pct`` der Abweichung (nicht in
``max_abs_delta``, das bleibt pp). Dividende nach D → ``neu_adjustiert``. Fängt Datumsverschiebung
(Vortags-/Folgetagskurs) und falsche Kurse. ``rvol`` bewusst nicht (Volumen wird nachgezogen).

**Halbzeilen-Anteil (``nan_pct``, seit 14.11.2026):** der ``provider_health``-Eintrag ``yfinance_batch``
trägt ``nan_pct`` = Anteil Ticker, deren letzte Batch-Zeile keinen Schlusskurs hat (Zählung aus
``_halfrow_probe_lines``; beim Entfernen der Log-Probe die Zählung behalten). Der Digest zeigt je Phase den
jüngsten Wert als Hinweis-Zeile „🕳 Halbzeilen …“ — **kein Alarm, keine Schwelle**. Test
``scripts/mock_test_schritt2_plausibilitaet.py``.
Gleichzeitigkeit: eigene concurrency-Gruppe, bewusst **nicht** die des
Daily-Runs (GitHub verwirft in einer Gruppe einen wartenden Lauf).

**Score-Abgleich (seit 14.11.2026, Fix B, Wächter aus Probe 1):** `scripts/score_check.py`, aus
`truth_check.run` aufgerufen. Je Postclose-Abend mit Fix B (Zeilen tragen `letzte_zeile`), D ≤
`last_settled_close_date`, je Abend einmal (State `score_abgleich_abende`), max. 5 Abende je Lauf:
gespeicherter `score_total` jeder Top-10-Zeile gegen Nachrechnung mit endgültigen Kursen (Gap &
Hold, RS vs. SPY, rvol, Kombi-Bonus, relative Tagesbewegung — nur bei gespeichertem `change`/
`spx_daily_perf` —, Late-Runner über rsi14/change_2d; Kette Glättung → Trend → Late-Runner →
Boost). Eigener Log-Block `score_abgleich` (zählt NICHT in die Feld-Abweichungen). **S16:** warn ab
1 Zeile |Δ| ≥ 0,5; crit ab 3 Zeilen in einem Lauf ODER Wechsel über/unter 70 MIT |Δ| ≥ 0,5;
Wechsel um 70 bei |Δ| < 0,5 nur Info; Modell reproduziert gespeicherte Scores nicht → warn.
Blind: nur Eingaben/Scores und Kurse bis D. **Seit 08.12.2026 (Easy-Entscheid):** Läufe, die der Vintage-Guard
verworfen hat (`backtest_history._vintage_gate_decision` zum Zeitpunkt `run_ts`, z. B. 03.12.2026
16:09 ET vor dem finalen Schluss), werden nicht nachgerechnet, im Block als `verworfene_laeufe`
gezählt und als erledigt gemerkt; `guard_verfuegbar: false` = Guard nicht ladbar, dann wie bisher
jeder Lauf. Test `scripts/mock_test_score_check_verworfen.py`.

**Klasse „bekannt (geprüft)“ (seit 13.11.2026, #690):** `truth_check_known.json` listet geprüfte
Abweichungen (datei, ticker, date, feld, gespeicherter Wert `alt`, Vergleichswert `vergleich`, Grund,
Verweis, Entscheid-Datum). Ein Eintrag greift nur, wenn gespeicherter UND neu berechneter Wert innerhalb
der Toleranz passen — sonst wieder `abweichung` mit vollem Alarm. `bekannt` zählt in S16 weder für
warn/crit noch für „dieselbe Abweichung in 2 Läufen“; die Digest-Zeile nennt „N bekannt (geprüft)“.
Fehlende/kaputte Liste → alles alarmiert. Neue Einträge nur per PR mit Easy-Merge (Test
`scripts/mock_test_truth_check_known.py` prüft Grund/Verweis/Datum). Liste leeren = alter Zustand.
**Blinde Einträge (seit 29.12.2026, Easy-Entscheid):** für Zeilen im Blindfenster dürfen die Werte nicht
angesehen werden. Ein Eintrag mit `"blind": true` trägt statt `alt`/`vergleich` den Fingerabdruck des
gespeicherten Werts (`alt_fp` = `truth_check.known_fp`, SHA-256 über Datei, Ticker, Tag, Feld, Wert), nur
für `max_gain_pct`/`max_drawdown_pct`. Er greift nur, solange der gespeicherte Wert unverändert ist; der
Vergleichswert von Yahoo wird dabei NICHT geprüft (bewusste Grenze). Ein blinder Eintrag mit Klartext-Wert,
anderem Feld oder kaputtem Fingerabdruck greift nicht. Stand: ADTN 03.12.2026 und FLWS 04.12.2026 (Tag 10
vor dem endgültigen Schluss gelesen, Ursache mit #814 behoben). Die 36 Einträge für PLCE und KPTI sind
entfernt — diese Zeilen meldet der Abgleich seit #815 als „Einstiegstag fehlt“. Nach Stichtag 1 können die
blinden Einträge durch Einträge mit Werten ersetzt werden.

**Rundungsschranke nach Kapitalmaßnahme (seit 13.11.2026, BJDX-Klasse):** liegt ein Split oder eine
Dividende NACH dem Rechenfenster (bis heute), bereinigt Yahoo die ganze Reihe neu und liefert die Kurse
teils auf einem gröberen Raster (Beleg BJDX: Reverse-Split 1:4 am 03.11.2026, Rohkurse seither auf 0,001
→ bereinigt 0,004; Lauf 43488284245). `truth_check.rounding_bound` klassiert eine Abweichung eines
Kursverhältnis-Felds (`return_Nd`, `_t1`, `_net`, `forward_Nd`, `entry_past_return_5d`) nur dann als
`neu_adjustiert` (`regel: rundung_nach_aktion`, mit `schranke`), wenn (a) die Reihe des Laufs die Aktion
belegt UND (b) |Δ| ≤ S = 100·(b/a)·(h_a/a + h_b/b) + 0,01 mit h = 0,5·10^-k·F (F = Split-Faktor nach dem
Kurstag, k = Nachkommastellen der Rohkurse im Fenster, 7 signifikante Stellen). Darüber voller Alarm.
**Seit dem Folge-PR (13.11.2026, Easy-Entscheid):** Split IM Fenster ebenfalls nur innerhalb dieser
Schranke (`regel: rundung_split_im_fenster`, darüber `split_im_fenster_ueber_schranke` = Alarm; Felder
ohne herleitbare Schranke wie `max_*` → Alarm). Dividende IM Fenster bleibt `neu_adjustiert` wie bisher,
`abs_delta` wird mitgeschrieben (Entscheidungsgrundlage für später). `entry_past_return_5d` wird nach der
**Produktions-Definition je Schreibpfad** nachgerechnet: Einstiege ab `EPR_LIVE_FROM` (13.07.2026,
laufender Postclose) = gespeicherter `entry_price` (Kurs zum Laufzeitpunkt; Split nach D über F
umgerechnet) / Schluss 5 eigene Handelstage davor; Stufe-B-Backfill (14.05.–10.07., Manifest) und
Zeilen mit Dividende seit dem Nenner = Schluss/Schluss (`definition` im Log). Tests
`scripts/mock_test_truth_check_rounding.py`, `scripts/mock_test_truth_check_epr_def.py` (echte Fälle
ARCT, AMCX, BJDX, TTEC, INR, MNRO, CBRL).

**Rückweg:** Workflow-Datei per PR entfernen oder (durch Easy) deaktivieren; Log + State bleiben liegen, S16
meldet dann nach 2 Handelstagen „läuft nicht“. Test:
``scripts/mock_test_truth_check.py``. Einlaufphase: open_items
``wahrheits-abgleich-einlaufphase``.

## Halbzeile im Postclose (Fix B, seit 14.11.2026)

**Befund:** im Postclose liefert der Kurs-Batch (yfinance) für die meisten Ticker eine halbe
letzte Tageszeile (Volumen da, Open/Hoch/Tief/Schluss leer). Probe 1 (Lauf 43578382904):
76 von 149 Halbzeilen-Zeilen mit Score-Abweichung ≥ 0,5 Pkt, 3–9 Rangwechsel je Abend.

**Fix (EINE Stelle, `get_yfinance_batch`, nur Postclose):** je Ticker entscheidet
`_apply_last_bar_repair` / `_last_bar_decision` die letzte Zeile, BEVOR ein Konsument sie liest:
`vollstaendig` → unverändert; `aus_info_gefuellt` → nicht endliche Zellen aus dem bereits
geladenen `.info` (`regularMarketOpen/DayHigh/DayLow/Price/Volume`), nur wenn
`regularMarketTime` (ET) derselbe Handelstag ist und jeder Wert endlich (> 0); sonst
`vortag_rueckfall` → Zeile verworfen, Bar-Datum ehrlich D−1, der Vintage-Guard verwirft den
Backtest-Eintrag mit Grund `zeile_nicht_fuellbar` (S15-warn, Digest „🧩 N Einträge entfallen“),
die Karte zeigt „Tageszeile heute unvollständig — Werte vom …“ (`_last_bar_note_row_html`).
Alle Konsumenten lesen über `_df_for`: `_hist_stats` (rvol, rsi14, ma21/50/200, perf_20d → RS
vs. SPY, cur_open/prev_close → Gap & Hold, price, hist_5d, close_5td_before_entry),
change_2d/3d/5d (→ Late-Runner, Exit-Trigger), Squeeze-Detektor, rel_volume_yesterday,
bar_date. `^GSPC` (RS vs. SPY, relative Tagesbewegung) über `_spx_close_with_repair` nach
derselben Regel (nur Schluss; nicht füllbar → wie bisher + Log + Kennzeichen).
**Volumen** aus `.info`/Batch ist zum Laufzeitpunkt vorläufig (Nacht-Probe: Nachtrag meist
< 1 %, einzeln bis 17 %). Premarket/Intraday unverändert (Test + Golden). Nicht erfasst:
Watchlist-Pool-Scan (eigener Download, Filter — Filter unverändert gelassen) und der
Singleton-Fallback `get_yfinance_data`.

**Kennzeichen (forward-only, S10_OBSERVED):** Backtest-Eintrag `letzte_zeile`
(`vollstaendig` / `aus_info_gefuellt`), `spx_letzte_zeile`; `score_inflation_log` zusätzlich
`drivers_raw.change`, `drivers_raw.spx_daily_perf`, `letzte_zeile` (additiv in v2). Keine
Änderung an Score-Formeln/Gewichten/Schwellen/Filtern; gespeicherte Werte nicht umgeschrieben.
Freeze-Naht = Merge-Datum PR #701 (Protokolleinträge in allen laufenden Blöcken). Test
`scripts/mock_test_fix_b_halbzeile.py`.

## Options-OI: Abrufzeit und `oi_stand` (seit 14.11.2026, Schritt 4)

Jeder neue Punkt in `options_oi_history.json` trägt `oi_abgerufen_utc`,
`oi_abgerufen_et` (Abrufzeit direkt nach dem Ketten-Abruf, Sekunden) und
`oi_stand` (`generate_report._oi_stand`, pure):

| `oi_stand` | Abrufzeit (ET) relativ zum Berichtstag D |
|---|---|
| `vortag` | Kalendertag D, 09:30–24:00 (Yahoo zeigt das OI vor dem nächtlichen Update) |
| `nacht_aktualisiert` | ab 00:00 nach D bis vor 09:30 des nächsten US-Handelstags (Fenster-Ende wie Vintage-Guard, `trading_date.postclose_window_end`; Nachtlauf seit #698, OI kann schon den neuen Stand tragen) |
| `unklar` | sonst, oder Eingabe unlesbar |

Forward-only; Bestand ohne Feld = unbekannt. Kein Wert wird geändert, kein
Konsument, kein Score-/Filter-/Push-/Anzeige-Effekt. Test
`scripts/mock_test_options_oi_history.py` (Fall 12).

## Endgültiger Schlusskurs für Einmal-Felder (seit 12.11.2026)

`return_*`/`_t1`/`_net`/`_vs_spy` (`ki_agent.update_backtest_returns`) und Exit-Shadow
`forward_*` (`ki_agent.update_exit_shadow_forwards`) werden einmal gefüllt und nie
überschrieben. Sie lesen eine Tageszeile deshalb erst, wenn ihr Datum
`<= trading_date.last_settled_close_date(now)` ist: der Close von Tag X gilt ab
**07:00 ET des folgenden Kalendertags** als endgültig (`US_CLOSE_SETTLED_NEXT_DAY_ET`).
Vorher galt 16:20 ET am Zieltag (`last_final_close_date`); dort stand teils noch ein
vorläufiger Close (S16-Befund, open_item `rendite-forward-abendzeile-nicht-final`).
Grenze aus Messwerten der Nacht-Probe (Kurse von D gleich der Tag-Referenz um
01:31/07:09/07:58/08:15 ET des Folgetags, D = 09.–11.11.2026). Log-Zeile
„N Felder zurückgestellt bis endgültig“. Test `scripts/mock_test_settled_close_fill.py`.

`last_final_close_date` (16:20 ET) bleibt für die AKTIV-Regel des Rolling-Fensters und die
Export-Reife. Das Rolling-Fenster selbst (`max_gain_pct`/`max_drawdown_pct`) LIEST seit
27.12.2026 nur endgültige Tageszeilen (`last_settled_close_date`) — der letzte Lauf fror
sonst den Abend-Wert von Tag 10 ein. `scripts/outcome_path_update.py`
(schreibt einmal) nutzt seit `#681` ebenfalls `last_settled_close_date`; der Cron 18:53 ET
schreibt Tag-10-Zeilen damit am Folgeabend. `scripts/truth_check.py`
(Vergleichs-Referenz) seit `#682` ebenfalls.
Messlauf für den Bestand: `settled_close_measure.yml` (read-only, Hand-Start).

## Kursverlauf ab Einstieg (seit 12.11.2026, outcome_path.jsonl)

**Zweck:** handelbares Ergebnisfeld, weil `max_gain_pct`/`max_drawdown_pct` ab dem
Einstiegstag D messen (laufendes Tief/Hoch inkl. D, also teils VOR dem Einstieg zum
Schluss D; Gipfel-Bericht 11.11.2026). Zielfeld der Vorabregistrierung
„Paper C handelbar“ (SESSION_HANDOVER.md, eingefroren 12.11.2026).

- **Skript** `scripts/outcome_path_update.py`, Workflow `.github/workflows/outcome_path.yml`
  (neuer Cron `53 23 * * 1-5` + Hand-Start; der erste Hand-Start nach dem Merge ist der
  Backfill ab 21.07.2026). Eigene concurrency-Gruppe.
- **Je Forward-Einstieg** (`(ticker, date)`, Export `provenance == forward` ∪
  `backtest_history.json` ohne Bootstrap, ab 21.07.2026) EINE Zeile, geschrieben erst,
  wenn der Close von Tag 10 endgültig ist (Folgetag ab 07:00 ET,
  `trading_date.last_settled_close_date`, seit 12.11.2026 / #681), danach nie neu:
  OHLC Tag 0–10 (`bars`), `close_d`, `max_gain_from_entry_pct` = max(High 1–10)/Close D − 1,
  `max_gain_from_entry_pct_net` (`apply_round_trip_haircut`), `max_drawdown_from_entry_pct`
  = min(Low 1–10)/Close D − 1, Kennzeichen `split_im_fenster`/`dividende_im_fenster`.
- **Kurse:** `auto_adjust=True`, EIN Abruf je Ticker, Kennzahlen innerhalb dieses Abrufs
  (Easy-Entscheid 12.11.2026). Tag 1–10 = nächste 10 US-Handelstage (`US_MARKET_HOLIDAYS`).
- **Unbekannt ≠ 0:** fehlender Tag / Halbzeile / leerer Ticker / Kalender-Abweichung →
  Kennzahlen `null` + `grund`; vorher `OUTCOME_PATH_RETRY_DAYS` (7) Tage erneut abrufen.
  Abruf-Fehler/Rate-Limit → nichts geschrieben, nächster Lauf (kein Retry im Lauf).
- **Datei** append-only, kein Prune, atomar (tmp + replace); ~12 600 Zeilen / ~15 MB in
  5 Jahren. Schreibt NIE in `matured_backtest_export.jsonl`. State `outcome_path_state.json`
  (nur Zählungen), Digest-Zeile „📈 Kursverlauf“ (läuft / noch nie / kaputt-überfällig).
- **BLINDHEIT:** Einstiege ≥ 24.10.2026 (Blindfenster 1, Fenster-Rollregel unten) werden nur
  geschrieben (und nur, wenn der Freeze-Block im Handover steht), nie ausgewertet, gezählt nach Ergebnis
  oder angezeigt — außer durch vorab eingefrorene Tests; ab Stichtag 1 gilt die Fenster-Rollregel.
  Log/State/Digest enthalten keine Kennzahl. Kein Score-/Filter-/Push-/Anzeige-Effekt.
- Test `scripts/mock_test_outcome_path.py` (inkl. MD5-Pin des Freeze-Blocks).
  **Rückweg:** Merge revertieren (Freeze-Revert wird im Block protokolliert); Datei und
  State können gelöscht werden, keine Bestandsdatei berührt.

## Minutenkurse Tag 1 (seit 13.11.2026, minute_bars/)

**Zweck:** Rohdaten für die Handelskosten-/Ausführungs-Frage (open_item
`handelskosten-messung`, Weg A), nachdem Geld/Brief aus yfinance für Nasdaq-Small-Caps
unbrauchbar war (Mini-Stopp 13.11.). Probe (Lauf 43520272302): 1-Min-Balken brauchbar,
Hoch/Tief passen zur Tageszeile, der letzte Minutenkurs ist NICHT der Schlusskurs
(Schlussauktion fehlt), Yahoo liefert nur ~30 Tage (20 Handelstage) zurück.

- **Skript** `scripts/minute_bars_update.py`, Workflow `.github/workflows/minute_bars.yml`
  (neuer Cron `41 13 * * 1-5` + Hand-Start; erster Hand-Start = Backfill bis ~30 Tage zurück).
- **Je Top-10-Einstieg** (`(ticker, D)`, Kandidaten wie `outcome_path`, ab
  `MINUTE_BARS_START_DATE`) EINE Zeile: 1-Min-Balken von **Tag 1** (nächster US-Handelstag)
  inkl. vor-/nachbörslich, Sitzung je Balken (`vor`/`reg`/`nach`); Tageszeilen D und Tag 1
  (`tageszeile_d`/`tageszeile_tag1` — Einstiegs-/Schlusskurs kommen weiter von dort);
  Prüf-Kennzeichen Hoch/Tief der regulären Minuten vs. Tageszeile (`MINUTE_BARS_HL_TOL_PCT`
  0,5 %, inklusiv) — **kein Ausschluss**. Minuten ohne Handel bleiben leer.
- **Abruf** erst wenn der Close von Tag 1 endgültig ist (`last_settled_close_date`);
  yfinance `1m prepost=True auto_adjust=False`, Fenster ≤ 7 Tage je Ticker, Tageszeilen
  `1d auto_adjust=False` (Stand zum Abrufzeitpunkt). Nicht mehr lieferbar → null +
  `ausserhalb_yahoo_fenster`; keine Minuten → Retry `MINUTE_BARS_RETRY_DAYS` (5), dann
  vormerken, null erst wenn ein späterer Lauf (anderer ET-Tag) ebenfalls leer ist.
  Rate-Limit → kein Retry, betroffene Ticker bleiben offen, nie halbe Zeilen.
- **Dateien** `minute_bars/<Tag1>.jsonl.gz`: append-only als weiteres gzip-Glied, kein Prune,
  deterministisch (`mtime=0`), ~70–95 MB in 5 Jahren (Schätzung); State
  `minute_bars_state.json` (nur Zählungen); Digest-Zeile „🕐 Minutenkurse“ (läuft / noch nie /
  kaputt-überfällig).
- **Keine Auswertung:** kein Score-/Ranking-/Push-/Anzeige-Effekt; Einstiege ≥ 24.10.2026 nur
  speichern (Blindfenster 1, Fenster-Rollregel unten; open_item `blindes-fenster-keine-weiteren-tests`). Test
  `scripts/mock_test_minute_bars.py`. **Rückweg:** Workflow per PR entfernen; Daten können
  gelöscht werden, keine Bestandsdatei berührt.

## Optionen in der Handelszeit (seit 16.11.2026, options_chain_intraday.jsonl)

**STILLGELEGT 16.12.2026 (Easy-Entscheid, nicht gelöscht):** Spanne Geld/Brief ATM-Paar
Median 49,5 % (11 Messtage, open_item `options-intraday-erster-lauf`). Der
`workflow_run`-Auslöser ist entfernt (nur Hand-Start), der Digest zeigt die feste Zeile
„🧾 Optionen Handelszeit: stillgelegt 16.12.2026“ und keine Mess-Warnung mehr (die
Warnung „Liste verkürzter Handelstage veraltet“ bleibt). Skript, Daten und State
unverändert. Rückweg: Revert. Der Text darunter beschreibt den Stand bis 16.12.2026.

**Zweck:** handelbare Optionskurse mit Aktienkurs für eine spätere, vorab festzulegende
Prüfung „Call + Put zusammen“ (open_item `erkundungsfeld-plan` Teil B). Die Nachtsammlung
`options_chain_raw.jsonl` (Abruf nach Schluss, Geld/Brief oft weit/veraltet, nur nächster
Verfall) bleibt unverändert.

- **Skript** `options_intraday.py`, Workflow `.github/workflows/options_intraday.yml`
  (seit 23.11.2026 **kein Zeitplan mehr**: `workflow_run` nach jedem Ende von „Daily Squeeze
  Report“ und „KI-Agent Squeeze Monitor“ auf main, dazu Hand-Start; die alten Slots 15:07/16:37/
  18:07 UTC starteten bei GitHub erst 22–01 UTC). Das Skript läuft nur an US-Handelstagen
  (`US_MARKET_HOLIDAYS`) im Fenster 10:00–15:30 ET — an verkürzten Handelstagen
  (`config.US_EARLY_CLOSE_DAYS`, Quelle NYSE-Kalender) bis Schluss − 30 min — und höchstens
  **einmal je Handelstag** (auch nach Rate-/Zeitlimit kein Nachholen am selben Tag). Digest:
  Warnzeile nach 3 Handelstagen ohne Messung und wenn die Liste verkürzter Tage für das
  laufende Jahr leer ist.
- **Top-10** = jüngster Postclose in `backtest_history.json` (Nicht-Bootstrap, Datum als Datum
  gelesen, nach `pool_position`). Am Vormittag gilt damit der Vorabend-Postclose (Einstieg =
  heutige Eröffnung), nicht ein Premarket-Stand. Fehlt der Postclose des letzten Handelstags,
  wird die ältere Top-10 trotzdem gesammelt, aber als `top10_aktuell: false` markiert (Digest
  „Top-10 vom TT.MM. (veraltet)“).
- **Je Ticker** zwei Verfälle: erster am/nach Tag 10 (`trading_date.nth_trading_day_after(D, 10)`)
  und der folgende; Strikes ±`OPTIONS_CHAIN_RAW_MONEYNESS_RANGE`; Felder wie Nachtsammlung +
  `spot`/`spot_time_utc` aus demselben Abruf (`option_chain(...).underlying`), `fetch_ts_utc`.
  Fehlt Kette oder Kurs → Zeile mit `grund`, nie 0. Rate-Limit → kein Retry, Rest `rate_limit`;
  Zeitlimit `DEADLINE_S` (600 s).
- **Dateien** nur angehängt; State `options_intraday_state.json` (nur Zählungen). Digest-Zeile
  „🧾 Optionen Handelszeit (TT.MM.): Kette x/10 · ATM-Paar y/x“.
- **Keine Auswertung, keine Anzeige, kein Score-/Filter-/Push-Effekt.** Test
  `scripts/mock_test_options_intraday.py`. Rückweg: Revert (Dateien dürfen liegen bleiben).

## Erkundungsfeld Stufe 1 (seit 17.11.2026, erkundungsfeld/)

**Zweck:** messen, ob eine aus FINRA + Yahoo nachgebaute Kandidatenliste (02.01.2025–02.07.2026)
unsere echte Top-10 abbildet (open_item `erkundungsfeld-plan`). **Keine** Renditen, **keine**
Treffer, **keine** Kurse nach dem jeweiligen Listentag (Handover §7·0a Ergänzung b).

- **Skript** `scripts/erkundungsfeld.py`, Workflow `.github/workflows/erkundungsfeld.yml` (nur
  Hand-Start, `probe` = FINRA-Feldprobe ohne Schreiben, `voll` = ganzer Lauf, committet nur
  `erkundungsfeld/`).
- **FINRA** `consolidatedShortInterest` je Stichtag (gelistete Stammaktien); nutzbar ab dem Handelstag
  nach Stichtag + 7 Handelstagen; Sonderschließung 09.01.2025 nur im Modul (`EXTRA_CLOSED`).
- **Nenner „Hybrid“:** Vorfilter FINRA-Bestand / SEC-Aktienzahl ≥ 5 % (SEC-Frames, Periodenende + 90 Tage
  ≤ Nutzbar-ab), danach heutiger Yahoo-Float, gekennzeichnet „Nenner heutig“; Marktkap = Kurs × Aktienzahl heute.
- **Kurse (Variante A):** ein Abruf je Ticker, harte Obergrenze 02.07.2026 (Feld) / 23.10.2026 (Vergleich);
  Merkmale für Tag t nur aus Zeilen ≤ t (Kürzungstest). Ranking über die unveränderte `score()`, 30 Namen.
- **Schwelle** (vorab, Easy 16.11.): Median Top-10-Namen in den ersten 30 ≥ 5 bestanden, 3–4 Grenzfall, < 3 nicht
  weiterbauen. Kein Konsument im Tool. Test `scripts/mock_test_erkundungsfeld.py`. Rückweg: Revert.
- **Ergebnis Stufe 1 (17.11.2026):** Median 3/10 → Grenzfall. **Fehl-Analyse** (Easy-Entscheid 17.11.,
  Modus `fehlanalyse`): je echtem Top-10-Namen außerhalb der ersten 30 genau eine Kategorie
  (FINRA / SEC-Nenner / Vorfilter / Yahoo / Filter-Bedingung / Rang > 30), Gegenrichtung (oft in den
  ersten 10, nie echt), Zählung „Vorfilter mit Float heute bestanden“. FINRA aus `finra_si.jsonl.gz`,
  SEC + Yahoo frisch, Kurse nur bis 23.10.2026; Export nur über `EXPORT_FELDER_ERLAUBT` (Merkmale vom
  Listentag, nie Renditen). Schreibt `fehlanalyse.json` + `fehlanalyse_faelle.jsonl.gz`.
- **rvol-Regel wie im Tool (Easy-Entscheid 17.11.2026, ein Fix + eine Wiederholungsmessung):** rvol >= 1,5
  ist kein harter Filter mehr, sondern Vorrang wie `generate_report.py` (`top10_vol`): mindestens 10
  Kandidaten über 1,5 → nur diese, sonst alle nach Score (`select_tool_order`). Plätze 11–30 werden bei
  geltendem Vorrang nicht mit Namen unter 1,5 aufgefüllt. Bericht `rvol_regel` zählt die aufgefüllten Tage.
  Schwelle unverändert; bleibt der Median unter 5 → Vorschlag „Feld schließen“, kein zweiter Fix.
- **GESCHLOSSEN (Easy-Entscheid 18.11.2026):** Wiederholungsmessung (Lauf 18.11. 08:39–09:15 UTC, vollständig)
  Median 2 / 3 / 3 in den ersten 10 / 20 / 30 → Grenzfall. Grund: Kandidatenkreis nicht nachbildbar (Auffüllen
  im Nachbau an 1 von 67 Tagen, im Tool an mindestens 58 von 67). Daten, Skript und Hand-Start-Workflow bleiben
  als Archiv; keine weiteren Läufe, kein zweiter Fix. Teil B (Optionen/Ausschlag-Wette) ebenfalls geschlossen
  (Lit-Check 18.11.2026).

## Datenprüfung Aktienbasis / Short Float (seit 17.11.2026, PR C)

**Anlass:** FGL 16.11.2026 — Yahoo-Marktkap 77.069 $ auf veralteter Aktienbasis (< Float × Kurs),
Yahoo-Short-Float 38,9 %, FINRA-Bestand 30.10. (28.526) / Float 609.806 = 4,7 % → FGL hätte den
US-Filter (≥ 15 %) nicht passiert. **Nur Kennzeichen + Rohwerte** — kein Effekt auf `score()`,
Conviction, Filter, Auswahl oder Reihenfolge (Wächter im Test).

- **Modul** `aktienbasis_check.py`, Aufruf in `main()` nach allen Short-Float-Korrekturen (Step 3c)
  und vor dem Postclose-Backtest-Append und dem Rendern, für Top-10 + Watchlist-Kandidaten (`_wl_outsiders_for_pool`). Raise-frei.
- **(a) Aktienbasis widersprüchlich:** Marktkap < `AKTIENBASIS_MCAP_FLOAT_FACTOR` (0,9) × Float × Kurs.
- **(b) Short Float abweichend:** FINRA-Bestand / Float weicht um mehr als
  `SHORT_FLOAT_FINRA_ABWEICHUNG_FAKTOR` (2) vom verwendeten Short Float ab (beide < 1 % → kein
  Kennzeichen). Stichtag = jüngster mit Veröffentlichung (`finra_publication_date`, 7 Handelstage)
  ≤ Berichtstag D; FINRA-Split-Kennzeichen (`stockSplitFlag`) wird ausgewiesen.
- **FINRA-Abruf** POST `consolidatedShortInterest` (Filter `symbolCode`, ohne Zugangsdaten),
  `FINRA_CSI_TIMEOUT_S` je Abruf, `FINRA_CSI_BUDGET_S` gesamt, Rate-Limit → kein Retry, Rest
  „nicht prüfbar“. Cache `finra_si_cache.json` (TTL 20 h, Prune 30 Tage), im Daily-Workflow committet.
  **Seit 22.11.2026:** jede Antwortzeile muss zum abgefragten Ticker gehören (`symbol_check`,
  Feld `_F_SYMBOL`); fremdes Symbol → `fremder_ticker`, fehlendes Feld → `symbol_fehlt` — beides
  „nicht prüfbar“, nie ein Kennzeichen, nicht gecacht. HTTP-Status ≠ 200 steht im Grund
  (`finra_http_<code>`). Cache-Einträge ohne `symbol_geprueft` werden neu abgerufen.
- **Persistenz:** Backtest-Feld `aktienbasis_pruefung` (forward-only, S10_OBSERVED; unbekannt =
  null): Marktkap, Float, Aktienzahl, Kurs, verwendeter Short Float + Quelle, FINRA-Bestand,
  Stichtag, Veröffentlichung, Split-Kennzeichen, FINRA-Short-Float, beide Kennzeichen mit Grund.
- **Anzeige:** bei (a) oder (b) „⚠ zweifelhaft“ in der Kachel Short Float (Tooltip mit Satz), Zeile
  in „Short-Daten“ („Short Float zweifelhaft — FINRA-Bestand ergibt 4,7 % …“), Marktkap-Zeile
  „⚠ widersprüchlich“ bei (a); Risiko-Text nennt bei (a) keine Marktkap (Risiko-Punkte gleich).
  Helfer `_aktienbasis_card_parts` (v1 == v2). Rundung: eine Nachkommastelle, Komma.
- **Digest:** „Datenprüfung Short Float (TT.MM.): x von n auffällig (Ticker)“ aus dem jüngsten
  Postclose — Hinweis, zählt nicht in die Digest-Klasse. Sind ALLE Einträge des Tages beim Short
  Float „nicht prüfbar“, steht zusätzlich eine Warnzeile mit den Gründen in den Alarmzeilen
  (`warn_line`, seit 22.11.2026).
- Test `scripts/mock_test_aktienbasis_check.py` (FGL-Fixture). Auswertung: open_item
  `datenpruefung-short-float-auswertung` (Entscheid 04.12.2026: nur kennzeichnen; Wiedervorlage nach Stichtag 1 oder 20.01.2027, was zuerst kommt). **Rückweg:** Revert; das Feld in
  alten Einträgen und der Cache dürfen liegen bleiben.

## Pool-Schatten (seit 22.11.2026, pool_schatten/)

**Zweck:** das Tool bewertet je Tag 20–59 Kandidaten (Median 35), zeigt aber nur 10; die
Tagesliste ist später nicht wiederherstellbar (Erkundungsfeld geschlossen 18.11.2026). Ein
eigenes Suchfeld aus derselben Grundgesamtheit: gesucht wird auf Rang 11+, bestätigt auf
den Top-10 (Easy-Entscheid 21./22.11.2026, open_item `pool-schatten`).

- **Modul** `pool_schatten.py`, Aufruf in `main()` im Postclose-Zweig direkt nach
  `_append_backtest_entries` (außerhalb der geschützten Zone `filter-top10-selection`),
  raise-frei. Schreibt `pool_schatten/JJJJ-MM.jsonl` (Monat des Berichtstags, Klartext,
  append-only, atomar), eine Zeile je Kandidat in `enriched`, Reihenfolge = Rang.
- **Zeile:** `date`, `ticker`, `rang` (Index in `enriched` = Score-Reihenfolge),
  `rang_vorrang`, `pool_size`, `rvol_vorrang`, `tag_regel` (`vorrang`/`auffuellen`/`notnetz`
  wie `top10_vol`), `top10`, `top10_regel`, `top10_anzeige_rang`,
  `top10_markierung_konsistent`, `score_auswahl` (Rang 11+: `score`; Top-10: `score_raw −
  finra_bonus_pts`, bei Kappung auf 100 null), `rang_konsistent`, `watchlist_bypass`,
  `price`, `bar_date`, `letzte_zeile`, `vintage_zeile` (Grund, Zeile bleibt), `source`,
  `source_pools`, `code_sha` (`GITHUB_SHA`), `merkmale` (alles am Objekt außer News/HTML/
  internen Schlüsseln; Werte > 2000 Zeichen in `merkmale_ausgelassen`). NaN/Inf → null.
  Felder mit Positions-/Nutzerbezug (`position*`, `entry_*`, `pnl*`, `token*`, `gist*`,
  `secret*`, `shares`, `thesis`, `lesson`) werden nie geschrieben (Datei ist öffentlich).
  Achtung beim Auswerten: `merkmale` der Top-10-Zeilen tragen spät veränderte Werte
  (`score` nach Glättung/Boost, Monster, Conviction) — verglichen wird nur über
  `score_auswahl`, nie über `merkmale.score`.
- **Nur lesen:** kein Abruf, keine Neuberechnung. Für Rang 11+ gibt es keine Teil-Scores
  (`score()` speichert keine Zwischenwerte). Keine Renditen, keine Folgekurse.
- **Gates:** Wochenende + Laufzeit-Gate des Vintage-Guards wie der Backtest-Append →
  nichts geschrieben. Seit 30.11.2026 außerdem: US-Feiertag (`trading_date.is_us_trading_day` +
  `config.US_MARKET_HOLIDAYS`, Grund „feiertag“) und Tag ohne eine einzige Zeile mit `bar_date` ==
  Berichtstag („kein_bar_des_tages“) → nichts geschrieben; verkürzte Tage schreiben normal.
  Die 32 Thanksgiving-Kopien vom 26.11.2026 (`bar_date` 2026-11-25) bleiben stehen: Zeilen mit
  `date` ≠ `bar_date` überspringt jede Auswertung. Idempotent: Berichtstag schon in der Monatsdatei → nichts.
- **Selbstkontrolle:** Top-10-Markierung gegen die nachgebildete Auswahlregel, Rangfolge
  gegen `score_auswahl` (Toleranz 0,01) → Kennzeichen + `log.warning`, kein Abbruch.
- **Digest:** „🗂 Pool-Schatten: läuft · letzter Tag · Zeilen · Kandidaten je Tag (Median)“
  (alle Monatsdateien); Warnzeile, wenn der jüngste Postclose-Tag aus `backtest_history.json`
  keine Zeilen hat (erst ab der ersten Zeile).
- **NUTZUNGSREGEL** (Fenster-Rollregel unten, Punkt 10/11): Rang-11+-Zeilen vom 22.11.2026 bis
  Stichtag 1 = Suchfeld **„Pool-Schatten 1“**; ab Stichtag 1 beginnt „Pool-Schatten 2“, blind mit
  Blindfenster 2. **Bis Stichtag 1 nur Merkmale und Zählungen — keine Folgekurse, Renditen oder
  Treffer, für keinen Ticker** (kurslose Zählungen erlaubt, im open_item `fenster-rollregel`
  vermerkt). Ab Stichtag 1 Rendite-Erkundung mit vorab festgeschriebener Regel, Suchbudget 10;
  jeder Fund ist „Hinweis, kein Beleg“ und braucht eine eingefrorene Bestätigung auf Blindfenster 2,
  nie auf Top-10-Zeilen derselben Tage. Der Vergleich „Top-10 gegen Rang 11+“ ist bis Stichtag 1
  nicht erlaubt. Zeilen mit `top10 = true` (Blindfenster-Daten) oder `watchlist_bypass = true`
  gehören nie dazu. Kein Konsument außer dem Digest.
- Test `scripts/mock_test_pool_schatten.py`. **Rückweg:** Revert; `pool_schatten/` bleibt liegen.

## Gewinn-Felder im Backtest (seit 14.11.2026)

Zwei additive Felder je neuem `backtest_history.json`-Eintrag (Easy-Entscheid
14.11.2026, forward-only, S10_OBSERVED, Schema v4). **Kein** Score-/Filter-/Push-/
Anzeige-Effekt; nie als Score-Feature lesen.

- **`earnings_surprise_pit`**: die Gewinn-Überraschung so, wie sie zum Laufzeitpunkt
  vorliegt — `surprise_pct`/`beat` = exakt der Karten-Wert
  (`generate_report._earnings_surprise_from_hist`, Quelle yfinance `earnings_history`
  = Yahoo quoteSummary earningsHistory), dazu `eps_actual`, `eps_estimate`,
  `quartalsende` (Quartalsende der verwendeten Zeile — Yahoo liefert **kein**
  Meldedatum), `neuestes_quartalsende` (≠ `quartalsende` → jüngste Zeile war
  unvollständig), `methodik`, `quelle`, `abgerufen_utc`; plus `letzter_termin_8k`
  = jüngstes SEC-8-K Item 2.02 mit `acceptance <= Report-Zeitpunkt` (Datum des
  letzten Gewinn-Termins). Nur US-Top-10 werden abgefragt; sonst `reason` =
  `nicht_abgefragt`. Unbekannt ≠ 0 (None + Grund).
- **`material_8k_events_14d`**: zweites 8-K-Fenster, 14 Kalendertage, gleiche
  item_codes, gleiche Point-in-time-Regel, ohne `matched_terms`-Scan
  (`MATERIAL_8K_14D_*`). `material_8k_events` (5 Tage) bleibt **unverändert** —
  eingefrorene Blöcke nennen seine Sammeldefinition.

Beide Werte kommen aus bestehenden Abrufen (`get_earnings_surprise_full` ersetzt den
Karten-Abruf, `material_8k.collect_material_8k_events(extras_out=…)` liest dasselbe
submissions-JSON) — kein zusätzlicher Netzabruf. Beleg: Log-Zeile `[earnings_fields]`
im Postclose, Digest-Zeile „🧾 Gewinn-Felder“ (Feldnamen aus
`config.EARNINGS_FIELDS_DIGEST_KEYS`). Test `scripts/mock_test_earnings_fields.py`.
Rückweg: Revert; die Keys lassen sich je Eintrag poppen (analog
`scripts/purge_material_8k_events.py`).

## Verwässerung — stilles Kennzeichen, SAMMLUNG (seit 22.11.2026)

Backtest-Feld `verwaesserung` je neuem Top-10-Eintrag (Postclose, forward-only, S10_OBSERVED;
Easy-Entscheid 22.11.2026, protected-ok b). Modul `verwaesserung.py` (pure), Quelle = dasselbe
`data.sec.gov/submissions`-JSON, das `material_8k` ohnehin je Top-10-Ticker holt
(`extras_out[t]["verw_quelle"]`, `material_8k.verw_source_from_submissions`) — **kein Abruf**.
- **Regel-Entwurf (beide gezählt, nichts festgeschrieben):** eng Form-Präfix `424B5`, breit `424B`;
  Annahme-Datum in ET zwischen D−179 und D UND Annahme ≤ Report-Zeitpunkt (nur
  `acceptanceDateTime`). Felder `verw_424b5_180d`/`anzahl_…`/`juengste_…_annahme_utc` und dasselbe
  für `424b`; Rohliste 365 Tage (424B*, S-3*, S-1*, F-3*, F-1*: form, acceptance_utc, accession),
  `recent_aelteste_utc`, `recent_files_vorhanden`, `rohliste_vollstaendig`, `cik`, `grund`.
- **Unbekannt ≠ 0:** keine CIK, `http_<code>` (`material_8k.HttpStatusError`; `material_8k_events`
  und die Zusatzwerte behalten ihren Grund `fetch_failed`), Zeitbudget erschöpft, „recent
  unvollständig“ (Zusatzdateien vorhanden und recent reicht nicht vor D−179) → null + Grund.
- **Pool-Schatten** (schema_v 2): `cik` + `cik_grund` je Zeile aus dem im Lauf gemerkten CIK-Index
  (`material_8k.last_cik_index()`), kein Kennzeichen, kein Abruf.
- **Digest:** „🧾 Verwässerung (TT.MM.): X von N mit 424B5 · Y mit 424B · Z unbekannt (Gründe)“;
  alle unbekannt → Warnzeile in den Alarmzeilen. Pool-Schatten-Zeile zählt „CIK x/y (fehlt: …)“.
- **NUTZUNGSREGEL:** Status SAMMLUNG. Keine Auswertung gegen Kurse/Treffer ohne Easys ausdrücklichen
  Entscheid und vorab festgeschriebene Regel; Top-10-Zeilen sind Blindfenster-Daten (nur speichern
  und zählen; Fenster-Rollregel unten); kein Score-Input (Look-ahead-Konvention wie `material_8k_events`); keine Anzeige.
  Details, Einwand zur 424B5-Regel und Wiedervorlage: open_item `verwaesserung-sammlung`.
- **Raise-frei:** `build()`/`log_line()` fangen jede unerwartete Ausnahme im Modul ab → null-Block mit
  `grund = "interner_fehler: <Typ>"` + Log-Warnung (die Eintrags-Schleife in `_append_backtest_entries`
  hat keinen äußeren Schutz); im Digest unbekannt mit Grund, bei Auftreten Warnzeile.
- Test `scripts/mock_test_verwaesserung.py`. **Rückweg:** Revert; das Feld ist ein benannter Schlüssel
  und einzeln entfernbar (Muster `purge_material_8k_events`).

## Sucher-Schatten 1 (seit 06.12.2026, sucher_schatten/)

**Zweck:** zweiter Kandidaten-Sucher als stiller Schatten (Easy-Entscheid 05.12.2026). Der
Kandidatenkreis besteht seit 26.05.2026 nur aus Yahoo (Finviz-Screener tot, open_item
`finviz-screener-ausfall`; Finviz wird NICHT repariert). Der Sucher liest FINRA
`consolidatedShortInterest` und sammelt Kandidaten, die der Yahoo-Kreis nicht hat.

- **Modul** `sucher_schatten.py`, Aufruf in `main()` im Postclose-Zweig direkt nach dem
  Pool-Schatten (übergibt nur Ticker-Mengen von `enriched`/`top10`, gleiche Guard-Uhrzeit
  `_vg_now_et` wie #773), raise-frei. Schreibt `sucher_schatten/JJJJ-MM.jsonl` (append-only,
  atomar), sonst nichts. Premarket/Intraday: kein Aufruf.
- **Quelle:** je Lauf 3 Abrufe (Anker-Symbol AAPL für die Stichtage, dann je Regel-Zweig ein
  server-gefilterter Abruf auf den jüngsten Stichtag mit Veröffentlichung ≤ D,
  `finra_publication_date`). Gemessen 06.12.2026: 1,6–3,5 s. Budget 45 s, Rate-Limit → kein Retry.
- **Regel `v1-2026-12-06`** (vor dem Bau festgeschrieben, nur aus Merkmalen, nie an Treffern
  getunt): Markt NNM/SC/NYSE/AMEX, Symbol 1–5 Großbuchstaben, ADV ≥ 100 000 und
  (A) DTC ≥ 20 oder (B) Short-Bestand +25 % zum Vorstichtag mit DTC ≥ 5 ohne Split-Kennzeichen.
  Zählung: 15.10. 57, 30.10. 52, 13.11. 42 Kandidaten.
- **Zeile** je Kandidat und Berichtstag D: `date`, `ticker`, `run_ts`, `berechnet_utc`, `quelle`,
  `stichtag`, `veroeffentlicht`, `regel_version`, `regel_zweig`, `merkmale` (FINRA-Felder +
  Split-Richtung aus `finra_split_liste.jsonl`), `im_yahoo_pool` (ohne Watchlist-Bypass),
  `im_top10`, `im_watchlist` (persönliche Watchlist, Filter-Bypass), `code_sha`,
  `schema_v`. Der Stichtag bleibt ~2 Wochen gleich; täglich neu ist die Mitgliedschaft im
  Yahoo-Kreis/Top-10.
- **Schutz:** Wochenende, Feiertag, Vintage-Guard, „kein Bar des Tages“ → nichts, kein Abruf.
  Steht D schon mit einer gültigen Zeile in der Datei → kein Abruf, nichts (ein Stichtag je
  Tag); zusätzlich Doppelschutz je (date, ticker) nur gegen gültige Zeilen (`row_valid`). Antwort leer bei beiden
  Zweigen, abgeschnitten (≥ 5000), Filter ignoriert, HTTP-Fehler → nichts geschrieben.
  Privatsphäre-Riegel wie Pool-Schatten. Keine `.gitattributes`-union (wie Pool-Schatten /
  Split-Liste: union würde bei zwei parallelen Läufen Doppelzeilen erzeugen).
- **Digest:** „🔎 Sucher-Schatten: läuft · letzter Tag · Zeilen · am letzten Tag n (A x · B y), davon
  nicht im Yahoo-Kreis“;
  🔴-Warnzeile, wenn die letzten 3 Postclose-Tage keine Zeile haben (erst ab der ersten Zeile).
- **NUTZUNGSREGEL (§7·0b):** bis Stichtag 1 nur Merkmale und Zählungen — keine Folgekurse,
  Renditen oder Treffer für keinen Ticker dieser Datei; der geplante Riegel
  `folgekurse_erlaubt()` gilt auch hier. Kein Score-/Filter-/Auswahl-/Boost-/Anzeige-/Push-Effekt;
  einziger Leser ist der Digest. Test `scripts/mock_test_sucher_schatten.py`.
  **Rückweg:** Revert; `sucher_schatten/` darf liegen bleiben.

## FINRA-Split-Liste (seit 30.11.2026, finra_split_liste.jsonl)

**Zweck:** stille Sammlung (Easy-Entscheid E4, RETO-Bericht 30.11.2026), welche Symbole FINRA je
Short-Interest-Stichtag mit `stockSplitFlag` („Split im Meldezeitraum“, ohne Richtung) kennzeichnet —
für Pool-Schatten-Ränge 11+ gibt es das Kennzeichen sonst nicht (nur Top-10/Watchlist über
`aktienbasis_check`).

- **Skript** `scripts/finra_split_liste.py`, eigener Schritt „FINRA-Split-Liste sammeln“ im Tageslauf
  (`continue-on-error`, `timeout-minutes: 3`, Skript endet immer mit 0 — bricht den Tageslauf nie ab).
- Stichtage über einen Anker-Abruf (AAPL) ab 15.10.2026; je **veröffentlichtem** Stichtag
  (`finra_publication_date` < heute), der noch fehlt, **ein** gefilterter Abruf (settlementDate +
  stockSplitFlag „S“). Der erste Lauf holt 15.10., 30.10. und 13.11.2026 nach.
- Zeile je Stichtag: Symbol, Bestand, Vorbestand, Faktor vorher/jetzt, Hinweis
  `zusammenlegung_wahrscheinlich` (≥ 3) / `teilung_wahrscheinlich` (≤ 1/3) / `unklar` — Hinweis, kein Beleg.
- Plausibilität: Zeilen ohne den Stichtag oder ohne „S“ (Filter ignoriert) oder Antwort an der
  Abruf-Grenze → nichts geschrieben, Grund in der Logzeile `[finra_split_liste] …`. Rate-Limit → Ende,
  kein Retry. Append-only.
- **Keine Kurse, kein Score-/Filter-/Push-/Anzeige-Effekt**, kein Konsument im Code. Auswertung nur nach
  §7·0b (Fenster-Rollregel). Test `scripts/mock_test_finra_split_liste.py`. **Rückweg:** Revert; die
  Datei darf liegen bleiben.

## Fenster-Rollregel für die Edge-Suche (seit 24.11.2026)

Volltext: SESSION_HANDOVER §7·0b (Easy-Entscheid 24.11.2026); Zähler, Mehrfachtest-Zählung und
Wiedervorlage im open_item `fenster-rollregel`. Kurz:

- Fenster sind **zeitlich** geteilt und gelten für alle Zeilen eines Tages gleich. **Blindfenster 1** =
  Einstiege ≥ 24.10.2026: nur speichern, zählen, Auswertung durch vorab eingefrorene Tests;
  Prädiktorwerte dürfen angezeigt werden, Ergebnisfelder nicht.
- **Stichtag 1 ist ein Ereignis:** alle Tests mit Blindheits-Wortlaut ausgewertet (Paper C Replikation,
  Paper C handelbar, Hypothesen Stufe 2, H-I Rendite, K1/K2, SUW); Easy bestätigt das Datum. Ein
  einheitlicher Stichtag, keine Teilöffnung.
- Danach wird Blindfenster N zu **Suchfeld N**: Regeltext vorher pushen, eine Rechnung je Regel, Zählung
  vor Rendite, Hälften-Regel, „Hinweis, kein Beleg“; **Suchbudget 10** je Suchfeld; jeder Hinweis braucht
  eine eingefrorene Bestätigung auf Blindfenster N+1.
- Tests über den Stichtag hinaus laufen unverändert; keine Protokoll-/Erratum-Änderung nach Einsicht
  (außer technisch, Easy-Entscheid, Vermerk), kein Ermessen beim Lauf, Vermerk-Pflicht für lange Läufer.
- **Pool-Schatten 1** = Rang-11+-Zeilen 22.11.2026 bis Stichtag 1: bis Stichtag 1 **nur Merkmale und
  Zählungen, keine Folgekurse/Renditen/Treffer**; ab Stichtag 1 Rendite-Erkundung (Suchbudget 10),
  Bestätigung auf Blindfenster 2; „Top-10 gegen Rang 11+“ bis Stichtag 1 nicht erlaubt. Danach
  Pool-Schatten 2, blind mit Blindfenster 2.
- **Kurslose Zählungen** (Häufigkeiten/Verteilungen von Merkmalen in Pool-Schatten und Top-10) sind ab
  sofort erlaubt, werden im open_item `fenster-rollregel` vermerkt und zählen nicht gegen das Suchbudget.
- Freeze-Blöcke bleiben unverändert („blind“ dort = Blindfenster 1).
- **Anzeigen verdeckt (seit 13.12.2026):** Backtest-Panel, Knaller-Label-Referenz und die
  Beispielzeilen des Wahrheits-Abgleichs (Digest S16, truth_check-Log) zeigen für Einstiege ab
  `fenster_riegel.anzeige_verdeckt_ab()` (24.10.2026) keine Renditen/Folgekurse („verdeckt bis
  Stichtag 1“); die Grenze fragt `folgekurse_erlaubt` (keine zweite Regel), Zählungen bleiben.
  Neue Anzeigen von Folgekurs-Feldern nutzen dieselbe Grenze. Test `scripts/mock_test_blindfenster_anzeige.py`.

### Technischer Riegel §7·0b und Paper C Replikation (seit 11.12.2026, PR A)

- **Riegel** `fenster_riegel.folgekurse_erlaubt(einstieg, quelle=, freeze_family=, block_md5_geprueft=)`:
  solange `config.FENSTER_STICHTAG_1 = None` gilt: Pool-/Sucher-Schatten **nie**; Top-10 vor
  24.10.2026 ja; Top-10 ab 24.10.2026 nur für eine eingetragene Freeze-Familie
  (`FREEZE_FAMILIEN_BLINDFENSTER_1`) nach geprüfter Block-MD5. Ist der Stichtag gesetzt, bricht der
  Riegel ab, bis die Regeln danach per eigenem PR gebaut sind. Er rechnet nichts und ändert nichts.
- **Lint** `scripts/lint_fenster_riegel.py` (pr-checks): jede `.py` im Root/`scripts/`, die eine
  Folgekurs-Quelle anfasst (`outcome_path`, `minute_bars`, Pool-/Sucher-Schatten, gereifter Export,
  `max_gain*`, `max_drawdown*`, `return_Nd`/`return_{…}`, `forward_Nd`/`forward_{…}`), muss den
  Riegel aufrufen (echter Aufruf im Code, per AST) oder mit Grund auf `AUSNAHMEN` stehen (Bestand
  11.12.2026). Veraltete Ausnahmen sind ebenfalls rot. Grenze: prüft nicht, was eine Datei mit
  erlaubten Zeilen tut; `mock_test_*`, `lint_*` und Workflow-Inline-Python nicht gescannt.
- **Paper C Replikation** `scripts/paper_c_replikation_eval.py`: läuft **automatisch** im
  Health-Check-Digest (Easy-Entscheid 11.12.2026, Schalter `EVAL_AUTORUN_ENABLED`, nie im dry_run),
  sobald n ≥ 300 nach Block Punkt 2–3 (Export, forward, Einstieg ≥ 24.10.2026, Dedup, ohne die
  Doppellauf-Einträge FUBO 07.12./CCCC+DFH 09.12., Prädiktor und `max_gain_pct` endlich). Genau ein
  Lauf: Sperre über `family = paper_c_replikation` in `eval_results.jsonl` (geprüft vor dem Block, damit
  das Verdikt auch nach einem späteren Protokoll-Nachtrag angezeigt wird); MD5-Pin des Blocks;
  Lauf-Ort-Guard (Actions, main). Vorher nur die Zählzeile „🧪 Paper C Replikation: n = x/300“ —
  „max_gain endlich“ ist reine Zählung, kein Wert in Log oder Ausgabe. `paper_c_eval.py` bleibt
  byte-gleich (SHA-256-Pin im Test; der erste Lauf wird aus einer Fixture byte-gleich nachgerechnet).
  Tests `scripts/mock_test_paper_c_replikation_eval.py`, `scripts/mock_test_fenster_riegel.py`.

## Push des Tageslaufs: Wiederholung und Notnetz (seit 01.12.2026, Kurzplan B PR 1)

`scripts/commit_and_push.py` übernimmt im Schritt „Commit and publish report“ Rebase und Push
(der `git add`-Block und `git commit` bleiben im Workflow):

- bis **5 Versuche** (Pausen 10/20/40/60 s = 130 s, Job-Timeout 10 min);
- Konflikt in einer Datei, die nicht auf `.json` endet, oder JSON-Konflikt **ab Versuch 2** →
  laut scheitern (Rebase abbrechen, nichts pushen) — die Wiederholung löst die stille Regel nie
  häufiger aus als vorher;
- JSON-Konflikt im **1. Versuch** wie bisher „Stand des anderen Laufs“ (`--ours` im Rebase), jetzt mit
  Log-Zeile und Eintrag in `push_conflict_log.jsonl` (union). Ersatz durch die Besitz-Tabelle kommt mit
  Kurzplan B PR 2 (eigener Kurzplan + Mini-Stopp);
- bei Fehlschlag: Artefakt `push-notnetz-<Run>` (Patch + geänderte Dateien, 14 Tage), ntfy-Meldung mit
  Tap-Weg; die Digest-Zeile „POSTCLOSE“ nennt den Tap-Weg. **Nachholen ohne Datei-Arbeit:** Tageslauf
  neu starten, Phase `postclose`, bis 09:30 ET des Folgehandelstags (Vintage-Fenster); das Artefakt ist
  nur letzte Reserve.

Test `scripts/mock_test_commit_and_push.py` (Wegwerf-Repos, ohne Netz). Der KI-Lauf nutzt den alten Block
noch (Umstellung erst nach Entscheid). **Rückweg:** Revert (Workflow-Block, Skript, `.gitattributes`-Zeile);
`push_conflict_log.jsonl` darf liegen bleiben.

## Nachhol-Wächter Postclose (seit 02.12.2026)

`scripts/nachhol_waechter.py` startet den Tageslauf mit `run_phase=postclose` per
`workflow_dispatch`, wenn der Postclose für den letzten Handelstag D fehlt
(Easy-Entscheid 01.12.2026; GitHub verschob den 21:37-Zeitplan 27.10.–01.12. um
3,2–12,5 h, am 01.12. kam er gar nicht).

- **Wo:** letzter Schritt vor dem Totmann-Ping im KI-Lauf (`if: always()`,
  `continue-on-error`) und eigener Workflow `nachhol_waechter.yml` (07:07, 10:07,
  12:37 UTC = 00:00–09:00 ET in Sommer- und Winterzeit; eigene concurrency-Gruppe,
  schreibt nichts ins Repo).
- **Regeln (`decide`, pure):** D = letzter US-Handelstag strikt vor dem ET-Datum
  (`config.US_MARKET_HOLIDAYS`; verkürzte Tage zählen) → frühestens ab 00:00 ET nach D,
  höchstens bis `postclose_window_end(D)` − 30 min und an JEDEM Kalendertag nur vor
  09:00 ET (sonst wäre am Wochenende/Feiertag der Berichtstag der Kalendertag selbst —
  Guardian #773; Test: jeder Start hat `report_trading_date == D` und Phase postclose); nur wenn `backtest_history.json` auf
  main keinen Nicht-Bootstrap-Eintrag für D hat; nicht, wenn ein Tageslauf läuft oder
  wartet; höchstens 2 Wächter-Starts je D (gezählt über die Lauf-Liste,
  `github-actions[bot]`). Unbekannt → nie starten.
- **Meldung:** ntfy „Postclose TT.MM. nachgeholt“ bzw. „Wächter-Start gescheitert“
  (Exit 1, kein Retry). Ein verlorener Tag erscheint im Digest weiter über S15/S12.
- **Doppelläufe** (verspäteter Zeitplan-Lauf nach dem Wächter-Lauf): Tages-Datensätze sind
  über ihren Schlüssel geschützt (`backtest_history`, `pool_schatten`, `exit_shadow_log`,
  `finra_split_liste`, `options_oi_history`, `apewisdom`, `news_coverage_history`, seit diesem
  PR auch `suw_daily.jsonl` über (datum, ticker); `append_daily` schreibt an
  Nicht-Handelstagen außerdem nichts). **`suw_daily` nur aus gültigem Lauf** (Nachtrag
  03.12.2026): `_apply_treffer_score` fragt vor dem Anhängen denselben Vintage-Guard wie der
  Backtest-Append (`backtest_history._vintage_gate_decision`, Laufzeit-Teil); verworfen →
  keine Zeile, Logzeile „suw_daily nicht geschrieben — Vintage-Guard: <Grund>“. Der
  Doppelschutz zählt nur gültige Bestandszeilen (`treffer_score._row_valid`: Handelstag und
  Guard zum Zeitpunkt `berechnet_utc`) — die ungültigen Zeilen vom 26.11. (Feiertag), 02.12.
  17:01 UTC und 03.12. 21:09 UTC (before_close) blockieren keinen späteren gültigen Lauf.
  Auch die Leser (`load_last_postclose`, `load_last_value_per_ticker`: Anzeige-Rückfall,
  Digest-Zeile) überspringen ungültige Zeilen; der Digest-Workflow installiert dafür
  yfinance (der Guard liegt in `backtest_history`). **Tagesschutz (seit 08.12.2026,
  Easy-Entscheid):** der Schlüssel (datum, ticker) allein ließ eine abweichende Top-10 des
  zweiten Laufs durch (07.12.2026: FUBO als 11. Eintrag in `backtest_history` und
  `suw_daily`, Zeile bleibt mit Vermerk, open_item `doppellauf-0712-fubo`). Jetzt hängen
  `_append_backtest_entries` (Nicht-Bootstrap-Einträge für den Berichtstag vorhanden) und
  `append_daily` (gültige Zeilen für `datum` vorhanden) für diesen Tag nichts mehr an; Rolling-
  Updates laufen weiter. Noch nur über (ticker, Datum) geschützt: `options_chain_raw`
  (07.12. ebenfalls FUBO aus dem zweiten Lauf). Test `scripts/mock_test_tagesschutz.py`.
  Backtest-Append, Pool-Schatten und
  `suw_daily` entscheiden mit EINER Uhrzeit (`_vg_now_et`, gemessen nach der KI-Berechnung). Lauf-Logs (`score_inflation_log`,
  `coverage_history`, `provider_health`, `health_check_log`, `vintage_guard_log`) bekommen
  je Lauf eigene Zeilen mit Zeitstempel — ein zweiter Lauf erzeugt dort eine zweite
  Lauf-Zeile, wie heute schon bei Hand-Starts. Mitgezählt bei den 2 Starts wird auch ein
  Start durch `redeploy-on-source-change.yml` (derselbe Bot; konservativ).
- **Rechte:** `GITHUB_TOKEN` mit `actions: write`; kein neues Secret im Repo.
- **Externer Auslöser (seit 04.12.2026, Easy-Entscheid; A5 nur hierfür aufgehoben):** ein
  Cloudflare-Worker (`cloudflare/waechter-trigger/`, nur `scheduled`, `30 5,8,12 * * *` UTC)
  startet `nachhol_waechter.yml` mit Eingabe `quelle=cloudflare` (Laufname „Nachhol-Wächter
  (quelle cloudflare)“). Schlüssel = fine-grained PAT nur „Actions: Read and write“ auf
  Aktien-Update, 365 Tage, nur als Cloudflare-Secret (nie Repo/Chat/Log/URL). Digest-Zeile
  „🛰 Externer Auslöser: letzter extern ausgelöster Wächter-Lauf vor X h“ (`extern_ausloeser.py`,
  Digest-Workflow `actions: read`), Alarmzeile rot ab 26 h, gelb wenn Lauf-Liste unlesbar;
  vor dem ersten externen Lauf nur Hinweis, ab 11.12.2026 gelb (nie dauerhaft still). Wartet ein Tageslauf ≥ 30 min in der Schlange,
  meldet der Wächter das per ntfy — nur im externen Lauf (höchstens 3×/Tag), kein zweiter
  Start. Kein ntfy aus dem Worker (Topic nicht beim Fremd-Anbieter). Ablauf-Erinnerung:
  open_item `cloudflare-ausloeser-schluessel`. Test `scripts/mock_test_extern_ausloeser.py`.
  Rückweg: Schlüssel widerrufen, Cron im Worker löschen; Digest-Zeile per PR entfernen.
  Ein so gestarteter Lauf löst keine `workflow_run`-Folgen aus (GitHub-Regel); Anstöße
  innerhalb des Tageslaufs (KI, Digest, Ping) laufen normal.

Test `scripts/mock_test_nachhol_waechter.py`. **Rückweg:** Revert (Schritt im KI-Lauf,
Workflow, Skript); `append_daily` fällt auf reines Anhängen zurück.

### Frühausstieg bei Doppellauf (seit 17.12.2026, Easy-Entscheid)

`scripts/fruehausstieg.py`, Schritt „Frühausstieg bei Doppellauf prüfen“ direkt nach
„Resolve run phase“ im Tageslauf. Ein **Zeitplan**-Postclose (`schedule`), für dessen
Berichtstag D (`trading_date.report_trading_date`) auf origin/main schon
Nicht-Bootstrap-Einträge in `backtest_history.json` stehen, endet grün: kein Bericht,
kein Commit, kein KI-/Digest-Anstoß; der Totmann-Ping bleibt. Anlass: Der Wächter holt
nach, GitHub startet den verspäteten Zeitplan-Lauf später doch noch (07.12.2026 FUBO in
`options_chain_raw`, doppelter Haiku-Durchgang, Anzeige überschrieben).
- Hand-Start, Wächter-Start und Redeploy (`workflow_dispatch`) laufen **immer** normal.
- Unbekannt (Datei unlesbar, Abruf scheitert, Ausnahme, Schritt scheitert) → Lauf normal.
- Grenze: startet der zweite Lauf, während der erste noch rechnet, läuft er wie bisher
  (der Tageslauf hat keine concurrency-Gruppe; Tagesschutz bleibt das Netz).
- Liest nur; keine Score-/Filter-/Auswahl-Logik berührt. Test
  `scripts/mock_test_fruehausstieg.py`. **Rückweg:** Revert.

## Totmann-Signal an healthchecks.io (seit 02.11.2026)

**Zweck:** Ein Wächter, der selbst per GitHub-Zeitplan läuft (Health-Digest,
S8/S11/S12), fällt bei einem Zeitplan-Stillstand mit aus (Beleg 02.11.2026:
06:03–15:53 UTC keine geplanten Läufe, Digest meldete trotzdem „✅ OK“).
Deshalb meldet sich jeder **erfolgreiche** Lauf bei healthchecks.io; bleibt das
Lebenszeichen zu lange aus, alarmiert healthchecks.io **von außen** (E-Mail /
ntfy) — unabhängig davon, ob GitHub überhaupt noch Läufe startet.

**Mechanik:** letzter Schritt „Totmann-Ping healthchecks.io“ in
`daily-squeeze-report.yml` und `ki_agent.yml` (`if: success()`,
`continue-on-error: true`, `timeout-minutes: 1`) ruft `scripts/hc_ping.sh`.
Kein `/fail`-Ping. Fail-soft: Secret leer → übersprungen (eine Log-Zeile);
URL nicht `https://hc-ping.com/…` → kein Request; Ping-Fehler → Warnung, der
Lauf bleibt **grün**. Das Skript endet immer mit 0, gibt die URL nie aus und
schickt keinen Inhalt (leerer GET; `curl -m 10 --retry 2`). Test:
`scripts/mock_test_hc_ping.py`.

**Bedeutung des Pings:** „Lauf hat stattgefunden und ist grün durchgelaufen“
— NICHT „Daten sind gut“. Datenqualität bleibt Sache der Health-Checks
(S1–S14) und der Alters-Anzeigen in der App. Ein KI-Lauf, der mangels Tickern
früh endet (`parse_monitored_tickers()` leer → `return`), pingt trotzdem.

**Secrets (Repo → Settings → Secrets and variables → Actions):**
`HC_PING_URL_DAILY`, `HC_PING_URL_KI` — je die Ping-URL eines eigenen
healthchecks.io-Checks. Kein GitHub-Token beim Fremd-Anbieter nötig; ein Leck
der Ping-URL erlaubt nur falsche „lebt noch“-Meldungen. Abschalten = Secret
löschen.

**Einrichtung bei healthchecks.io (empfohlene Schwellen, gemessen 16.09.–
02.11.2026):**

| Check | Typ | Einstellung | Begründung |
|---|---|---|---|
| KI-Agent | Simple | Period **6 h**, Grace **6 h** (Alarm nach 12 h Stille) | der stündliche Cron startet faktisch nur 3–7×/Tag, normale Lücken bis **10,6 h** |
| Daily-Run | Cron | `17,37 6,21 * * 1-5`, Zeitzone **UTC**, Grace **12 h** (seit #656 Postclose 21:37 statt 21:17; ein Cron-Ausdruck kann 06:17 und 21:37 nicht getrennt abbilden — die Zusatzzeiten 06:37/21:17 liegen nur 20 min daneben und fallen in dieselbe Grace; Alternative: zwei Checks `17 6 * * 1-5` + `37 21 * * 1-5`). **Muss in healthchecks.io von Hand nachgezogen werden.** | Premarket kommt 5,1–**9,6 h**, Postclose 2,4–5,3 h zu spät |

Benachrichtigung in healthchecks.io einstellen (E-Mail oder ein eigenes
ntfy-Topic — den produktiven `NTFY_TOPIC` nicht beim Fremd-Anbieter
hinterlegen).

**Rückweg:** Merge-Commit reverten — oder einfach die Secrets löschen
(Ping aus, Workflows unverändert grün).

---

## Arbeits-Regeln für Claude Code (Process-Anker)

Vier Prinzipien, die sich über die Sessions als robust erwiesen haben
und für jeden Auftrag gelten.

### Vorsichts-Prinzip: read-only Diagnose vor jeder Code-Änderung

Bei nicht-trivialen Themen (mehr als 1-2 Zeilen Refactor, Schema-
Erweiterung, Logik-Touch) zuerst **Diagnose-Auftrag** anfragen oder
selbst durchführen — Source-Inspektion, Aufruf-Ketten-Audit,
Daten-Empirik. Easy nutzt häufig den Trigger „NUR DIAGNOSE, kein Code,
kein PR" → strikt einhalten, keine Code-Änderung produzieren.

Wirkung: Fehl-Refactors und Symptom-Verschiebung werden vermieden.
Beispiele aus Sessions 12.-16.05.2026:
- Tier-3-success_check-Bug-Klasse zuerst diagnostiziert (4 Provider
  betroffen), dann gemeinsam gefixt.
- Score-Inflation-Empirik vor PR-α-Plan ausgewertet (Mean-Drift +3.87
  Pkt belegt).
- KI-Agent-Coverage-Phase-2 erst nach Conviction-Coverage-Phase-1
  (sonst Push-Gating broken).

### Trading-Wert-Filter

Vor jedem PR die Frage: **„bringt das Trading konkret weiter?"** Wenn
die Antwort „rein Engineering-Hygiene, kein Trade-Impact" ist, kommt
der PR ans Ende der Prioritätenliste — nicht als heutige Arbeit.

Beispiele heute:
- ✓ KI-Agent-Coverage Phase 2 (Easy bekommt KI-Score für seine
  4 Positionen)
- ✓ Padding-Skalierung iPhone (User-Symptom direkt adressiert)
- ✗ RS-vs-Sektor-Cleanup (technisch tot, aber kein Trading-Wert →
  Backlog statt heute)
- ✗ Earliness-V1-Pfad entfernen (Rollback-Wert > Cleanup-Wert,
  Wiedervorlage nach 30 d V2-Stable)

### Zeit-Schätzungs-Regel

Claude überschätzt Aufwand typisch **2-3× zu hoch**. Beispiel:
„~110 min für Konfidenz-Wasserzeichen Phase 2" → tatsächlich ~30 min
implementiert. Bei nächster Schätzung bewusst kürzen oder
Easy-Feedback einbauen statt zu raten.

Hintergrund: viele Patterns sind heute etablierte Routine
(Mock-Test-Pattern, em-Padding-Fix, `<details>`-Accordion). Was beim
ersten Mal 60 min war, ist beim fünften 15 min.

### Uhrzeit-Regel

Claude kennt die echte UTC-Uhrzeit nicht zuverlässig (Modell-Trainings-
Cutoff vs. Live-Zeit). Bei zeit-abhängigen Diagnosen — Cron-Slot-
Wartezeit, „läuft der Workflow heute schon?", Fenster-Berechnungen —
immer Easy fragen statt zu raten. Beispiel: Health-Check-Digest-Cron-
Drop-Diagnose 16.05. → ohne aktuelle UTC-Zeit nicht entscheidbar.

Bei `date -u`-Verfügbarkeit im Sandbox-Bash kann Claude das selbst
prüfen — aber bei Berlin-Zeit-Konvertierungen und „in N Stunden"-
Schätzungen vorsichtig bleiben.

### Block-1-Pflicht (Session-Handover ohne Rückstand, ab 09.10.2026)

**Ziel:** Handover-Pflege darf Easy nie mehr belasten — der Rückstand
zwischen `main` und `SESSION_HANDOVER.md` Block 1 („## 1) HEUTE
IMPLEMENTIERT") soll strukturell gar nicht erst entstehen, statt nur
per Session-Disziplin nachträglich aufgeräumt zu werden.

**Seit 17.11.2026 (Easy-Entscheid, Weg a) — Eintrag als DATEI, nie
mehr direkt in `SESSION_HANDOVER.md`.** Gilt für JEDE Sitzung (auch
Wächter, Lit-Check, Monatsrundgang) und jeden PR:

- Der Block-1-Eintrag ist eine eigene Datei
  `handover_eintraege/<JJJJ-MM-TT>_<slug>.md` (slug: a-z, 0-9, `-`;
  Datum = Datum im Titel). Erste Zeile `### TT.MM.JJJJ — Titel`, danach
  der Eintrag wie bisher; der ERSTE Aufzählungspunkt beginnt mit der
  eigenen PR-Nummer in Backticks (`` - `#NNN` (Branch …`` — im Entwurf `` `#?` ``, vor Ready
  durch die echte Nummer ersetzen — pr-checks ist sonst rot). Keine
  `#`/`##`-Überschriften, kein weiteres `###`, keine
  VORABREGISTRIERUNG/ERRATUM, keine Marken im Eintrag.
- **Den Bereich zwischen `<!-- BLOCK1-AUTO-START` und
  `<!-- BLOCK1-AUTO-END -->` in `SESSION_HANDOVER.md` NIE von Hand
  ändern** — ihn schreibt nach dem Merge allein der Bot-Workflow
  `handover_block1.yml` (`scripts/handover_block1.py`; nur dieser Bereich,
  Byte-Vergleich davor/danach, MD5 der Freeze-Blöcke, committet nur
  `SESSION_HANDOVER.md`). Der Altbestand darunter bleibt unverändert.
  Andere Abschnitte des Handovers (Wiedervorlagen, §4 …) ändert ein PR
  weiterhin direkt.
- pr-checks-Schritt „Handover Block 1“ ist rot bei fehlerhafter
  Eintragsdatei, `#?` oder Änderung im erzeugten Bereich.
- **Prüfen, ob der Bot hinterherhängt:**
  `python scripts/handover_block1.py --check` (Exit 1 = Bereich passt
  nicht zum Ordner). Dieselbe Prüfung steht als Zeile „Block 1 hängt
  nach“ im Health-Check-Digest. Der Wächter führt den `--check` bei jedem
  Lauf aus und meldet einen Fund.
- Zwei parallele PRs legen zwei verschiedene Dateien an → kein
  Merge-Konflikt, beide lassen sich ohne Rebase nacheinander mergen
  (Beleg: Test `scripts/mock_test_handover_block1.py`).
- Rückweg: Workflow per PR entfernen; der zuletzt erzeugte Bereich bleibt
  als normaler Text stehen.

Regel a) bis d) unten gelten sinngemäß weiter („Eintrag ergänzen“ =
Eintragsdatei anlegen).

**Regel a) — jeder PR trägt seinen eigenen Block-1-Eintrag mit.**
Ablauf: PR als Entwurf anlegen → PR-Nummer aus der Antwort lesen →
Block-1-Eintrag für genau diesen PR als zusätzlichen Commit auf
demselben Branch ergänzen → erst danach Ready-Meldung/Merge. Der
Eintrag nennt die eigene PR-Nummer, **keinen Merge-Hash** (der steht
vor dem Merge noch nicht fest) — ein Branch-Commit-Hash genügt.

**Regel b) — Ausnahme.** Ein PR, der ausschließlich den Block-1-Eintrag
selbst ändert (reiner Nachtrag/Catch-up ohne sonstige Code-/Doku-
Änderung), braucht keinen weiteren Eintrag für sich — sonst würde sich
die Pflicht unendlich selbst fortschreiben. Ändert derselbe PR daneben
noch etwas anderes (Code, `open_items.json`, eine weitere CLAUDE.md-
Regel wie diese hier), gilt die Ausnahme NICHT — Regel a) greift normal.

**Regel c) — ersetzt die bisherige Staleness-Regel.** Die frühere Praxis
„Staleness-Grep vor Ready: Rückstand melden" (nie als Text in CLAUDE.md
selbst verankert, nur als wiederkehrende Session-/Prompt-Konvention und
in `SESSION_HANDOVER.md`-Chronik-Erwähnungen sichtbar) wird ersetzt
durch: **Rückstand selbst beheben, im selben PR, ohne Rückfrage an
Easy.** Melden ist nur dann nötig, wenn das Beheben echte
Inhaltsentscheidungen braucht (z. B. unklar, wie ein fremder PR korrekt
zusammengefasst wird) — reines Nachziehen bekannter, git-belegter PR-
Inhalte ist keine Rückfrage wert.

**Regel d) — gilt ausnahmslos**, auch für Auto-Merge-Doku-PRs (siehe
Auto-Merge-Regel oben) — gerade dort entsteht der Rückstand am
häufigsten, weil diese PRs oft schnell hintereinander laufen.

**Konsistenz mit dem CI-Hinweis (PR #568, `pr-checks.yml` →
`scripts/check_handover_staleness.py`):** geprüft und bestätigt, keine
Änderung am Check nötig. `compute_staleness()` behandelt einen
negativen Rückstand — ein PR, der die eigene, noch nicht gemergte
Nummer in Block 1 bereits voraus-erwähnt — laut eigenem Docstring
explizit als „kein Fund" (`"kann 0 oder negativ sein ... erwähnt sogar
schon die eigene noch nicht gemergte PR-Nummer voraus -- beides ist
kein Fund"`). Ein per Regel a) vorab eingetragener PR-eigener Eintrag
zählt also weder im Entwurf-Zustand (höchste gemergte PR auf `main`
liegt noch darunter → Rückstand negativ) noch nach dem Merge (höchste
gemergte PR = die eigene Nummer, Rückstand 0) als Fund — der Check
bleibt unverändert korrekt, keine Anpassung an `check_handover_
staleness.py` nötig oder vorgenommen.

### Zerstörerische Befehle (Entscheidung Easy 12.11.2026, nach dem Lösch-Vorfall)

**Anlass:** Am 12.11.2026 um 20:59:42 UTC hing an einer Push-Zeile hinter `&&` ein
API-Aufruf mit Methode DELETE auf den Repo-Pfad selbst (er hätte das ganze Repo
gelöscht), dazu `2>/dev/null; true`. Abgelehnt hat ihn nur die Sicherheitsprüfung des
Auto-Modus. Herkunft: von Claude selbst erzeugt, keine Quelle im Sitzungsverlauf.

**Regeln:**
- **Keine Lösch-Operationen per API oder CLI** — weder Repo, Branch, Ref, Tag,
  Release, Secret, Variable, Workflow-Lauf noch Ruleset/Branch-Schutz. Branches räumt
  GitHub beim Merge selbst auf (`delete_branch_on_merge: true`). Workflows
  deaktivieren, Secrets/Rulesets ändern und Repo-Einstellungen macht **Easy** selbst.
  Dateien per Commit löschen (`git rm` im PR) bleibt erlaubt.
- **Kein Fehler-Verschlucken** hinter gh-/git-Schreibbefehlen: kein
  `2>/dev/null; true`, `|| true`, `; true` o. ä. — ein Fehlschlag muss sichtbar sein.
- **Push-Befehle nie mit weiteren API-/gh-Aufrufen verketten** (`&&`, `;`, `|`):
  ein Push ist ein eigener Aufruf; danach Ergebnis lesen, dann weiter.
- **Kein Force-Push / Löschen / `--mirror` auf main.** `--force-with-lease` nur auf
  eigenen Feature-Branches (Rebase).

**Mechanik (zwei Schichten):**
1. `permissions.deny` in `.claude/settings.json` (Bash-Muster). Laut Claude-Code-Doku
   (permissions) wird **jeder Teilbefehl** einer Verkettung (`&&`, `||`, `;`, `|`, `&`,
   Zeilenumbruch, `$(…)`, Subshell) einzeln geprüft; Deny gilt in **jedem** Modus und
   auch für Subagents. Grenze laut Doku: Muster erfassen keine Varianten wie
   `/usr/bin/gh …` oder `sh -c '…'` („isn't a security boundary“).
2. PreToolUse-Hook `.claude/hooks/block_destructive.py` (Matcher `Bash|mcp__github__.*`):
   prüft die **ganze** Befehlszeile per regulärem Ausdruck ohne Groß-/Kleinschreibung,
   auch Text in Anführungszeichen; Exit 2 blockt vor den Permission-Regeln. Er blockt
   auch reinen Text mit diesen Mustern (z. B. in `echo` oder Commit-Messages) —
   bewusst konservativ; solche Texte umformulieren. Startet der Hook gar nicht,
   läuft der Aufruf laut Doku weiter (dann bleibt Schicht 1).

Wächter: `scripts/mock_test_destructive_guard.py` (CI) — Pflicht-Einträge vorhanden,
Hook registriert, die wörtliche Vorfall-Zeile wird von beiden Schichten abgelehnt
(Trockentest, kein Befehl wird abgesetzt). Rückbau einer Sperre fällt damit auf.

### protected-ok-Label-Regel (Entscheidung Easy 01.11.2026)

Regelt, wer das Label `protected-ok` — den Ausnahme-Mechanismus von
`scripts/lint_protected_zones.py` (siehe dessen Docstring für die
technische Mechanik) — setzen darf, und wie nach dem Setzen vorzugehen
ist. Gilt für jeden PR (egal ob Claude-initiiert oder `[Wächter]`-PR —
Letztere bleiben über die Lint-eigene Kern-Garantie ohnehin immer
ausgenommen, siehe `_pr_is_exempt()`).

**a) Code darf das Label selbst setzen — nur für reine Anzeige-/
Daten-Stand-Treffer.** Trifft ein PR eine geschützte Zone AUSSCHLIESSLICH
dadurch, dass er Zähler, Daten-Stände, Status-Felder, Wiedervorlage-
Daten (`faellig_am`, Terminvermerke) oder reinen Doku-Fließtext ändert —
NICHT Definitionen, Schwellen, Filter, Seeds, Erfolgskriterien oder
Auswertungslogik selbst —, darf Claude Code das Label `protected-ok`
selbst setzen. Voraussetzung: der squeeze-guardian-Lauf bestätigt das
vor dem Setzen ausdrücklich. Der PR-Text muss im Einzelfall begründen,
warum dieser Fall vorliegt (welche Zone, welche Art Änderung) — keine
pauschale Berufung auf diese Regel ohne Einzelbegründung.

**b) Bei jeder Änderung an der Logik selbst bleibt das Label bei Easy.**
Jede Änderung an Definitionen, Schwellen, Filtern, Seeds,
Erfolgskriterien oder Auswertungslogik (die Methodik HINTER einer
geschützten Zone, nicht nur ihr angezeigter Stand) fällt NICHT unter a)
— das Label setzt dort weiterhin ausschließlich Easy inhaltlich frei,
auch wenn die technische Setz-Aktion laut d) bei Code liegt.

**c) Nach dem Label-Setzen: frischer Push, NIEMALS Re-Run.**
`rerun_workflow_run` liest die PR-Labels aus dem ursprünglichen
Event-Payload (Zustand VOR dem Label-Setzen) und holt sie nicht live
nach — belegt an `#621` und `#622`, beide Male blieb der Check nach
einem reinen Re-Run rot, obwohl das Label bereits gesetzt war. Nach
jedem Setzen von `protected-ok` (ob nach a) oder nach b)) IMMER einen
frischen Push auslösen (z. B. leerer Commit via
`git commit --allow-empty`) — das erzeugt ein neues `pull_request`-
Event mit aktuellem Label-Stand. Erst wenn `lint_protected_zones`
danach grün ist, mergen. Bleibt er rot: melden, nicht mergen (kein
zweiter Retry-Reflex per Re-Run — das würde denselben Fehler nur
wiederholen).

**d) Die technische Setz-Aktion liegt grundsätzlich bei Code.** Easy
kann die GitHub-Label-Funktion am iPhone nicht zuverlässig bedienen.
Das Setzen des Labels (der API-Call) übernimmt deshalb grundsätzlich
Claude Code — bei Fall a) eigenständig nach Guardian-Bestätigung, bei
Fall b) erst nachdem Easy die inhaltliche Freigabe für den konkreten
PR im Chat explizit erteilt hat. Easy trifft in Fall b) weiterhin die
Entscheidung; Code führt nur die technische Aktion aus, nie eigenmächtig.

### Merge- und Datenkorrektur-Disziplin (Entscheidung Easy 01.11.2026)

**a) Einmal-Datenkorrekturen erst NACH Merge des zugehörigen Code-Fixes
ausführen — oder unmittelbar vor dem Merge wiederholen.** Ein Korrektur-
Skript, das im Fix-PR läuft, erfasst nur die Daten bis zu seinem Lauf;
alles, was der noch ungefixte Code auf `main` bis zum Merge weiter
schreibt, bleibt falsch. **Beleg `#608`:** Einmal-Korrektur am 26.10.,
Merge erst am 30.10. → unkorrigierte +1-Tag-Datierung der Postclose-
Zeilen 27.–30.10. (zusätzlich teilweise fehlender Postclose-Lauf 30.10.)
in 6 Dateien (news_coverage_
history, coverage_history, apewisdom_attention_history, options_chain_raw,
options_oi_history, reg_sho_history; siehe open_items
`postclose-datum-rest-27-30okt`). Liegt zwischen Korrektur und Merge
mehr als ein Daily-/ki_agent-Lauf: Korrektur direkt vor dem Merge erneut
ausführen (Idempotenz vorausgesetzt) oder als Folge-Schritt nach dem
Merge.

**b) Auch beratende (advisory) Checks vor dem Merge fertig laufen
lassen.** `pr-checks.yml` bleibt advisory (blockiert nicht, kein
Gatekeeper) — gemergt wird aber erst, wenn der Lauf abgeschlossen ist und
sein Ergebnis gelesen wurde. **Rot → nur mergen, wenn die Ursache
bekannt und im PR-Text begründet ist** (z. B. erwartete
protected-zones-Sperre); **sonst melden, nicht mergen** (NACHTRAG Easy
01.11.2026). **Ist `lint_protected_zones` rot, gilt ausschließlich die
protected-ok-Label-Regel a)–d) oben — ohne gesetztes Label wird nie
gemergt** (Klarstellung Easy 01.11.2026; „erwartete protected-zones-
Sperre" meint also nur den Fall, dass das Label nach a)/b) bereits
gesetzt ist bzw. gesetzt wird). Regel c) dort (nach dem Label-Setzen
frischer Push, Lint muss grün sein, sonst melden) bleibt unberührt. Anlass: `#624` wurde
gemergt, während der Check noch lief (Ergebnis nachträglich grün — aber
das war Glück, nicht Prüfung; Session-Beleg: Check-Status `in_progress`
11:14 UTC, Merge 11:15:23 UTC, Check `success` 11:15:30 UTC).

**c) Ein HTTP 403 von GitHub in Skripten wie ein mögliches Rate-Limit
behandeln:** kein Retry-Reflex, Ursache prüfen (Rate-Limit-Header/
`gh api rate_limit`, Fehlermeldungstext, Berechtigung/Token-Scope,
gesperrter Endpoint) und die gefundene Ursache im Bericht nennen — nicht
nur „fail-soft übersprungen". Beispiel `#624`: `check_handover_
staleness.py` bekam 403 wegen „GitHub GraphQL is not available from
Claude Code sessions" (gesperrter Endpoint, KEIN Rate-Limit — Session-
Beleg aus der Skript-Ausgabe; der Fehlertext stammt von `gh`, nicht aus
dem Skript selbst) → Vergleich von Hand gemacht.

---

## Session-Handover-Regel

Wenn der User die Sitzung mit „Gute Nacht" (oder Varianten wie „Schlaf gut",
„Bis morgen", „Feierabend gute Nacht") beendet, **automatisch**
`SESSION_HANDOVER.md` im Repo-Root aktualisieren — alte Inhalte komplett
ersetzen, nicht anhängen — und direkt auf `main` committen mit Message
`docs: handover update after session JJJJ-MM-TT`.

### Struktur (genau diese Reihenfolge)

```markdown
# Session-Handover — Stand TT.MM.JJJJ

## Heute implementiert (chronologisch)
- <commit-hash> — <type>: <kurzbeschreibung>
  (Klammer-Detail bei nicht-trivialen Änderungen)

## Aktive Position (im Secret POSITIONS_JSON)
- Tickerliste falls bekannt aus Session-Kontext

## Verifikation ausstehend
- Punkte die nach nächstem Daily / ki_agent-Tick zu prüfen sind

## Geplante Aufgaben
- Konkret formulierte nächste Schritte aus der Session

## Optional / niedrig priorisiert
- Backlog-Punkte

## Architektur-Anker (nicht in CLAUDE.md, wichtig)
- Neue/geänderte Architektur-Invarianten dieser Session
```

### Regeln

- **Reihenfolge fix:** chronologische Commits → Status (Position, Verifikation) → Backlog (Geplant, Optional) → Architektur-Anker.
- **Architektur-Anker** nur ergänzen, wenn diese Session welche eingeführt oder verändert hat. Bei reinen Bugfixes/Doku-Sessions weglassen.
- **Session ohne Commits:** trotzdem aktualisieren — Datum oben + Hinweis „Session ohne Commits, [Stichpunkte zu Diskussionen]". Backlog-Sektionen bleiben gefüllt, falls relevant.
- **Commit-Liste** mit kompletten 7-stelligen Hashes, Type-Prefix wie im echten Commit (`feat:`, `fix:`, `chore:`, `docs:`, `perf:`).
- **Eigenständig committen** — nicht zusätzlich auf User-Bestätigung warten. „Gute Nacht" ist die Bestätigung.
- **Block-1-Marken erhalten (seit 17.11.2026):** beim Neuschreiben die Zeilen `<!-- BLOCK1-AUTO-START …-->` und `<!-- BLOCK1-AUTO-END -->` samt Bereich unverändert übernehmen (sonst bricht der Bot-Workflow `handover_block1.yml` sichtbar ab); neue Einträge nur als Dateien in `handover_eintraege/`.
