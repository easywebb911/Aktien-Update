# Suchfeld 1 und Pool-Schatten 1 — festgeschriebene Regeln (27.12.2026)

**Status:** Regeltext festgeschrieben (Easy-Entscheid 27.12.2026), **nichts gerechnet**. Für diesen Text
wurden keine Kurse, Renditen oder Treffer angesehen — nur Feldnamen, Füllgrad und Zeilenzahlen
(kurslose Zählungen, vermerkt im open_item `fenster-rollregel`).

**Grundlage:** SESSION_HANDOVER §7·0b (Fenster-Rollregel). Gerechnet wird frühestens nach Stichtag 1.
Der Riegel `fenster_riegel.folgekurse_erlaubt` sperrt bis dahin jede Rechnung. Jede Regel wird genau
einmal gerechnet; jedes Ergebnis ist „Hinweis, kein Beleg“ und braucht eine eingefrorene Bestätigung
auf Blindfenster 2.

**Änderungen an diesem Text** nach dem Merge nur per eigenem PR mit Easy-Entscheid und Datum, und nie
nach dem Stichtag 1 für eine Regel, die noch nicht gerechnet ist — außer rein technisch, mit Vermerk.

## 1. Die zwei Felder

| Feld | Zeilen | Stand 24.12.2026 (nur gezählt, nach den Ausschlüssen unten) | Budget |
|---|---|---|---|
| **Suchfeld 1** (S) | Top-10-Einträge, Einstiegstag D vom 24.10.2026 bis einschließlich Stichtag 1 | 415 Zeilen, 42 Tage (423 vor Ausschlüssen) | 10 |
| **Pool-Schatten 1** (P) | `pool_schatten/`-Zeilen mit `top10 = false`, D vom 23.11.2026 (erster Handelstag mit Zeilen; die Regel gilt ab 22.11.) bis einschließlich Stichtag 1 | 484 Zeilen, 22 Tage | 10, gemeinsam mit dem Sucher-Schatten |

Blindfenster 2 beginnt am Handelstag nach Stichtag 1. Die Zahlen oben enthalten noch Zeilen, deren
Tag 10 nicht erreicht ist.

**Ausgeschlossen (beide Felder):**

- Watchlist-Einträge: Pool-Schatten-Zeile mit `watchlist_bypass = true`; im Suchfeld zusätzlich
  Einträge mit `source_pools` gleich `["manual"]` (das Kennzeichen `watchlist_bypass` gibt es erst
  ab 22.11.2026, über die Pool-Schatten-Zeile desselben Tags).
- Einträge aus einem zweiten Postclose-Lauf desselben Berichtstags (FUBO 07.12.2026, CCCC und DFH
  09.12.2026, spätere nach derselben Regel: nur Schreibzeitpunkt).
- Pool-Schatten-Zeilen mit `date` ≠ `bar_date` (Feiertags-Kopien 26.11.2026).

**Rechentag:** Gerechnet wird erst, wenn Tag 10 des letzten Feldtags endgültig ist
(`last_settled_close_date`), also frühestens 11 Handelstage nach Stichtag 1. So gehen alle Zeilen
des Felds in denselben Lauf.

**Merkmale** haben den Stand des Postclose-Laufs für D. Bei Nachtläufen (`nacht_lauf_et`) ist das
die Nacht vor der Eröffnung von Tag 1 — vereinbar mit dem Kauf zur Eröffnung von Tag 1.

## 2. Das Ziel (für alle Regeln gleich)

- **Handelbare Rendite:** Kauf zur Eröffnung von Tag 1, Verkauf zum Schluss von Tag 10.
  `brutto_pct = (Schluss(Tag 10) / Eröffnung(Tag 1) − 1) × 100`.
  `netto_pct = apply_round_trip_haircut(brutto_pct)` (die Funktion erwartet Prozent; 4 %
  Handelskosten für Kauf und Verkauf zusammen, `HAIRCUT_ROUND_TRIP_PCT`).
- **Hauptzahl:** Mittelwert von `netto_pct`, je Zeile bei +100 gekappt (ein einzelner Ausreißer
  soll das Mittel nicht bestimmen). Ungekappt wird mitberichtet.
