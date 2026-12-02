#!/usr/bin/env python3
"""Generate an evidence-gated JSON report from recorded MNEMOS trials."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src/mnemos_evaluation'))
from mnemos_evaluation.ledger import TrialLedger
from mnemos_evaluation.report import full_report, paired_difference

CONFIGURATIONS = ('A_baseline', 'B_interpretation', 'C_episodic_memory', 'D_validated_memory')
SCENARIOS = ('familiar_clear', 'temporary_blockage', 'cleared_passage', 'novel_obstacle')
METRICS = (
    'success', 'interventions', 'duration_seconds', 'path_length_meters', 'collision_events',
    'retrieval_precision', 'contradiction_abstention_rate', 'stale_memory_reuse_rate',
)


def build_report(ledger: TrialLedger, minimum_trials: int) -> dict:
    summaries = full_report(ledger, CONFIGURATIONS, SCENARIOS)
    scenarios = {}
    complete = True
    memory_complete = True
    for scenario in SCENARIOS:
        arm_data = summaries[scenario]
        for configuration in CONFIGURATIONS:
            arm_data[configuration]['meets_minimum_trials'] = (
                arm_data[configuration]['trials'] >= minimum_trials)
            complete &= arm_data[configuration]['meets_minimum_trials']
        comparisons = {}
        baseline = arm_data['A_baseline']
        retrieval_only = arm_data['C_episodic_memory']
        validated = arm_data['D_validated_memory']
        memory_complete &= (
            retrieval_only['retrieval_precision_trials'] >= minimum_trials and
            validated['retrieval_precision_trials'] >= minimum_trials and
            validated['contradiction_abstention_rate_trials'] >= minimum_trials and
            validated['stale_memory_reuse_rate_trials'] >= minimum_trials)
        for configuration in CONFIGURATIONS[1:]:
            comparisons[configuration] = {
                metric: paired_difference(ledger, 'A_baseline', configuration, scenario, metric)
                for metric in METRICS
            }
            candidate = arm_data[configuration]
            collision_pairs = comparisons[configuration]['collision_events']['matched_seeds']
            known_safety = (
                baseline['collision_observed_trials'] == baseline['trials'] and
                candidate['collision_observed_trials'] == candidate['trials'] and
                baseline['trials'] >= minimum_trials and candidate['trials'] >= minimum_trials and
                collision_pairs >= minimum_trials)
            comparisons[configuration]['collision_safety'] = (
                'pass' if known_safety and
                candidate['total_collision_events'] <= baseline['total_collision_events']
                else ('fail' if known_safety else 'unknown'))
        scenarios[scenario] = {'arms': arm_data, 'paired_comparisons_vs_A': comparisons}
    return {
        'report_kind': 'recorded_trial_analysis',
        'contains_synthetic_data': False,
        'minimum_trials_per_arm': minimum_trials,
        'complete_protocol': bool(complete),
        'memory_metrics_complete': bool(memory_complete),
        'confidence_interval_note': '95% Wilson interval for success proportions; normal approximation for means and paired differences.',
        'scenarios': scenarios,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--minimum-trials', type=int, default=20)
    args = parser.parse_args()
    if args.minimum_trials <= 0:
        parser.error('--minimum-trials must be positive')
    ledger = TrialLedger(args.database)
    report = build_report(ledger, args.minimum_trials)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    print(f"Wrote report to {args.output}; complete_protocol={report['complete_protocol']}")
    return 0 if report['complete_protocol'] and report['memory_metrics_complete'] else 2


if __name__ == '__main__':
    raise SystemExit(main())
