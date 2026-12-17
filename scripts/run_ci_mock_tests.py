#!/usr/bin/env python3
"""Allowlist-Runner für die deterministischen (Kategorie-A) Mock-Tests.

Phase-2-Gate-Ausbau: bündelt die datums-/netz-stabilen ``mock_test_*.py``
in EINEM CI-Step (``.github/workflows/pr-checks.yml``), statt ~79 einzelne
yml-Steps zu pflegen.

KERN-PRINZIP — EXPLIZITE ALLOWLIST, KEIN Laufzeit-Glob für die Auswahl:
Welche Tests gefahren werden, steht als STATISCHE Liste ``ALLOWLIST`` unten.
Ein neuer Test (besonders ein data-flaky-B- oder yfinance-ENV-Test) läuft
NICHT automatisch mit — er muss bewusst in ``ALLOWLIST`` (gate-safe) oder
``EXCLUDED`` (mit Grund) eingetragen werden. Glob wird AUSSCHLIESSLICH im
Drift-Guard verwendet (Konsistenz-Prüfung), nie zur Test-Auswahl.

DRIFT-GUARD (vor den Test-Läufen): jeder vorhandene ``mock_test_*.py`` MUSS
in ALLOWLIST ODER EXCLUDED stehen. Ein unklassifizierter Test → der Runner
failt SOFORT mit dem Namen, damit „neuen Test vergessen einzuordnen" laut
statt still wird (kein stiller Schutz-Verlust).

CI-Install-Vertrag: die ALLOWLIST-Tests laufen auf ``stdlib + jinja2 +
pyyaml`` (siehe pr-checks.yml). yfinance-Importer stehen in EXCLUDED;
generate_report-Importer in der ALLOWLIST stubben yfinance selbst.

Ausführung: ``python scripts/run_ci_mock_tests.py``. Exit 0 = alle grün,
Exit 1 = mind. ein Test rot ODER Drift erkannt.
"""
from __future__ import annotations

import glob
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"

