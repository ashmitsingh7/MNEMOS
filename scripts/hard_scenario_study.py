#!/usr/bin/env python3
"""Run and audit the unscored Step 9 hard-scenario pilot matrix."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import random
import sqlite3
import subprocess
import sys
from uuid import uuid4

from prepare_scenario_world import HARD_SCENARIOS
from run_seeded_trial import ROOT, terminate_group

sys.path.insert(0, str(ROOT / 'src/mnemos_evaluation'))
from mnemos_evaluation.ledger import TrialLedger, TrialRecord

PILOT_SEEDS = tuple(range(9001, 9006))
PILOT_CONFIGS = ('A_baseline', 'D_validated_memory')
INPUTS = (ROOT / 'experiments/protocols/mnemos_hard_scenarios.yaml',
          ROOT / 'scripts/prepare_scenario_world.py',
          ROOT / 'scripts/run_seeded_trial.py',
          ROOT / 'scripts/run_nav2_goals.py',
          ROOT / 'src/mnemos_bringup/launch/full_system.launch.py',
          ROOT / 'src/mnemos_bringup/launch/navigation.launch.py',
          ROOT / 'src/mnemos_evaluation/mnemos_evaluation/navigation_metrics.py',
          ROOT / 'src/mnemos_evaluation/mnemos_evaluation/ledger.py')


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def pilot_specs(order_seed: int, seed_start: int = 9001) -> list[dict]:
    specs = [dict(configuration=config, scenario=scenario, seed=seed)
             for scenario in HARD_SCENARIOS for seed in range(seed_start, seed_start + 5)
             for config in PILOT_CONFIGS]
    random.Random(order_seed).shuffle(specs)
    return specs


def key(row):
    return row['configuration'], row['scenario'], int(row['seed'])


def rows(database: Path) -> list[dict]:
    if not database.exists():
        return []
    with sqlite3.connect(database) as connection:
        connection.row_factory = sqlite3.Row
        return [dict(row) for row in connection.execute('SELECT * FROM trials')]


def initialize(output: Path, order_seed: int, prior: Path,
               seed_start: int = 9001, nav2_params: Path | None = None,
               goal_timeout: float = 90.) -> None:
    if output.exists():
        raise ValueError('pilot output must be a fresh directory')
    if not prior.is_file():
        raise ValueError(f'prior episode database missing: {prior}')
    if seed_start < 9001 or goal_timeout <= 0 or (nav2_params and not nav2_params.is_file()):
        raise ValueError('invalid pilot seed range, timeout, or Nav2 profile')
    if nav2_params:
        nav2_params = nav2_params.resolve()
        if not nav2_params.is_relative_to(ROOT):
            raise ValueError('pilot Nav2 profile must be inside the repository')
    output.mkdir(parents=True)
    inputs = (*INPUTS, *((nav2_params,) if nav2_params else ()))
    meta = dict(kind='unscored_step9_pilot', order_seed=order_seed, seed_start=seed_start,
                git_revision=subprocess.check_output(['git', '-C', ROOT, 'rev-parse', 'HEAD'], text=True).strip(),
                input_hashes={str(p.relative_to(ROOT)): sha256(p) for p in inputs},
                prior_path=str(prior.resolve()), prior_sha256=sha256(prior),
                nav2_params_path=str(nav2_params.resolve()) if nav2_params else None,
                goal_timeout_seconds=goal_timeout,
                memory_source='scripted commissioning episode; not human sourced',
                map_session_id='warehouse-v1', simulations_only=True)
    (output / 'metadata.json').write_text(json.dumps(meta, indent=2) + '\n')
    (output / 'manifest.json').write_text(json.dumps(pilot_specs(order_seed,seed_start), indent=2) + '\n')


def verify(output: Path, order_seed: int) -> tuple[list[dict], Path, dict]:
    meta = json.loads((output / 'metadata.json').read_text())
    if meta['order_seed'] != order_seed or meta['kind'] != 'unscored_step9_pilot':
        raise ValueError('pilot seed or kind changed')
    if any(sha256(ROOT / name) != digest for name, digest in meta['input_hashes'].items()):
        raise ValueError('pilot source files changed; retain and report existing attempts')
    prior = Path(meta['prior_path'])
    if not prior.is_file() or sha256(prior) != meta['prior_sha256']:
        raise ValueError('commissioning prior changed')
    specs = json.loads((output / 'manifest.json').read_text())
    if specs != pilot_specs(order_seed,meta.get('seed_start',9001)):
        raise ValueError('pilot manifest changed')
    return specs, prior, meta


def run(output: Path, order_seed: int, domain: int) -> None:
    specs, prior, meta = verify(output, order_seed)
    ledger = TrialLedger(output / 'trials.sqlite3')
    known = {key(row) for row in rows(output / 'trials.sqlite3')}
    for index, spec in enumerate(specs, 1):
        trial_dir = output / 'attempts' / f'{index:03}-{spec["scenario"]}-{spec["configuration"]}-{spec["seed"]}'
        existing = []
        for attempt in sorted(trial_dir.glob('attempt-*')):
            existing.extend(rows(attempt / 'outcome.sqlite3'))
        if len(existing) > 1:
            raise ValueError(f'duplicate pilot outcomes in {trial_dir}')
        if not existing:
            number = len(list(trial_dir.glob('attempt-*'))) + 1
            if number > 2:
                raise RuntimeError(f'two infrastructure attempts without outcome: {trial_dir}')
            attempt = trial_dir / f'attempt-{number}'
            attempt.mkdir(parents=True)
            fixture = ROOT / 'experiments/fixtures/hard_scenarios' / spec['scenario']
            cmd = [sys.executable, str(ROOT / 'scripts/run_seeded_trial.py'),
                   '--environment', 'warehouse', '--map-session-id', 'warehouse-v1',
                   '--headless', '--configuration', spec['configuration'],
                   '--scenario', spec['scenario'], '--seed', str(spec['seed']),
                   '--map', str(ROOT / 'src/mnemos_simulation/maps/warehouse.yaml'),
                   '--goal', str(fixture / 'goal.json'), '--initial-pose', '0', '0', '0',
                   '--database', str(attempt / 'outcome.sqlite3'),
                   '--near-miss-threshold', '0.30', '--goal-timeout',
                   str(meta.get('goal_timeout_seconds',90.))]
            if meta.get('nav2_params_path'):
                cmd += ['--nav2-params',meta['nav2_params_path']]
            if spec['configuration'] == 'D_validated_memory':
                cmd += ['--prior-episodes-db', str(prior)]
            env = dict(os.environ, ROS_DOMAIN_ID=str(domain), GZ_PARTITION=f'pilot-{uuid4()}',
                       ROS_AUTOMATIC_DISCOVERY_RANGE='LOCALHOST', ROS_LOG_DIR=str(attempt / 'ros_logs'))
            print(f'{index}/{len(specs)} pilot {spec}', flush=True)
            with (attempt / 'runner.log').open('w') as log:
                child = subprocess.Popen(cmd, cwd=attempt, env=env, stdout=log,
                                         stderr=subprocess.STDOUT, start_new_session=True)
                try:
                    code = child.wait(timeout=300)
                except subprocess.TimeoutExpired:
                    terminate_group(child)
                    code = 124
            (attempt / 'exit.json').write_text(json.dumps({'returncode': code}) + '\n')
            existing = rows(attempt / 'outcome.sqlite3')
        if existing:
            if len(existing) != 1 or key(existing[0]) != key(spec):
                raise ValueError(f'pilot outcome identity mismatch: {trial_dir}')
            if key(spec) not in known:
                ledger.append(TrialRecord(**existing[0]))
                known.add(key(spec))
        (output / 'progress.json').write_text(json.dumps(
            {'planned': len(specs), 'measured': len(known), 'remaining': len(specs)-len(known)}, indent=2) + '\n')
    if len(known) != len(specs):
        raise RuntimeError('pilot has missing trial outcomes; inspect attempt logs')


def gate_scenario(a: list[dict], d: list[dict]) -> dict:
    paired = [(x, y) for x, y in zip(sorted(a, key=lambda r:r['seed']),
                                     sorted(d, key=lambda r:r['seed']))
              if x['seed'] == y['seed']]
    if len(paired) != 5:
        raise ValueError('pilot gate requires five matched seeds')
    failures = sum(not x['success'] for x, _ in paired)
    near_miss_seeds = sum(x['minimum_clearance_meters'] is not None and x['near_miss_count'] > 0
                          for x, _ in paired)
    advantages = {}
    for metric, sign, margin in [('minimum_clearance_meters', 1, 0.05),
                                  ('path_length_meters', -1, 0.20),
                                  ('duration_seconds', -1, 2.0)]:
        deltas = [sign * (y[metric] - x[metric]) for x, y in paired
                  if x[metric] is not None and y[metric] is not None]
        if len(deltas) == 5:
            ordered = sorted(deltas)
            advantages[metric] = {'median_D_advantage': ordered[2],
                                  'improved_pairs': sum(delta > 0 for delta in deltas),
                                  'gate_pass': ordered[2] >= margin and sum(delta > 0 for delta in deltas) >= 3}
    keep = failures > 0 or near_miss_seeds >= 3 or any(x['gate_pass'] for x in advantages.values())
    return {'keep': keep, 'baseline_failures': failures,
            'baseline_near_miss_seeds': near_miss_seeds, 'paired_D_advantages': advantages}


def audit(output: Path, order_seed: int) -> dict:
    specs, _, _ = verify(output, order_seed)
    ledger = rows(output / 'trials.sqlite3')
    measured = {key(row): row for row in ledger}
    if len(measured) != len(ledger):
        raise ValueError('duplicate central ledger rows')
    matches = []
    for index, spec in enumerate(specs, 1):
        group = output / 'attempts' / f'{index:03}-{spec["scenario"]}-{spec["configuration"]}-{spec["seed"]}'
        found = [row for attempt in group.glob('attempt-*') for row in rows(attempt / 'outcome.sqlite3')]
        matches.append(len(found) == 1 and key(found[0]) == key(spec) and
                       measured.get(key(spec)) == found[0])
    result = {'kind': 'unscored_pilot_audit', 'planned': len(specs), 'ledger_rows': len(ledger),
              'reconciled': sum(matches), 'complete': len(ledger) == len(specs) and all(matches)}
    (output / 'audit.json').write_text(json.dumps(result, indent=2) + '\n')
    return result


def report(output: Path, order_seed: int) -> dict:
    checked = audit(output, order_seed)
    if not checked['complete']:
        raise ValueError('pilot audit incomplete')
    all_rows = rows(output / 'trials.sqlite3')
    scenarios = {}
    for scenario in HARD_SCENARIOS:
        a = [r for r in all_rows if r['scenario']==scenario and r['configuration']=='A_baseline']
        d = [r for r in all_rows if r['scenario']==scenario and r['configuration']=='D_validated_memory']
        scenarios[scenario] = gate_scenario(a, d)
    summary = {'kind': 'unscored_pilot_only', 'scope': 'simulation, one warehouse map',
               'gate': scenarios, 'audit': checked}
    (output / 'pilot_summary.json').write_text(json.dumps(summary, indent=2) + '\n')
    with (output / 'pilot_outcomes.csv').open('w', newline='') as stream:
        fields = ['scenario','configuration','seed','success','duration_seconds',
                  'path_length_meters','minimum_clearance_meters','near_miss_count',
                  'replan_count','recovery_behavior_count','collision_events','collision_observed']
        writer=csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows({field: row.get(field) for field in fields} for row in all_rows)
    return summary


def main() -> int:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('pilot','resume','status','report'))
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--seed', type=int, required=True, help='Pilot trial-order seed; simulator seeds are 9001-9005.')
    parser.add_argument('--domain', type=int, default=105)
    parser.add_argument('--prior', type=Path, default=ROOT/'results/local/warehouse-step6/inputs/prior.sqlite3')
    parser.add_argument('--seed-start',type=int,default=9001,
                        help='Pilot simulator seeds start here; second design uses 9011.')
    parser.add_argument('--nav2-params',type=Path)
    parser.add_argument('--goal-timeout',type=float,default=90.)
    args=parser.parse_args()
    output=args.output.resolve()
    if args.action=='pilot':
        initialize(output,args.seed,args.prior,args.seed_start,args.nav2_params,args.goal_timeout)
        run(output,args.seed,args.domain)
    elif args.action=='resume':run(output,args.seed,args.domain)
    elif args.action=='status':
        specs,_,_=verify(output,args.seed)
        print(json.dumps({'planned':len(specs),'measured':len(rows(output/'trials.sqlite3'))},indent=2))
    else:print(json.dumps(report(output,args.seed),indent=2))
    return 0

if __name__=='__main__':
    raise SystemExit(main())
