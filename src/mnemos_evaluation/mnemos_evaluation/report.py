"""Reproducible report generation from the MNEMOS trial ledger."""
from __future__ import annotations

from math import sqrt
from statistics import mean, stdev
from typing import Iterable

from .ledger import TrialLedger


def configuration_report(ledger: TrialLedger, configurations: Iterable[str],
                         scenario: str) -> dict[str, dict]:
    report: dict[str, dict] = {}
    for configuration in configurations:
        summary = ledger.summary(configuration, scenario)
        n = int(summary['trials'])
        successes = int(sum(value for _, value in ledger.samples(configuration, scenario, 'success')))
        if n:
            z = 1.96
            p = successes / n
            denominator = 1.0 + z * z / n
            center = (p + z * z / (2 * n)) / denominator
            margin = z * sqrt((p * (1 - p) + z * z / (4 * n)) / n) / denominator
            summary['success_rate_95ci'] = (max(0.0, center - margin), min(1.0, center + margin))
        else:
            summary['success_rate_95ci'] = None
        for metric, key in (
            ('duration_seconds', 'mean_duration_seconds'),
            ('path_length_meters', 'mean_path_length_meters'),
            ('interventions', 'mean_interventions'),
            ('retrieval_precision', 'retrieval_precision'),
            ('contradiction_abstention_rate', 'contradiction_abstention_rate'),
            ('stale_memory_reuse_rate', 'stale_memory_reuse_rate'),
        ):
            values = [value for _, value in ledger.samples(configuration, scenario, metric)]
            if len(values) > 1:
                delta = 1.96 * stdev(values) / sqrt(len(values))
                bounds = (mean(values) - delta, mean(values) + delta)
                summary[key + '_95ci'] = (max(0.0, bounds[0]), min(1.0, bounds[1])) if metric in (
                    'retrieval_precision', 'contradiction_abstention_rate', 'stale_memory_reuse_rate') else bounds
            else:
                summary[key + '_95ci'] = None
        report[configuration] = summary
    return report


def full_report(ledger: TrialLedger, configurations: Iterable[str],
                scenarios: Iterable[str]) -> dict[str, dict[str, dict]]:
    return {scenario: configuration_report(ledger, configurations, scenario)
            for scenario in scenarios}


def paired_difference(ledger: TrialLedger, reference: str, candidate: str,
                      scenario: str, metric: str) -> dict[str, float | int | None]:
    """Return candidate-minus-reference metric over seeds present in both arms."""
    left_rows = [(seed, value) for seed, value in ledger.samples(reference, scenario, metric)
                 if seed is not None]
    right_rows = [(seed, value) for seed, value in ledger.samples(candidate, scenario, metric)
                  if seed is not None]
    left = dict(left_rows)
    right = dict(right_rows)
    if len(left) != len(left_rows) or len(right) != len(right_rows):
        raise ValueError('paired analysis requires at most one trial per seed in each arm')
    common = sorted(left.keys() & right.keys())
    differences = [right[seed] - left[seed] for seed in common]
    if not differences:
        return {'matched_seeds': 0, 'mean_difference': None, 'difference_95ci': None}
    center = mean(differences)
    margin = None if len(differences) == 1 else 1.96 * stdev(differences) / sqrt(len(differences))
    return {'matched_seeds': len(differences), 'mean_difference': center,
            'difference_95ci': None if margin is None else (center - margin, center + margin)}
