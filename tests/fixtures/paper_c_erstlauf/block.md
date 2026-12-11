### VORABREGISTRIERUNG — Paper C (Momentum → Gipfel), eingefroren 07.11.2026

**Easy-Entscheid 07.11.2026** (nach der read-only Reife-Inventur vom selben Tag).
Eigener Block nach dem Muster von §4 (05.08.2026) und Setup-Edge (10.10.2026).
**Zum Freeze-Zeitpunkt wurde der Zusammenhang zwischen `entry_past_return_5d` und
einem Ergebnisfeld in der unten festgelegten Stichprobe NICHT ausgewertet.** Die
Inventur hat nur Zeilen gezählt, Feldbelegungen geprüft und die Trefferquote der
Zielgröße für die Teststärke benutzt; diese Zahlen stehen bewusst **nicht** in
diesem Block.

**Verhältnis zum Text vom 17.07.2026** (§4 „PAPER-PLAN-STATUS“ + Abgrenzungsblock,
§5 „PAPER-C-READ“): Jener Text bleibt **unverändert** stehen (Historie). Er nannte
die Richtung (Momentum positiv), die zwei Ziele und den Floor, aber keine feste
Stichprobe, keine Holm-Familie für den Bestätigungstest und einen anderen Seed.
Dieser Block legt den Bestätigungstest **abschließend** fest. Wo er vom 17.07.-Text
abweicht, steht das unten unter „Abweichungen“ — nicht still geglättet.

**EINGEFRORENE VORGABEN**

1. **Frage:** Haben Aktien mit stärkerem Kursanstieg in den 5 Handelstagen vor dem
   Einstieg (`entry_past_return_5d`) einen höheren Gipfel bzw. ein besseres
   10-Tage-Ergebnis? Richtung vorab fixiert: **höheres Momentum → besseres Ziel**
   (Paper: Momentum > Reversal). Kein nachträgliches Umdrehen.
2. **Stichprobe (fest, kein Nachladen):** ausschließlich
   `matured_backtest_export.jsonl`; Zeilen mit `provenance == "forward"` **UND**
   Einstiegsdatum (`date`, Format `DD.MM.YYYY`, ET-Handelstag) **von 21.07.2026 bis
   einschließlich 23.10.2026**. Alle Scores (kein Score-Filter). Dedup nach
   `(ticker, date)`, erste Zeile gewinnt (wie `freeze_eval._dedup_rows`). Zeilen,
   die nach dem Freeze mit einem Datum in diesem Fenster neu in den Export kommen
   würden, gehören nicht dazu: maßgeblich ist der Datei-Stand zum Auswertungslauf,
   der Datenhash der verwendeten Zeilen wird mitgeschrieben. Zählung beim Freeze
   (nur Zeilen, keine Ergebnisse): **672** Zeilen, davon **4** ohne
   `entry_past_return_5d`.
3. **Ausschluss:** Zeilen mit fehlendem oder nicht endlichem
   `entry_past_return_5d` werden ausgeschlossen, gezählt und berichtet — sonst kein
   Ausschluss. Rein mechanische Sicherung: ist ein **Zielfeld** einer Zeile nicht
   endlich (beim Freeze in dieser Stichprobe: `max_gain_pct` und `return_10d` je 0
   leer), fällt die Zeile nur für dieses Ziel heraus und wird gezählt.
4. **Zwei bindende Ziele** (Brutto-Felder):
   - **Ziel 1 — Gipfel:** Treffer = `max_gain_pct ≥ 30,0`; Nicht-Treffer =
     `max_gain_pct < 30,0`. Schwelle aus dem Paper (Svoboda et al. 2026: Peak
     > +30 %) bzw. §5, nicht aus unseren Daten.
   - **Ziel 2 — 10-Tage-Ergebnis:** Gewinner = `return_10d ≥ +10,0`; Verlierer =
     `return_10d ≤ −5,0`; Zeilen dazwischen gehören nicht zu Ziel 2. Schwellen wie
     im 17.07.-Text (Projektkonvention seit der Earliness-Diagnose 13.05.2026, siehe
     CLAUDE.md „Validierungs-Pfad“), nicht aus unseren Paper-C-Daten.
