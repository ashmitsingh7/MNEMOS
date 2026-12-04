#!/usr/bin/env python3
"""Freeze, execute and inspect the 320-run warehouse AMR navigation study."""
import argparse
from collections import Counter
import csv
import fcntl
import hashlib
import json
import os
from pathlib import Path
import random
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from uuid import uuid4

from run_seeded_trial import ROOT, SCENARIOS, terminate_group
from ablation_runner import CONFIGURATIONS, trial_matrix, write_manifest

sys.path.insert(0, str(ROOT / 'src/mnemos_evaluation'))
from mnemos_evaluation.ledger import TrialLedger, TrialRecord

SEEDS = range(1001, 1021)
ORDER_SEED = 731
MAP_SESSION = 'warehouse-v1'


def read_rows(path, sql):
    with sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True) as conn:
        conn.row_factory = sqlite3.Row
        return [dict(row) for row in conn.execute(sql)]


def checksum(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def save(path, value):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(value, sort_keys=True, indent=2) + '\n')
    temporary.replace(path)


def revision():
    return subprocess.check_output(['git', '-C', ROOT, 'rev-parse', 'HEAD'], text=True).strip()


def freeze(args):
    if args.study.exists():
        raise ValueError('Choose a fresh study directory')
    args.study.parent.mkdir(parents=True, exist_ok=True)
    if subprocess.check_output(['git', '-C', ROOT, 'status', '--porcelain']):
        raise ValueError('Freeze from a clean checkout to identify the software revision')
    with tempfile.TemporaryDirectory(dir=args.study.parent) as tmp:
        study = Path(tmp) / 'study'
        inputs = study / 'inputs'
        inputs.mkdir(parents=True)
        preflights = {}
        for scenario, session in [('familiar_clear', args.clear), ('temporary_blockage', args.blocked)]:
            results = read_rows(session / 'trial.sqlite3', 'SELECT * FROM trials')
            if len(results) != 1 or results[0]['scenario'] != scenario or not results[0]['success'] or not results[0]['collision_observed']:
                raise ValueError(f'Collision preflight or navigation incomplete for {scenario}')
            # Compare the generated world with the warehouse world for the same goal and scenario.
            from prepare_scenario_world import create_world
            expected = create_world(scenario, 3.2, 0.1, Path(tmp) / 'expected.sdf')
            world, = (session / 'results/scenario_worlds').glob('*.sdf')
            if checksum(world) != checksum(expected):
                raise ValueError(f'Preflight world mismatch for {scenario}')
            preflights[scenario] = dict(outcome=results[0], world_sha256=checksum(world))
        source, = (args.blocked / 'results/episodes').glob('*.sqlite3')
        metadata = json.loads((args.blocked / 'session.json').read_text())
        episodes = read_rows(source, 'SELECT identifier,kind,map_session_id,map_x,map_y,bag_reference FROM episodes')
        if (not episodes or any(r['map_session_id'] != MAP_SESSION or r['bag_reference'] != metadata['bag_reference']
                                for r in episodes) or not any(r['kind'] == 'avoid' and r['map_x'] is not None
                                and r['map_y'] is not None for r in episodes)):
            raise ValueError('Warehouse avoid prior is missing a spatial reference or bag provenance')
        if Path(str(source) + '-wal').exists():
            raise ValueError('Close the prior database before freezing')
        assets = [ROOT / 'src/mnemos_simulation/maps/warehouse.yaml', ROOT / 'src/mnemos_simulation/maps/warehouse.pgm',
                  ROOT / 'experiments/fixtures/warehouse/goal.json', ROOT / 'src/mnemos_bringup/config/nav2_params.yaml',
                  ROOT / 'experiments/protocols/mnemos_ablation.yaml']
        for path in assets:
            shutil.copyfile(path, inputs / path.name)
        shutil.copyfile(source, inputs / 'prior.sqlite3')
        trials = trial_matrix(SEEDS)
        random.Random(ORDER_SEED).shuffle(trials)
        write_manifest(trials, study / 'manifest.csv')
        bag, = (args.blocked / 'bag').glob('*.db3')
        save(study / 'protocol.json', dict(revision=revision(), map_session=MAP_SESSION,
             order_seed=ORDER_SEED, seeds=list(SEEDS), goal_timeout=90, preflights=preflights,
             prior_input_device=metadata['input_device'], prior_bag_sha256=checksum(bag),
             prior_bag_path=str(bag.resolve()), prior_episodes=episodes,
             hashes={str(p.relative_to(study)): checksum(p) for p in [study / 'manifest.csv', *inputs.iterdir()]}))
        study.rename(args.study)
    print(f'Froze {len(trials)} warehouse trials in {args.study}')


def key(spec):
    return spec['configuration'], spec['scenario'], int(spec['seed'])


def manifest(study):
    with (study / 'manifest.csv').open() as stream:
        specs = list(csv.DictReader(stream))
    if len(specs) != 320 or {key(s) for s in specs} != {
            (c, s, seed) for c in CONFIGURATIONS for s in SCENARIOS for seed in SEEDS}:
        raise ValueError('Incomplete or duplicated frozen design')
    return specs