- **Nebenzahlen (nur berichtet, entscheiden nichts):** Median, Anteil im Plus, **Treffer-Quote**
  (höchster Tageskurs Tag 1–10 mindestens 20 % über der Eröffnung von Tag 1), Brutto-Mittel.
- **Kurse Suchfeld 1:** `outcome_path.jsonl` (`bars`, Tag 0–10).
- **Kurse Pool-Schatten 1:** ein Abruf je Ticker am Rechentag (yfinance, bereinigt,
  `auto_adjust=True`), Tag 1–10 = die nächsten 10 US-Handelstage nach D. Rate-Limit: kein Retry.
- **Kurse vollständig** heißt: Eröffnung Tag 1, Schluss Tag 10 und Tageshoch Tag 1–10 sind endliche
  Zahlen. Zeilen ohne vollständige Kurse entfallen und werden gezählt. Ticker, die nicht mehr
  abrufbar sind (z. B. von der Börse genommen), fehlen damit — der Bericht nennt ihre Zahl
  (Überlebens-Auswahl).

## 3. Die Rechnung (für alle Regeln gleich)

**Reihenfolge je Regel, fest:**

1. Ausschlüsse aus Abschnitt 1.
2. Zeilen streichen, bei denen ein Merkmal der Regel fehlt oder ungültig ist (je Regel genannt).
3. Zeilen ohne vollständige Kurse streichen. Geprüft wird nur, **ob** Kurse da sind, kein Wert.
4. Tage mit zu wenigen verbliebenen Zeilen streichen (Mindestzahl je Regel genannt).
5. Gruppen je Einstiegstag bilden. Die Tagesmitte ist der Median (`statistics.median`) der
   verbliebenen Zeilen dieses Tags. „Obere Hälfte“ = Wert über dem Median, „untere Hälfte“ = Wert
   unter dem Median; Zeilen genau auf dem Median entfallen (Ausnahme S2, dort genannt). Bei
   verschachtelten Regeln (P1, P6) wird der zweite Median nur aus den Zeilen der ersten Hälfte
   bestimmt.
6. **Zählung, vor jeder Rendite:** Jede der zwei Gruppen braucht mindestens **100 Zeilen** an
   mindestens **30 Einstiegstagen**. Sonst wird die Regel nicht gerechnet. Die Zählung läuft je
   Regel einmal.
7. **Maß:** Δ = Hauptzahl(Gruppe A) − Hauptzahl(Gruppe B), über alle Zeilen der Gruppen.
8. **Unsicherheit:** 10 000 Ziehungen mit `numpy.random.default_rng(20261227)`; je Ziehung werden
   so viele ganze Einstiegstage mit Zurücklegen gezogen, wie die Regel Tage hat, und Δ neu
   gerechnet. Ziehungen, in denen eine Gruppe leer ist, werden verworfen und gezählt. 95-%-Bereich
   = `numpy.percentile` 2,5 und 97,5 (Standard-Methode).
9. **Hälften-Regel:** Die Einstiegstage der Regel (nach Schritt 4) werden der Reihe nach in zwei
   Hälften geteilt (bei ungerader Zahl ist die erste Hälfte um einen Tag größer). Δ wird je Hälfte
   gerechnet. Ist in einer Hälfte eine Gruppe leer oder Δ genau 0, gilt „kein Hinweis“.
10. **Urteil:**
    - **Hinweis:** der 95-%-Bereich von Δ schließt 0 aus, Δ hat die erwartete Richtung, und beide
      Hälften zeigen dieselbe Richtung wie Δ.
    - **Hinweis Gegenrichtung:** wie oben, aber Δ zeigt gegen die Erwartung.
    - **Kein Hinweis:** alles andere.
11. **Ein Lauf je Regel.** Das Skript wird vorher nur an erfundenen Daten getestet. Kein zweiter
    Lauf, keine geänderte Grenze, keine Untergruppe im Nachhinein.