5. **Verfahren je Ziel (wie §4 / Erratum 22.10.2026):**
   - AUC = `mann_whitney_u_auc(A, B)` mit A = `entry_past_return_5d` der Treffer/
     Gewinner, B = der Nicht-Treffer/Verlierer (`scripts/stats_helpers.py`).
     AUC > 0,5 heißt: Treffer hatten höheres Momentum.
   - **Holm-Input:** `p_two_sided` aus `mann_whitney_u_auc` auf den Originalgruppen.
   - **Bootstrap-CI:** Resampling mit Zurücklegen **je Gruppe getrennt** (wie
     `freeze_eval.bootstrap_auc_ci`), **N = 2000**, **Seed = 42**, **95 % zweiseitig,
     Perzentil 2,5 / 97,5**.
   - **Cluster-Doppellauf:** Lauf mit allen Zeilen und ohne Cluster-Folgeeinträge
     (`freeze_eval.cluster_double_run` / `classify_cluster_records`). Bindend sind
     die Zahlen des Laufs **mit allen Zeilen**; der zweite Lauf wird mit „gleiche
     Richtung ja/nein“ berichtet (siehe Abweichung (d) unten).
   - **Regime-Split** nach `market_regime` (bull/bear/neutral), Mechanik wie §4-
     Protokolleintrag 31.10.2026 (a)/(b), übertragen auf die AUC: ein Regime ist
     prüfbar, wenn **jede der beiden Gruppen** (Treffer/Nicht-Treffer bzw.
     Gewinner/Verlierer) in diesem Regime **mindestens 30 Zeilen** hat
     (Easy-Entscheid 07.11.2026, vor dem Merge; strenger als die n ≥ 10 von §4);
     sonst „nicht prüfbar“. „Plausibel“ = kein prüfbares
     Regime liegt mit seiner AUC auf der anderen Seite von 0,5 als die Gesamt-AUC
     (AUC genau 0,5 gilt nicht als Gegenrichtung). Ein nicht prüfbares Regime —
     z. B. **bear mit n = 0** — zählt **nicht** als Widerlegung und wird als „nicht
     prüfbar“ berichtet (vorab festgelegt).
6. **Floor (aus dem 17.07.-Text übernommen):** mindestens **40** Treffer bzw.
   Gewinner je Ziel. Unterschreitet ein Ziel den Floor, ist es „nicht auswertbar“
   und geht mit **p = 1** in die Holm-Korrektur ein (die Zahl der Hypothesen bleibt
   gleich, nichts wird nachträglich herausgenommen).
7. **Holm-Familie:** die zwei Ziele bilden zusammen mit dem Exit-B.1-Nachfolger die
   gemeinsame **Holm-Familie „Runde November 2026“, k = 3** (Block
   „VORABREGISTRIERUNG — Holm-Familie Runde November 2026“ unten). Innerhalb von
   Paper C sind es 2 der 3 Hypothesen. **α-Aufteilung (Easy-Entscheid 07.11.2026,
   Option (iii)):** Paper C bekommt **2α/3** und rechnet darin **Holm über die zwei
   Ziele** — der kleinere p wird gegen **α/3 ≈ 0,0167** geprüft, nur wenn er
   besteht, der größere gegen **2α/3 ≈ 0,0333** (α = 0,05). Das Urteil ist
   **sofort endgültig** und hängt nicht vom späteren Exit-Nachfolger ab.
8. **Erfolgskriterium je Ziel — alle drei:** (a) Holm-signifikant innerhalb des
   Paper-C-Anteils 2α/3 (Punkt 7); (b) **2,5.-Perzentil der Bootstrap-AUC > 0,5**; (c) Regime-Split
   „plausibel“. Verdikt-Stufen wie §4 (Protokolleintrag 31.10.2026 (b)): „Beleg“ =
   (a)+(b)+(c); „bedingt“ = (a)+(b), aber kein Regime prüfbar; „Unklar“ = (a) oder
   (b) verfehlt, oder ein prüfbares Regime widerspricht. Weder „bedingt“ noch
   „Unklar“ ist eine Widerlegung. Eine Punktschätzung allein ist **nie** Beleg.
9. **Netto (nachrangig, nicht bindend):** dieselbe Rechnung mit Treffer =
   `max_gain_pct_net ≥ 30,0` wird nur zur Einordnung mitberichtet — **nicht** in
   Holm, **kein** Erfolgskriterium. Hinweis: das Feld ist erst ab Einstieg
   31.08.2026 gefüllt (Zählung beim Freeze: 390 von 672 Zeilen), es ist also ein
   **anderes, kürzeres Zeitfenster** als die bindende Rechnung.