# ── ALLOWLIST (121) — abgeleitet zur Bauzeit (ls mock_test_*.py − EXCLUDED),
#    danach statisch festgeschrieben. Kategorie A: deterministisch, kein
#    Real-State-/Datums-Read, läuft auf stdlib+jinja2+pyyaml. ───────────────
ALLOWLIST = [
    "truth_check",
    "karte_ohne_kurs",
    "blindfenster_anzeige",
    "ki_schatten_v2",
    "ki_schatten_digest",
    "sparkline_view",
    "score_delta_t1_chrono",
    "outcome_path",
    "rolling_window_end",
    "settled_close_fill",
    "settled_close_measure",
    "destructive_guard",
    "maxgain_export_correction",
    "score_smoothing_chrono",
    "paper_c_marker",
    "paper_c_eval",
    "paper_c_replikation_eval",
    "paper_c_handelbar_eval",
    "fenster_riegel",
    "hypothesen_nov26_eval",
    "truth_check_known",
    "truth_check_rounding",
    "truth_check_epr_def",
    "minute_bars",
    "display_teil_b",
    "berichtsdatum_variante_a",
    "tagesschutz",
    "suw_eval",
    "treffer_score",
    "schritt2_plausibilitaet",
    "fix_b_halbzeile",
    "score_check_verworfen",
    "earnings_fields",
    "maxgain_none_not_zero",
    "postclose_gap_s15",
    "digest_warn_visible",
    "postclose_final_boundary",
    "s4_sensitivity_coupling",
    "backtest_returns_final_close",
    "freeze_autorun_pause",
    "hc_ping",
    "final_close_rest",
    "ki_age_header",
    "positions_asof",
    "wl_earnings_fallback",
    "halfrow_probe",
    "s4_sensitivity_eval",
    "agent_ntfy_relay",
    "gist_lost_update_fix",
    "position_watchlist_watchdog",
    "exit_b1_autorun",
    "apewisdom_shadow",
    "lint_protected_zones",
    "backfill_entry_past_return_5d", "backfill_max_gain", "backtest_data_integrity", "backtest_history_writepath", "backtest_return_vs_spy", "backtest_writepath_nan_guard", "bootstrap_shell_phase0", "bootstrap_shell_phase1", "borrow_iborrowdesk", "card_cockpit_stage1", "card_cockpit_stage2",
    "borrow_dormant",
    "change2d_nan_hardening",
    "chat_watchlist_ctx", "claude_md_consistency", "claude_md_pr_status", "cluster_purge", "cockpit_delta",
    "collect_status_panel",
    "conviction_backtest_persist", "conviction_coverage_extension", "coverage_silent_empty", "coverage_watchdog", "crit_diagnose_prompt", "data_maturity_gate", "days_to_earnings", "details_news_padding", "digest",
    "earliness_dtc", "earliness_pm_vol", "earliness_trend_log", "entry_past_return_5d", "entry_raw_twin_fields",
    "entry_score", "entry_shadow_card_removed", "entry_shadow_persist", "entry_thesis", "exit_p2_score_at_nback_fix", "exit_push_dedupe", "exit_push_discipline", "exit_shadow",
    "finra_publication_date", "finviz_coverage_fix", "freeze_eval_autorun", "freeze_zaehler", "freeze_zusatzangaben", "gitattributes_union_merge", "good_friday",
    "gist_action_token_routing", "haircut_net_returns", "handover_staleness", "health_check", "health_check_digest_persistence", "helper_chain_integration",
    "hist5d_diagnostic_logging", "hist_5d_gap_log",
    "inst_ownership_history", "inst_ownership_liveness",
    "options_oi_history", "options_oi_liveness", "options_chain_raw", "options_intraday", "aktienbasis_check", "erkundungsfeld", "digest_push_short", "digest_after_postclose", "handover_block1", "edgar_fix_a", "edgar_fix_b", "pool_schatten", "sucher_schatten", "finra_split_liste", "commit_and_push", "nachhol_waechter", "fruehausstieg", "extern_ausloeser", "ki_sentiment_zaehler", "verwaesserung",
    "ftd_history", "ftd_liveness",
    "reg_sho_history", "reg_sho_liveness",
    "html_assertions", "inst_ownership_display", "jekyll_exclude", "jsformat_escape", "ki_agent_coverage", "max_gain_pct",
    "ki_agent_rvol_disambiguation", "ki_analyse_padding", "ki_pillar_live_patch", "ki_score_coverage_fix", "ki_sentiment_source", "knaller_label",
    "lint_nan_bypass_fields", "lint_open_items_consistency", "lit_reminder", "methodology_display",
    "marketcap_price_nan_filter",
    "market_stress_banner", "marktdaten_timestamp", "matured_export",
    "methodology_panel_redesign", "monster_neutralization", "nan_price_tightness",
    "news_coverage_extension", "news_coverage_watchdog", "news_max_age_cutoff", "open_items_due_digest", "outer_page_golden",
    "position_panel_locked", "positions_current_price", "probe_quote_proxy", "provider_consecutive_threshold_override",
    "provider_health", "provider_health_tier2", "provider_health_tier3", "provider_liveness",
    "push_gating_unvalidated",
    "push_history", "push_inflation_gating", "quote_polling", "quote_proxy_url_injection",
    "recalc_dispatch_run_phase", "redeploy_workflow_run_phase", "report_date_et", "retest_counter", "rs_spy_merged_row",
    "attention_wiki", "purge_attention_wiki", "source_pool", "purge_source_pool", "reload_toast", "run_phase_resolution", "runphase_pill", "rvol_normalization", "s10_data_integrity",
    "material_8k", "purge_material_8k_events",
    "ssr_restriction", "purge_ssr_restriction",
    "s11_s12_phase_frequency", "s14_gist_pull_liveness", "s7_race_gate", "s8_last_successful_run", "score_block_grid_layout",
    "score_block_label_scoping", "score_confidence", "score_confidence_watermark", "score_delta_t1",
    "score_status_badges",
    "score_inflation_coerce_float_nan_guard",
    "score_inflation_log", "score_inflation_log_v2", "score_multiplier_sync", "score_normalization_version",
    "sector_rs_removal", "selector_consistency", "service_worker_removed", "session_wrap_indexeddb",
    "si_position_history", "si_velocity_pub",
    "staleness_banner", "stale_price_display", "stats_helpers", "status_review_reminder",
    "short_situation_none_guard",
    "setup_score_cursor_removed", "split_label_consistency", "tier3_success_check_recalibration", "token_reentry_fix",
    "token_settings_ui_refresh", "token_storage_diagnose", "translate_error_guard", "vintage_guard",
    "watchlist_drawer_stale_data", "watchlist_uoa_price_nan_hardening", "weekly_digest_block",
    "us_holidays_algorithmic",
    "trading_date", "fix_trading_dates_oneoff",
]

