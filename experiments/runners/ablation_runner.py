"""Skeleton for the MNEMOS A/B/C/D ablation runner.

This module does NOT fabricate data. It defines the trial matrix and the
contract that every run must record a TrialRecord (including failures).
"""
from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

CONFIGURATIONS = ("A_baseline", "B_interpretation", "C_episodic_memory", "D_validated_memory")
SCENARIOS = ("familiar_clear", "temporary_blockage", "cleared_passage", "novel_obstacle")
LAUNCH_PROFILES = {
    "A_baseline": ("with_intervention_recorder:=false", "with_memory_advisor:=false",
                   "with_costmap_audit:=false", "enable_memory_validation:=false"),
    "B_interpretation": ("with_intervention_recorder:=true", "with_memory_advisor:=false",
                         "with_costmap_audit:=false", "enable_memory_validation:=false"),
    "C_episodic_memory": ("with_intervention_recorder:=true", "with_memory_advisor:=true",
                          "with_costmap_audit:=true", "enable_memory_validation:=false"),
    "D_validated_memory": ("with_intervention_recorder:=true", "with_memory_advisor:=true",
                           "with_costmap_audit:=true", "enable_memory_validation:=true"),
}


@dataclass(frozen=True)
class TrialSpec:
    configuration: str
    scenario: str
    seed: int


def trial_matrix(seeds: Iterable[int]) -> list[TrialSpec]:
    seeds = list(seeds)
    specs: list[TrialSpec] = []
    for configuration in CONFIGURATIONS:
        for scenario in SCENARIOS:
            for seed in seeds:
                specs.append(TrialSpec(configuration, scenario, seed))
    return specs


def describe() -> str:
    return ("MNEMOS ablation: %d configurations x %d scenarios x N seeds. "
            "Every planned attempt must be recorded, including failures and "
            "collisions. No result is reported without matched seeds." %
            (len(CONFIGURATIONS), len(SCENARIOS)))


def write_manifest(specs: Iterable[TrialSpec], destination: str | Path) -> int:
    """Write a plan only; this never creates trial results or success labels."""
    path = Path(destination)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, fieldnames=(
            'configuration', 'scenario', 'seed', 'launch_arguments', 'status'))
        writer.writeheader()
        count = 0
        for spec in specs:
            writer.writerow({**spec.__dict__,
                             'launch_arguments': ' '.join(LAUNCH_PROFILES[spec.configuration]),
                             'status': 'planned'})
            count += 1
    return count


def main() -> int:
    parser = argparse.ArgumentParser(description=describe())
    parser.add_argument('--seeds', type=int, nargs='+', required=True,
                        help='Matched simulator seeds to include in every configuration/scenario cell.')
    parser.add_argument('--manifest', type=Path, required=True,
                        help='CSV path for a planned-trials manifest (not results).')
    args = parser.parse_args()
    if len(set(args.seeds)) != len(args.seeds):
        parser.error('seeds must be unique')
    count = write_manifest(trial_matrix(args.seeds), args.manifest)
    print(f'Wrote {count} planned trials to {args.manifest}; no experimental outcomes were generated.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