**Budget-Zählung (VORSCHLAG, braucht Easys Ja):** Eine Regel, die an der Zählung (Schritt 6)
scheitert, verbraucht kein Budget, weil keine Rendite angesehen wurde. Sie wird im Zähler als „an
Zählung gescheitert“ vermerkt. Ein so frei gebliebener Platz darf nur mit einer Regel gefüllt
werden, die schon vor dieser Zählung gepusht war. Ohne Easys Ja zählt eine gescheiterte Regel wie
eine gerechnete.

**Bekannte Schwächen dieser Rechnung (vorab benannt):**

- Die 10-Tage-Fenster benachbarter Einstiegstage überlappen, und derselbe Ticker steht oft an
  vielen Tagen. Das Ziehen ganzer Tage fängt beides nicht ab; der 95-%-Bereich ist eher zu schmal.
  Die Hälften-Regel und die Bestätigung auf neuen Daten sind das Gegengewicht.
- Bei 11 Rechnungen (7 im Pool, 4 im Suchfeld) zeigt mit bis zu rund 43 % Wahrscheinlichkeit
  mindestens eine einen Hinweis, auch wenn nichts da ist (1 − 0,95^11; die Hälften-Regel senkt
  das etwas).
- Mehrere Merkmale hängen zusammen (P1, P5, P7, P8 messen alle „läuft gerade“).
- Der Pool-Schatten enthält die schwächer bewerteten Kandidaten. Ob ein Hinweis auch für die
  Top-10 gilt, zeigt erst die Bestätigung.
- S2 und S9 stützen sich auf Tests, die teils auf denselben Zeilen liefen (Setup-/KI-Test ab
  11./12.10.2026, SUW-Test auf Blindfenster 1). Ein Hinweis dort ist keine unabhängige Bestätigung.
- Die Quellen messen meist Monatsrenditen über alle Aktien. Unser Feld ist klein, kurz und
  vorausgewählt.

## 4. Die Regeln

Reihenfolge = Reihenfolge der Rechnung. Vorn stehen die Prüfungen, ob der Setup-Score für die Rendite
in die falsche Richtung zeigt (Easy-Entscheid 27.12.2026). Merkmale der Pool-Regeln stehen in
`merkmale` der Pool-Schatten-Zeile. Mindestzahl je Tag: 4, wenn nichts anderes genannt ist.

### P3 — Viele Tage bis zur Eindeckung (DTC) schaden der Rendite

- **Merkmal:** `short_ratio`.
- **Gruppen:** A = obere Hälfte, B = untere Hälfte.
- **Erwartung:** Δ < 0 (hohe DTC läuft schlechter).
- **Quelle:** Hong/Li/Ni/Scheinkman/Yan 2015 (Monatsrenditen, alle US-Aktien).

### P4 — Leerverkäufe nehmen zu

- **Merkmal:** `yf_shares_short` / `yf_shares_short_prior` (Short-Bestand gegen den Vormonat,
  Yahoo `sharesShortPriorMonth`). Zeilen, bei denen einer der Werte fehlt oder ≤ 0 ist, entfallen.
- **Gruppen:** A = obere Hälfte (stärkste Zunahme), B = untere Hälfte.
- **Erwartung:** Δ < 0.
- **Quelle:** Boehmer/Jones/Zhang 2008. **Abweichung:** das Papier misst den täglichen
  Leerverkaufs-Umsatz an der NYSE, nicht die Bestandsänderung über rund einen Monat. Unser Merkmal ist
  ein eigener Ersatz. Der Wert bleibt je Ticker rund zwei Wochen gleich; Aktien-Zusammenlegungen
  verzerren ihn.

### P1 — Kurz-Momentum bei hohem Umsatz

- **Merkmale:** Umsatz `u = avg_vol_20d / float_shares`; Kursverlauf `perf_20d`.
  Zeilen mit fehlendem Wert oder `float_shares` ≤ 0 entfallen.
- **Gruppen:** Je Tag zuerst die obere Hälfte nach `u`. Darin A = obere Hälfte nach `perf_20d`,
  B = untere Hälfte nach `perf_20d` (Median innerhalb der oberen `u`-Hälfte des Tags).
  Mindestzahl je Tag: 8.
