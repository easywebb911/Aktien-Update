# waechter-trigger — externer Auslöser für den Nachhol-Wächter

Easy-Entscheid 04.12.2026 (A5 nur hierfür aufgehoben: ein externer Auslöser, ein
Schlüssel). GitHub startet Zeitplan-Läufe teils stundenlang nicht (03.12.2026:
18:37–07:22 UTC kein geplanter Lauf). Ein Start per API (workflow_dispatch) bekam
in derselben Zeit sofort einen Runner (05:14:03 → 05:14:08). Dieser Worker startet deshalb
dreimal am Tag `nachhol_waechter.yml`. Der Wächter entscheidet selbst, ob ein
Postclose fehlt. Meistens tut er nichts.

- Code: `worker.js` (nur `scheduled`, kein `fetch` → Worker-URL nicht auslösbar).
- Schlüssel: nur bei Cloudflare als Secret `GH_DISPATCH_TOKEN`, **nie** im Repo,
  Chat, Log oder in einer URL.
- Zeitplan: `30 5,8,12 * * *` (UTC) = **ein** Cron-Eintrag mit drei Uhrzeiten. Alle
  liegen im Wächter-Fenster 00:00–09:00 ET:

  | | 05:30 UTC | 08:30 UTC | 12:30 UTC |
  |---|---|---|---|
  | Winterzeit (EST) | 00:30 ET | 03:30 ET | 07:30 ET |
  | Sommerzeit (EDT) | 01:30 ET | 04:30 ET | 08:30 ET |

- Erkennbar: Laufname „Nachhol-Wächter (quelle cloudflare)“; Digest-Zeile
  „🛰 Externer Auslöser: letzter extern ausgelöster Wächter-Lauf vor X h“, rot ab 26 h.
- Gratis-Grenzen (Cloudflare Workers Free, Limits-Seite): 5 Cron Triggers je Konto
  (hier 1), 10 ms CPU je Lauf (Warten auf GitHub zählt nicht als CPU), 100 000
  Anfragen/Tag (hier 3).

## Einrichtung (iPhone + Computer)

Vor dem Start: der GitHub-PR mit Eingabe `quelle` ist gemergt.

### 1. GitHub-Schlüssel anlegen

1. Öffnen (Felder sind vorausgefüllt):
   https://github.com/settings/personal-access-tokens/new?name=cloudflare-waechter&description=Startet%20nachhol_waechter.yml&target_name=easywebb911&expires_in=365&actions=write
2. Prüfen: Name `cloudflare-waechter`, Ablauf in 365 Tagen, Resource owner `easywebb911`.
3. **Repository access** → „Only select repositories“ → `Aktien-Update` wählen.
   (Das lässt sich nicht vorausfüllen.)
4. **Permissions** → Repository permissions: nur **Actions: Read and write**.
   „Metadata: Read“ setzt GitHub selbst dazu. Sonst nichts.
5. „Generate token“ → Schlüssel kopieren. Er wird nur einmal angezeigt. Nicht in
   den Chat einfügen.

### 2. Worker anlegen (am Computer)

**Dieser Schritt braucht einen Computer.** In Safari am iPhone blockiert der
Cloudflare-Editor das Einfügen („Unable to read from the browser clipboard“,
Einrichtung 06.12.2026). Die Schritte 1, 3, 4 und 5 gehen am iPhone.

1. Öffnen: https://dash.cloudflare.com/?to=/:account/workers-and-pages
2. „Create application“ → „Start with Hello World!“ → „Get started“.
3. Name frei wählbar, z. B. `waechter-trigger` → „Deploy“. Der Name hat keine
   Funktion (der eingerichtete Worker heißt `waechter-trichter`). Unten steht
   „Worker“ für den gewählten Namen.
4. „Edit code“ → gesamten Inhalt löschen → Inhalt von `worker.js` aus diesem Ordner
   einfügen:
   https://github.com/easywebb911/Aktien-Update/blob/main/cloudflare/waechter-trigger/worker.js
   (dort „Raw“ öffnen, alles markieren, kopieren) → „Deploy“.

### 3. Schlüssel als Secret speichern

1. Worker → **Settings** → **Variables and Secrets** → **Add**.
2. Type **Secret**, Variable name `GH_DISPATCH_TOKEN`, Value = Schlüssel aus Schritt 1.
3. „Deploy“. Der Wert ist danach im Dashboard nicht mehr sichtbar.