def status(study):
    specs = manifest(study)
    ledger = study / 'trials.sqlite3'
    rows = read_rows(ledger, 'SELECT * FROM trials') if ledger.exists() else []
    planned = {key(s) for s in specs}
    measured = {key(r) for r in rows}
    if not measured <= planned or len(measured) != len(rows):
        raise ValueError('Ledger contains an unexpected or duplicate trial')
    observed = {key(r) for r in rows if r['collision_observed']}
    pairs = {s: {c: sum((c, s, seed) in observed and ('A_baseline', s, seed) in observed
                        for seed in SEEDS) for c in CONFIGURATIONS[1:]} for s in SCENARIOS}
    attempts = list((study / 'attempts').glob('*/*'))
    return dict(planned=len(planned), measured=len(measured), remaining=len(planned-measured),
                navigation_successes=sum(r['success'] for r in rows), collision_observed=len(observed),
                observed_collision_events=sum(r['collision_events'] for r in rows if r['collision_observed']),
                attempts=len(attempts), retries=sum(p.name != '1' for p in attempts),
                measured_by_configuration=dict(Counter(r['configuration'] for r in rows)),
                collision_observed_pairs=pairs, complete=len(observed) == len(planned))


def execute(args):
    from ament_index_python.packages import get_package_share_directory
    study = args.study.resolve()
    protocol = json.loads((study / 'protocol.json').read_text())
    if revision() != protocol['revision'] or subprocess.check_output(['git', '-C', ROOT, 'status', '--porcelain']):
        raise ValueError('Execute from the clean frozen revision')
    # The runner executes installed launch files; verify the deployed assets too.
    for package, folder in [('mnemos_simulation', 'worlds'), ('mnemos_bringup', 'launch'),
                            ('mnemos_bringup', 'config'), ('mnemos_robot_description', 'urdf')]:
        deployed = Path(get_package_share_directory(package)) / folder
        for path in (ROOT / 'src' / package / folder).glob('*'):
            if path.is_file() and checksum(path) != checksum(deployed / path.name):
                raise ValueError(f'Installed asset differs from frozen source: {path.name}')
    for name, expected in protocol['hashes'].items():
        if checksum(study / name) != expected:
            raise ValueError(f'Frozen input changed: {name}')
    ledger = TrialLedger(study / 'trials.sqlite3')
    with (study / 'run.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        done = {key(r) for r in read_rows(study / 'trials.sqlite3', 'SELECT * FROM trials')}
        for i, spec in enumerate(manifest(study), 1):
            config, scenario, seed = key(spec)
            if (config, scenario, seed) in done:
                continue
            group = study / 'attempts' / f'{i:03}-{config}-{scenario}-{seed}'
            # A scored attempt is immutable. Retry once only when there is no trial record.
            for number in (1, 2):
                attempt = group / str(number)
                db = attempt / 'outcome.sqlite3'
                if not attempt.exists():
                    attempt.mkdir(parents=True)
                    env = dict(os.environ, GZ_PARTITION=str(uuid4()), ROS_DOMAIN_ID=str(args.domain),
                               ROS_AUTOMATIC_DISCOVERY_RANGE='LOCALHOST', ROS_LOG_DIR=str(attempt / 'ros_logs'))
                    command = [sys.executable, str(ROOT / 'scripts/run_seeded_trial.py'),
                               '--environment', 'warehouse', '--map-session-id', MAP_SESSION, '--headless',
                               '--configuration', config, '--scenario', scenario, '--seed', str(seed),
                               '--map', str(study / 'inputs/warehouse.yaml'), '--goal', str(study / 'inputs/goal.json'),
                               '--database', str(db), '--goal-timeout', str(protocol['goal_timeout']),
                               '--initial-pose', '0', '0', '0']
                    if config in CONFIGURATIONS[2:]:
                        command += ['--prior-episodes-db', str(study / 'inputs/prior.sqlite3')]
                    print(f'{i}/320 {config} {scenario} seed {seed} attempt {number}', flush=True)
                    with (attempt / 'runner.log').open('w') as log:
                        child = subprocess.Popen(command, env=env, cwd=attempt, stdout=log,
                                                 stderr=subprocess.STDOUT, start_new_session=True)
                        try:
                            code = child.wait(timeout=310)
                        except subprocess.TimeoutExpired:
                            terminate_group(child)
                            code = 124
                    save(attempt / 'exit.json', dict(returncode=code))
                records = read_rows(db, 'SELECT * FROM trials') if db.exists() else []
                if records:
                    if len(records) != 1 or key(records[0]) != key(spec):
                        raise ValueError(f'Trial identity mismatch in {db}')
                    ledger.append(TrialRecord(**records[0]))
                    break
            save(study / 'progress.json', status(study))
    return 0 if status(study)['complete'] else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    for action in ('freeze', 'run', 'status'):
        command = sub.add_parser(action)
        command.add_argument('study', type=Path)
        if action == 'freeze':
            command.add_argument('--clear', type=Path, required=True)
            command.add_argument('--blocked', type=Path, required=True)
        if action == 'run':
            command.add_argument('--domain', type=int, default=88)
    args = parser.parse_args()
    if args.action == 'freeze':
        freeze(args)
    elif args.action == 'run':
        return execute(args)
    else:
        print(json.dumps(status(args.study), indent=2))


if __name__ == '__main__':
    raise SystemExit(main())