10. **Altzahlen sind Referenz, nie Schwelle:** der explorative Read vom 17.07.2026
    (In-Sample-AUC ~0,61 für Ziel 1) dient nur der Einordnung der Richtung. Er
    stammt aus der Backfill-Population (Einstieg vor 13.07.) und ist mit dieser
    Stichprobe **nie** zu poolen.
11. **Auslöser:** **einmaliger** Lauf, sobald das Auswertungsskript gebaut und mit
    einem Mock-Test (künstliche Daten) geprüft ist. Kein Zwischenblick, kein zweiter Lauf mit mehr Daten.
    Ergebnis per ntfy **nur als Verdikt je Ziel** (Beleg/bedingt/Unklar/nicht
    auswertbar); die Zahlen stehen in `eval_results.jsonl`.
12. **Pflichtangaben im Ergebnisbericht:** n je Ziel und Gruppe, Ausschlüsse,
    AUC, CI, roher p, Holm-Ergebnis, Regime-Tabelle, Cluster-Doppellauf, Netto-
    Zusatz, Datenhash, Skript-Commit, Seed, N — und die **Gesamtzahl bisher
    gelaufener Bestätigungstests** (Regel im Familien-Block unten).

**Abweichungen vom 17.07.-Text (gemeldet, nicht geglättet):**
- (a) **Stichprobe:** 17.07. nannte „vorwärts“ **datumsbasiert ab 13.07.2026**. Hier
  gilt `provenance == "forward"` und Einstieg ab **21.07.2026**. Die Zeilen
  13.–20.07. sind im Export `provenance = backfill`; die vom 13.–16.07. wurden beim
  17.07.-Read gesehen. Sie fallen bewusst heraus.
- (b) **Seed:** 17.07. nutzte Seed **17072026**; hier gilt der projektweite Seed
  **42** (Easy-Entscheid 07.11.2026, wie §4 und Erratum 22.10.2026).
- (c) **Holm:** 17.07. rechnete In-Sample Holm **k = 4** (zwei Ziele × mit/ohne
  Cluster). Hier: zwei Ziele, Cluster-Doppellauf nicht als eigene Hypothese, Familie
  k = 3 zusammen mit dem Exit-Nachfolger.
- (d) **Cluster-Doppellauf:** Easys Erfolgskriterium (07.11.) nennt ihn nicht; im
  Setup-Edge-Freeze (10.10.) war „gleiche Richtung“ ein Kriterium. Hier wird er
  **nur berichtet**; eine abweichende Richtung wird als Einschränkung genannt und
  ändert das Verdikt nicht.
- (e) **Gipfel-Fenster:** Das Paper misst den Peak in **1 Handelswoche**,
  `max_gain_pct` misst bis zu **10 Handelstage**. Das galt schon im 17.07.-Text; es
  wird hier nur offen benannt.
- (f) **Seitigkeit:** die Richtung ist fixiert, der Holm-Input ist trotzdem der
  **zweiseitige** Mann-Whitney-p (wie §4 und Erratum 22.10.2026); die Richtung
  sichert Kriterium (b) (CI-Untergrenze > 0,5). Der Exit-Nachfolger nutzt dagegen
  einen einseitigen p — bewusst unterschiedlich, so von Easy entschieden.
- (g) **Regime-Prüfbarkeit:** abweichend von §4 (n ≥ 10) gilt hier mindestens
  **30 Zeilen je Gruppe** (Easy-Entscheid 07.11.2026), weil eine AUC aus sehr
  kleinen Gruppen beliebig schwankt. Darunter „nicht prüfbar“, nie Widerlegung.

**Grenzen:** Die Stichprobe ist fast ganz `neutral`/`bull`, `bear` fehlt — ein
Ergebnis gilt nur für dieses Marktumfeld. Ticker wiederholen sich; die effektive
Stichprobe ist kleiner als die Zeilenzahl. Ein späterer Eingriff in
Export-Werte dieses Fensters (z. B. Datenkorrektur) vor dem Lauf braucht einen
datierten Protokolleintrag hier.

**Änderungs-Protokoll (bindend ab 07.11.2026, analog §4):** Keine Änderung an
diesem Block ohne datierten Protokolleintrag, der die Änderung und ihren Grund
festhält.