### 4. Zeitplan setzen

1. Worker → **Settings** → **Triggers** → **Cron Triggers** → hinzufügen.
2. Cron-Ausdruck `30 5,8,12 * * *` → speichern. Änderungen können bis zu 15 min
   brauchen, bis sie wirken.

### 5. Testlauf

Cloudflare bietet laut Doku im Dashboard keinen „Jetzt auslösen“-Knopf für Zeitpläne.
Deshalb:

1. Einen **zweiten, vorübergehenden** Cron-Eintrag auf eine Minute **mindestens
   30 min in der Zukunft** setzen. Format `MM HH * * *` in **UTC** (deutsche
   Winterzeit − 1 h, Sommerzeit − 2 h). Beispiel: jetzt 16:10 Berlin (Winter) =
   15:10 UTC → `45 15 * * *`.
   **Nach dem Anlegen nichts mehr am Eintrag ändern.** Am 06.12.2026 feuerte ein
   Eintrag nicht, der 20 min vor der Zielzeit noch einmal geändert wurde
   (Änderungen können bis zu 15 min brauchen, bis sie wirken).
2. Nach der Uhrzeit prüfen:
   - Cloudflare: Worker → Settings → **Trigger Events** → **View events**.
     Erwartet: Erfolg. Im Log steht „dispatch HTTP 204“.
   - GitHub: https://github.com/easywebb911/Aktien-Update/actions/workflows/nachhol_waechter.yml
     → oben steht ein Lauf „Nachhol-Wächter (quelle cloudflare)“. Außerhalb von
     00:00–09:00 ET meldet er im Log „außerhalb des Nachhol-Fensters — nichts zu tun“.
     Das ist korrekt.
3. Den vorübergehenden Cron-Eintrag **wieder löschen** (nur `30 5,8,12 * * *` bleibt).
4. Im nächsten Health-Check-Digest steht „🛰 Externer Auslöser: letzter extern
   ausgelöster Wächter-Lauf vor X h“.

## Fehlerbilder

| Bild | Bedeutung | Abhilfe |
|---|---|---|
| Event „Error … HTTP 401“ | Schlüssel abgelaufen/widerrufen/falsch eingefügt | neuen Schlüssel (Schritt 1), Secret ersetzen (Schritt 3) |
| Event „Error … HTTP 403“ | falsche Rechte oder falsches Repo | Schlüssel: Repo `Aktien-Update`, Actions Read and write |
| Event „Error … HTTP 404“ | Workflow/Repo-Name geändert | `worker.js` anpassen |
| Event „Error … HTTP 422“ | Eingabe `quelle` fehlt im Workflow (PR nicht gemergt) | PR mergen |
| „Secret GH_DISPATCH_TOKEN fehlt“ | Secret nicht gesetzt/gelöscht | Schritt 3 |
| Digest rot „vor > 26 h“ | kein externer Lauf seit 26 h | Cloudflare-Events ansehen |
| Digest gelb „noch kein extern ausgelöster Wächter-Lauf“ (ab 11.12.2026) | Worker nie gelaufen oder erster Start gescheitert | Cloudflare-Events ansehen |

Hinweis: Ein Hand-Start mit Eingabe `quelle` = `cloudflare` sieht im Digest wie ein
externer Lauf aus. Für Hand-Starts das Feld auf `hand` lassen.

Der Worker meldet **nicht** selbst per ntfy. Das ntfy-Topic wird bewusst nicht beim
Fremd-Anbieter hinterlegt (CLAUDE.md, Totmann-Signal). Sichtbar wird ein Fehler über
das Cloudflare-Ereignis-Log und spätestens nach 26 h über den Digest (rot).

## Rückweg

1. Schlüssel widerrufen: https://github.com/settings/personal-access-tokens →
   `cloudflare-waechter` → Delete.
2. Zeitplan löschen: Worker → Settings → Triggers → Cron Triggers → Eintrag
   entfernen (oder den Worker löschen).
3. Optional per PR: Eingabe `quelle`/Laufname und die Digest-Zeile entfernen. Ohne
   externen Lauf bleibt die Digest-Zeile nach 26 h rot. Deshalb gehört sie beim
   Rückbau mit weg.

## Ablauf des Schlüssels

365 Tage. open_item `cloudflare-ausloeser-schluessel` erinnert 14 Tage vorher (Digest,
„fällig“). Nach Erneuerung: neues Ablaufdatum dort eintragen.
