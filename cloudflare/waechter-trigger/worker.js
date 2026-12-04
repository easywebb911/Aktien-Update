// Externer Auslöser für den Nachhol-Wächter (Easy-Entscheid 04.12.2026).
//
// Startet per Zeitplan (Cron Triggers, UTC) den GitHub-Workflow
// nachhol_waechter.yml mit quelle=cloudflare. Mehr nicht:
// - KEIN fetch-Handler: die Worker-URL tut nichts, von außen nicht auslösbar.
// - Repo, Workflow und Branch sind fest eingetragen.
// - Der Schlüssel (fine-grained PAT, nur "Actions: Read and write" auf
//   Aktien-Update) liegt ausschließlich als Cloudflare-Secret GH_DISPATCH_TOKEN
//   vor. Er wird nur als Header gesendet und nie geloggt.
// - Log: nur der HTTP-Statuscode (erwartet 204). Jede andere Antwort
//   (401/403 = Schlüssel abgelaufen/widerrufen/falsche Rechte) wirft einen
//   Fehler → im Cloudflare-Ereignis-Log sichtbar; der Health-Check-Digest
//   meldet nach 26 h ohne externen Lauf rot.
// Rückweg: Schlüssel bei GitHub widerrufen, Zeitplan im Worker löschen.

const URL =
  "https://api.github.com/repos/easywebb911/Aktien-Update/actions/workflows/nachhol_waechter.yml/dispatches";

export default {
  async scheduled(controller, env, ctx) {
    if (!env.GH_DISPATCH_TOKEN) {
      throw new Error("Secret GH_DISPATCH_TOKEN fehlt");
    }
    const res = await fetch(URL, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${env.GH_DISPATCH_TOKEN}`,
        Accept: "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "aktien-update-waechter-trigger",
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ ref: "main", inputs: { quelle: "cloudflare" } }),
    });
    console.log(`waechter-trigger: dispatch HTTP ${res.status}`);
    if (res.status !== 204) {
      throw new Error(`waechter-trigger: dispatch fehlgeschlagen, HTTP ${res.status}`);
    }
  },
};