- **Erwartung:** Δ > 0 (bei hohem Umsatz laufen die Gewinner weiter).
- **Mitberichtet, ohne Urteil:** dieselbe Differenz in der unteren `u`-Hälfte (das Papier erwartet
  dort eine Umkehr).
- **Quelle:** Medhat/Schmeling 2022 (Vormonats-Rendite und Vormonats-Umsatz, Zehntel statt Hälften).

### P5 — Nähe zum 52-Wochen-Hoch

- **Merkmal:** `price / 52w_high`.
- **Gruppen:** A = obere Hälfte (nah am Hoch), B = untere Hälfte.
- **Erwartung:** Δ > 0.
- **Quelle:** George/Hwang 2004 (Richtung an einer Zusammenfassung geprüft 27.12.2026; dort
  6-Monats-Haltedauer).

### P6 — Viele Shorts, wenig Institutionelle

- **Merkmale:** `short_float`, `inst_ownership`. Zeilen mit fehlendem Wert entfallen.
  Mindestzahl je Tag: 8.
- **Gruppen:** Je Tag zuerst die obere Hälfte nach `short_float`. Darin A = untere Hälfte nach
  `inst_ownership`, B = obere Hälfte nach `inst_ownership`.
- **Erwartung:** Δ < 0 (wenig Institutionelle = schwer zu leihen = läuft schlechter).
- **Quelle:** Asquith/Pathak/Ritter 2005 (an der Kurzfassung geprüft: 215 Basispunkte je Monat schlechter,
  gleich gewichtet; nach Börsenwert gewichtet nicht belastbar).

### P7 — Lotterie-Effekt

- **Merkmal:** größter Tagesanstieg in `hist_5d` (höchster der vier Schluss-zu-Schluss-Anstiege der
  letzten fünf Handelstage bis D).
- **Gruppen:** A = obere Hälfte, B = untere Hälfte.
- **Erwartung:** Δ < 0.
- **Quelle:** Bali/Cakici/Whitelaw 2011. **Abweichung:** das Papier nimmt den größten Tagesanstieg
  des Vormonats; wir haben nur fünf Tage. Eine spätere Studie findet den Effekt in den USA nach 1990
  nicht mehr stabil (Management Review Quarterly 2020).

### P8 — Sehr hohes relatives Volumen

- **Merkmal:** `rel_volume`.
- **Gruppen:** je Tag mit n Zeilen ist k = n geteilt durch 3, abgerundet. B = die k kleinsten
  Werte, A = die k größten. Hat die letzte Zeile einer Gruppe denselben Wert wie die nächste Zeile
  außerhalb, entfallen alle Zeilen mit diesem Wert. Mindestzahl je Tag: 6.
- **Erwartung:** Δ < 0.
- **Quelle:** eigener Entwurf H-RVOL (open_item `hypothese-entwurf-rvol`, alte Daten, kein Beleg).

### S2 — Setup und KI zusammen

- **Merkmale:** `score` und `ki_signal_score` aus dem Backtest-Eintrag.
- **Gruppen:** A = beide Werte über dem jeweiligen Tages-Median; B = alle übrigen Zeilen des Tags
  (hier entfällt keine Zeile auf dem Median). Mindestzahl je Tag: 4.
- **Erwartung:** Δ > 0.
- **Quelle:** eigene Teilbelege 03.12.2026 (jeweils 5-Tage-Treffer, nicht Rendite).

### S10 — Gute Zahlen bei hohem Short-Druck

- **Teilmenge:** `earnings_surprise_pit.surprise_pct > 0`, `quartalsende` gleich
  `neuestes_quartalsende`, und letzter Gewinn-Termin (`letzter_termin_8k.acceptance_datetime`,
  Datum in US-Ostküstenzeit) 0 bis 14 Kalendertage vor D.
- **Merkmal:** `dtc`. Grenze = Median über die ganze Teilmenge (nicht je Tag, die Teilmenge ist zu
  klein; keine Mindestzahl je Tag). Die Grenze nutzt damit auch spätere Merkmalswerte — so nicht
  handelbar, nur Erkundung.
