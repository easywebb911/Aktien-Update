"""Zusatzangaben zur Freeze-Auswertung n = 250 vom 03.12.2026 (Easy-Entscheid
04.12.2026, Variante i) — EINMALIGER Lauf, rein berichtend.

Die Blöcke „VORABREGISTRIERUNG — Setup-Edge-Re-Test“ (Punkt 6; Erratum Test c
Punkt 6; Protokolleintrag 14.11.2026 PR #701) und „VORABREGISTRIERUNG —
KI-Score-Edge-Test“ (Punkt 7; Protokolleintrag 14.11.2026 PR #701) verlangen
neben dem bindenden Brutto-Ergebnis zusätzlich und nachrangig: netto (`_net`),
SPY-bereinigt (`_vs_spy`), Regime-Split (`market_regime`, `vix_level`) und die
Aufteilung „Einstieg vor Naht / ab Naht“ (#701); beim Setup-Block außerdem den
Doppellauf mit und ohne die Einstiege vor der Naht.

RECHENWEG (vor dem Lauf festgelegt, siehe PR-Text; keine weiteren Größen):
- Daten: `matured_backtest_export.jsonl` im Stand des Auswertungs-Commits
  `44e40bf6` (Lauf 03.12.2026 05:16 UTC). Populationen exakt wie
  `scripts/freeze_eval.py` (`_is_freeze_population_row`, Freeze 10.10.2026;
  `_is_ki_score_candidate_row` + verwertbarer `ki_signal_score`, Freeze
  12.10.2026; Test c zusätzlich verwertbarer `conviction_score`). Abbruch ohne
  Rechnung, wenn eine Population nicht genau 250 Zeilen hat oder die beiden
  Zeilenmengen verschieden sind.
- Kennzahlen je Teilmenge, unverändert aus `freeze_eval` (Bootstrap N=2000,
  Seed 42, Perzentil 2,5/97,5): Setup a = AUC `score` für Ziel 5 Tage ≥ +5 %,
  Setup b = AUC `score` für Ziel 10 Tage > 0, Setup c = ΔAUC `conviction_score`
  − `score` (gepaart) für Ziel 5 Tage ≥ +5 % plus AUC `conviction_score`;
  KI a/b = wie Setup a/b mit `ki_signal_score`. Kein Holm, kein Verdikt, kein
  Cluster-Doppellauf (nicht vorgeschrieben für die Zusatzangaben).
- Varianten:
  netto  = Zielfelder `return_5d_net` (≥ +5) / `return_10d_net` (> 0);
  spy    = Zielfelder `return_5d_vs_spy` (≥ +5) / `return_10d_vs_spy` (> 0);
  regime = brutto je `market_regime` (bull / neutral / bear);
  vix    = brutto je `vix_level`-Band < 25 / 25 bis < 35 / ≥ 35
           (`config.ANOMALY_VIX_WARN_THRESHOLD`, `ANOMALY_VIX_PAUSE_THRESHOLD`);
  naht   = brutto, Einstieg vor 14.11.2026 / ab 14.11.2026 (ET-Datum des
           Merges von PR #701, 14.11.2026 05:54 ET). Der Setup-Doppellauf
           „ohne Einstiege vor der Naht“ ist dieselbe Zeilenmenge wie „ab Naht“
           und wird einmal ausgewiesen.
  Eine Teilmenge mit weniger als 10 Zeilen oder einer leeren Gruppe heißt
  „nicht prüfbar“ (Regel aus §4, Punkt 2 der Präzisierung) — ohne Kennzahl.
- Ausgabe: `freeze_zusatzangaben_n250.json` + Tabelle auf stdout. Schreibt
  NICHT in `eval_results.jsonl`. Kein Netz.

Aufruf: python scripts/freeze_zusatzangaben.py --export <pfad> [--out <pfad>]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (_ROOT, os.path.join(_ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import config  # noqa: E402
import health_check as hc  # noqa: E402
import freeze_eval as fe  # noqa: E402

N_ERWARTET = 250
NAHT_701 = date(2026, 11, 14)
MIN_N = 10
DATEN_COMMIT = "44e40bf6"


class PopulationFehler(RuntimeError):
    pass


def populations(rows: list[dict]) -> tuple[list[dict], list[dict], list[dict]]:
    fs = hc._parse_dmy_date(config.SETUP_EDGE_FREEZE_DATE)
    fk = hc._parse_dmy_date(config.KI_SCORE_FREEZE_DATE)
    setup = fe._dedup_rows([r for r in rows if hc._is_freeze_population_row(r, fs)])
    ki_cand = fe._dedup_rows([r for r in rows if hc._is_ki_score_candidate_row(r, fk)])
    ki = [r for r in ki_cand if hc._is_finite_number(r.get("ki_signal_score"))]
    conv = [r for r in setup if hc._is_finite_number(r.get("conviction_score"))]
    return setup, ki, conv


def check_population(setup, ki, n_expected=N_ERWARTET) -> None:
    if len(setup) != n_expected or len(ki) != n_expected:
        raise PopulationFehler(f"Population Setup {len(setup)} / KI {len(ki)} ≠ {n_expected}")
    if {(r["ticker"], r["date"]) for r in setup} != {(r["ticker"], r["date"]) for r in ki}:
        raise PopulationFehler("Zeilenmengen Setup und KI verschieden")


def _auc(rs, value_field, label_field, thr, inclusive) -> dict:
    if len(rs) < MIN_N:
        return {"n": len(rs), "nicht_pruefbar": f"n < {MIN_N}"}
    r = fe.auc_test_with_ci(rs, value_field=value_field, label_field=label_field,
                            threshold=thr, inclusive=inclusive)
    if not r["n_a"] or not r["n_b"]:
        return {"n": len(rs), "n_treffer": r["n_a"], "nicht_pruefbar": "leere Gruppe"}
    return {"n": r["n_a"] + r["n_b"], "n_treffer": r["n_a"], "auc": r["point_auc"],
            "ci_lo": r["ci_lo"], "ci_hi": r["ci_hi"]}


def _delta(rs, label_field) -> dict:
    if len(rs) < MIN_N:
        return {"n": len(rs), "nicht_pruefbar": f"n < {MIN_N}"}
    auc_conv = _auc(rs, "conviction_score", label_field, 5.0, True)
    if "nicht_pruefbar" in auc_conv:
        return auc_conv
    d = fe.paired_bootstrap_delta_auc(rs, score_field_a="conviction_score", score_field_b="score",
                                      label_field=label_field, label_threshold=5.0)
    return {"n": d["n"], "delta_auc": d["point_delta"], "ci_lo": d["ci_lo"], "ci_hi": d["ci_hi"],
            "auc_conviction": auc_conv["auc"]}


def _tests(family: str, rs: list[dict], conv_rs: list[dict], f5: str, f10: str) -> dict:
    if family == "setup":
        return {"a": _auc(rs, "score", f5, 5.0, True),
                "b": _auc(rs, "score", f10, 0.0, False),
                "c": _delta(conv_rs, f5)}
    return {"a": _auc(rs, "ki_signal_score", f5, 5.0, True),
            "b": _auc(rs, "ki_signal_score", f10, 0.0, False)}


def _vix_band(v) -> str | None:
    if not hc._is_finite_number(v):
        return None
    if v < config.ANOMALY_VIX_WARN_THRESHOLD:
        return "unter_25"
    if v < config.ANOMALY_VIX_PAUSE_THRESHOLD:
        return "25_bis_35"
    return "ab_35"


def _naht(r) -> str:
    return "ab_naht" if hc._parse_dmy_date(r.get("date")) >= NAHT_701 else "vor_naht"


def compute(rows: list[dict], n_expected=N_ERWARTET) -> dict:
    setup, ki, conv = populations(rows)
    check_population(setup, ki, n_expected)
    conv_keys = {(r["ticker"], r["date"]) for r in conv}
    out = {"daten_commit": DATEN_COMMIT, "n": len(setup), "n_conviction": len(conv),
           "naht_701": NAHT_701.isoformat(), "min_n": MIN_N, "familien": {}}
    for fam, rs in (("setup", setup), ("ki", ki)):
        res: dict = {}
        cv = [r for r in rs if (r["ticker"], r["date"]) in conv_keys]
        res["netto"] = _tests(fam, rs, cv, "return_5d_net", "return_10d_net")
        res["spy"] = _tests(fam, rs, cv, "return_5d_vs_spy", "return_10d_vs_spy")
        for name, keyf, buckets in (
                ("regime", lambda r: r.get("market_regime"), ("bull", "neutral", "bear")),
                ("vix", lambda r: _vix_band(r.get("vix_level")), ("unter_25", "25_bis_35", "ab_35")),
                ("naht", _naht, ("vor_naht", "ab_naht"))):
            res[name] = {}
            for b in buckets:
                sub = [r for r in rs if keyf(r) == b]
                subc = [r for r in cv if keyf(r) == b]
                res[name][b] = _tests(fam, sub, subc, "return_5d", "return_10d")
            res[name]["ohne_wert"] = sum(1 for r in rs if keyf(r) not in buckets)
        out["familien"][fam] = res
    return out


def _fmt(t: dict) -> str:
    if "nicht_pruefbar" in t:
        return f"nicht prüfbar ({t['nicht_pruefbar']}, n={t['n']})"
    if "delta_auc" in t:
        return (f"ΔAUC {t['delta_auc']:+.3f} [{t['ci_lo']:+.3f}; {t['ci_hi']:+.3f}] · "
                f"AUC Conv {t['auc_conviction']:.3f} · n={t['n']}")
    return f"AUC {t['auc']:.3f} [{t['ci_lo']:.3f}; {t['ci_hi']:.3f}] · n={t['n']} (Treffer {t['n_treffer']})"


def table(res: dict) -> str:
    lines = []
    for fam, groups in res["familien"].items():
        for g, val in groups.items():
            if g in ("netto", "spy"):
                for t, v in val.items():
                    lines.append(f"{fam} {g} {t}: {_fmt(v)}")
            else:
                for b, tests in val.items():
                    if b == "ohne_wert":
                        lines.append(f"{fam} {g} ohne Wert: {tests}")
                        continue
                    for t, v in tests.items():
                        lines.append(f"{fam} {g}={b} {t}: {_fmt(v)}")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--export", required=True)
    ap.add_argument("--out", default=os.path.join(_ROOT, "freeze_zusatzangaben_n250.json"))
    a = ap.parse_args(argv)
    with open(a.export, encoding="utf-8") as fh:
        rows = [json.loads(l) for l in fh if l.strip()]
    try:
        res = compute(rows)
    except PopulationFehler as exc:
        print(f"[freeze_zusatzangaben] Abbruch ohne Rechnung: {exc}")
        return 1
    with open(a.out, "w", encoding="utf-8") as fh:
        json.dump(res, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write("\n")
    print(table(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