# ── EXCLUDED (11) — bewusst NICHT im Gate, je mit Grund. ───────────────────
EXCLUDED = {
    # B — Ergebnis hängt von echten Repo-Daten ab → datums-/content-flaky:
    "topten_entry_anomaly":             "liest ROOT/backtest_history.json (content-flaky)",
    "watchlist_drawer_live_momentum":   "liest ROOT/app_data.json (content-flaky)",
    # ENV — importieren yfinance (im CI/Sandbox nicht installiert):
    "catalyst":                          "yfinance-Import",
    "chat_synthesis_watchlist_fallback": "yfinance-Import",
    "postclose_run":                     "yfinance-Import",
    "score_history_pruning":             "yfinance-Import",
    "setup_erosion":                     "yfinance-Import",
    # ENV — braucht echte pandas-DataFrame-Ops (yfinance selbst ist gestubbt,
    # aber get_options_data() ruft .dropna()/.abs()/.idxmin()/.loc[] auf
    # echten DataFrames auf — die Minimal-CI installiert bewusst nur
    # jinja2+pyyaml, kein requirements.txt/pandas):
    "atm_iv_zero_guard":                 "pandas-Import (echte DataFrame-Ops in get_options_data)",
    "finviz_v111_bs4_parser":            "bs4/lxml erforderlich (echtes BS4-Tabellen-Parsing in get_finviz_screener_v111)",
    # TEMP — brauchen `requests`, das der Minimal-CI-Install (#316: nur
    # jinja2+pyyaml) NICHT hat. Bis #336 den requests-Stub ergänzt (analog
    # outer_page_golden), dann ZURÜCK in ALLOWLIST (Ziel 79). NICHT dauerhaft:
    "entry_score_persistence":           "TEMP: import generate_report ohne requests-Stub → #336",
    "health_check_ntfy_url_pattern":     "TEMP: zieht health_check_digest→requests → #336",
    "ntfy_fail_visibility":              "TEMP: zieht health_check_digest→requests → #336",
}


def present_tests() -> list[str]:
    """Ist-Menge aller mock_test_*.py (Namen ohne Präfix/Suffix). Glob NUR
    für den Drift-Guard — NICHT für die Test-Auswahl."""
    return sorted(p.split("mock_test_")[1][:-3]
                  for p in glob.glob(str(SCRIPTS / "mock_test_*.py")))


def check_coverage(present: list[str], allowlist: list[str],
                   excluded) -> dict[str, list[str]]:
    """Reiner Drift-Guard. Jeder vorhandene Test MUSS in allowlist ODER
    excluded sein; allowlist ∩ excluded == leer; keine gelisteten Phantome.

    Returnt {"overlap", "unclassified", "phantom"} — alle leer = sauber.
    Deterministisch (nur Mengen-Operationen auf den Eingaben).
    """
    present_s, allow_s, excl_s = set(present), set(allowlist), set(excluded)
    classified = allow_s | excl_s
    return {
        "overlap":      sorted(allow_s & excl_s),       # in BEIDEN → inkonsistent
        "unclassified": sorted(present_s - classified), # neuer Test, nicht eingeordnet
        "phantom":      sorted(classified - present_s),  # gelistet, aber Datei fehlt
    }


def main() -> int:
    present = present_tests()

    # ── Drift-Guard ZUERST (vor jedem Test-Lauf) ──────────────────────────
    drift = check_coverage(present, ALLOWLIST, EXCLUDED)
    if drift["overlap"] or drift["unclassified"] or drift["phantom"]:
        print("✗ DRIFT erkannt — ALLOWLIST/EXCLUDED inkonsistent zur Ist-Menge:")
        if drift["overlap"]:
            print(f"    in ALLOWLIST UND EXCLUDED (verboten): {drift['overlap']}")
        if drift["unclassified"]:
            print(f"    weder ALLOWLIST noch EXCLUDED (neuer Test? einordnen!): "
                  f"{drift['unclassified']}")
        if drift["phantom"]:
            print(f"    gelistet, aber Datei fehlt: {drift['phantom']}")
        print("  → einordnen (ALLOWLIST wenn Kategorie A, sonst EXCLUDED+Grund).")
        return 1

    # ── Alle ALLOWLIST-Tests fahren — KEIN Short-Circuit ──────────────────
    failed: list[str] = []
    for name in ALLOWLIST:
        path = SCRIPTS / f"mock_test_{name}.py"
        rc = subprocess.run([sys.executable, str(path)], cwd=str(ROOT)).returncode
        status = "✓" if rc == 0 else "✗"
        print(f"  {status} {name}" + ("" if rc == 0 else f"  (exit {rc})"))
        if rc != 0:
            failed.append(name)

    print()
    if failed:
        print(f"{len(failed)} von {len(ALLOWLIST)} Tests fehlgeschlagen: {failed}")
        return 1
    print(f"{len(ALLOWLIST)} Tests bestanden (Drift-Guard sauber).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