- **Gruppen:** A = über dem Median, B = unter dem Median.
- **Erwartung:** Δ > 0.
- **Stand der Zählung 24.12.2026:** 14 Zeilen an 10 Tagen (von 283 Zeilen mit dem Feld). Die Regel
  scheitert voraussichtlich an der Zählung.
- **Quelle:** Hong/Kubik/Fishman 2012 (an der Kurzfassung geprüft: stark geshortete Aktien überschießen
  nach guten Zahlen; der Effekt liegt um die Meldung herum).

### S9 — Entry-Shadow × Treffer-Score (vorgemerkt, noch nicht festgeschrieben)

Die Richtung des Treffer-Scores ist offen, bis der eingefrorene SUW-Test ausgewertet ist. Der
Regeltext wird danach und vor Stichtag 1 per eigenem PR festgeschrieben — gestützt nur auf das
Ergebnis des eingefrorenen Tests. Der Platz im Budget ist reserviert.

### S-V — Verwässerung (schon vorgemerkt seit 13.12.2026)

Regel-Entwurf im open_item `verwaesserung-sammlung` (`verw_neu_180d`). Festschreiben per eigenem PR
vor Stichtag 1; dort wird auch geklärt, ob 1 oder 4 Rechnungen.

## 5. Budget nach diesen Regeln

| Feld | belegt | frei |
|---|---|---|
| Pool-Schatten 1 (gemeinsam mit dem Sucher-Schatten) | 7 (P3, P4, P1, P5, P6, P7, P8) | 3 |
| Suchfeld 1 | 4 (S2, S10, S9, S-V mit 1 Rechnung) | 6 |

Freie Plätze bleiben frei, bis Easy sie vergibt. Für den Sucher-Schatten (`sucher_schatten/`) ist
noch keine Regel geschrieben; er teilt sich das Budget des Pool-Schattens. Schon vorgemerkt, aber
ohne Platz: Entwurf Nr. 4 „Kleinst-Float nach Zusammenlegung“ (open_item `fenster-rollregel`,
Bestätigung nur auf Blindfenster 2). Reserve-Ideen: Wikipedia-Aufmerksamkeit (nur 43 %
der Zeilen gefüllt), Übernacht-Lücke gegen Handelszeit, Schwellenliste Reg SHO.

## 6. Was nicht geht

- **Leihgebühr:** in der Forschung der stärkste Einzelhinweis; bei uns in 0 von 423 Zeilen
  vorhanden, kostenlos nicht zu bekommen.
- **Reddit-Aufmerksamkeit:** Abdeckung 4,5–12,5 %, zu dünn.

## 7. Quellen

- Hong/Li/Ni/Scheinkman/Yan, „Days to Cover and Stock Returns“, NBER 21166 — https://www.nber.org/papers/w21166.pdf
- Boehmer/Jones/Zhang, „Which Shorts Are Informed?“, Journal of Finance 2008 — https://econpapers.repec.org/RePEc:bla:jfinan:v:63:y:2008:i:2:p:491-527
- Medhat/Schmeling, „Short-term Momentum“, Review of Financial Studies 2022 — https://openaccess.city.ac.uk/id/eprint/31278/
- George/Hwang, „The 52-Week High and Momentum Investing“, Journal of Finance 2004 — https://alphaarchitect.com/2014/11/11/the-secret-to-momentum-is-the-52-week-high/ (Zusammenfassung)
- Asquith/Pathak/Ritter, „Short interest, institutional ownership, and stock returns“, JFE 2005 — https://economics.mit.edu/sites/default/files/publications/Short%20Interest,%20Institutional%20Ownership.pdf
- Bali/Cakici/Whitelaw, „Maxing Out“, JFE 2011 — https://www.nber.org/papers/w14804.ack ; Gegenbefund: https://link.springer.com/article/10.1007/s11301-019-00176-3
- Hong/Kubik/Fishman, „Do arbitrageurs amplify economic shocks?“, JFE 2012 — https://econpapers.repec.org/RePEc:eee:jfinec:v:103:y:2012:i:3:p:454-470
- Schultz, „Short Squeezes and Their Consequences“, JFQA 2024 — https://econpapers.repec.org/RePEc:cup:jfinqa:v:59:y:2024:i:1:p:68-96_3
