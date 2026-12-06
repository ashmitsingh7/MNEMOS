#!/usr/bin/env python3
"""Run paired warehouse traffic trials and report safety and traffic coverage."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
MAP = ROOT / 'src/mnemos_simulation/maps/warehouse.yaml'
GOAL = ROOT / 'experiments/fixtures/warehouse/goal.json'
DEFAULT_PRIOR = ROOT / 'results/local/warehouse-step6/inputs/prior.sqlite3'
SOURCE_ASSETS = (
    'scripts/traffic_study.py', 'scripts/run_seeded_trial.py',
    'scripts/drive_warehouse_traffic.py', 'scripts/prepare_scenario_world.py',
    'src/mnemos_bringup/config/nav2_params.yaml',
    'src/mnemos_simulation/worlds/warehouse.sdf',
    'src/mnemos_simulation/maps/warehouse.pgm',
)
PROFILES = {
    'repeated_nominal': dict(scenario='repeated_traffic', speed=0.35, delay=1.5, crossings=3, block=7, height=0.56),
    'repeated_fast': dict(scenario='repeated_traffic', speed=0.7, delay=0.8, crossings=3, block=7, height=0.56),
    'repeated_dense': dict(scenario='repeated_traffic', speed=0.45, delay=0.4, crossings=5, block=7, height=0.56),
    'repeated_low_cart': dict(scenario='repeated_traffic', speed=0.35, delay=1.5, crossings=3, block=7, height=0.18),
    'reopening_short': dict(scenario='aisle_reopening', speed=0.6, delay=1.5, crossings=3, block=4, height=0.56),
    'reopening_long': dict(scenario='aisle_reopening', speed=0.6, delay=1.5, crossings=3, block=10, height=0.56),
}
CONFIGURATIONS = ('A_baseline', 'D_validated_memory')


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def freeze(study: Path, seeds: list[int], prior: Path) -> None:
    if study.exists():
        raise ValueError('choose a fresh study directory')
    if not seeds or len(seeds) != len(set(seeds)) or any(seed < 0 for seed in seeds):
        raise ValueError('seeds must be unique nonnegative integers')
    if not prior.is_file():
        raise FileNotFoundError(prior)
    study.mkdir(parents=True)
    (study / 'protocol.json').write_text(json.dumps(dict(
        revision=subprocess.check_output(['git', '-C', ROOT, 'rev-parse', 'HEAD'], text=True).strip(),
        seeds=seeds, profiles=PROFILES, configurations=CONFIGURATIONS,
        map_sha256=sha256(MAP), goal_sha256=sha256(GOAL),
        source_sha256={name: sha256(ROOT / name) for name in SOURCE_ASSETS},
        prior=str(prior.resolve()), prior_sha256=sha256(prior),
        safety=dict(max_contacts=0, min_center_distance_m=0.7,
                    repeated_sign_changes=2)), sort_keys=True, indent=2) + '\n')


def trial_row(path: Path) -> dict | None:
    if not path.exists():
        return None
    with sqlite3.connect(path) as db:
        db.row_factory = sqlite3.Row
        rows = [dict(row) for row in db.execute('SELECT * FROM trials')]
    if len(rows) > 1:
        raise ValueError(f'multiple trials in {path}')
    return rows[0] if rows else None


def trace_metrics(path: Path) -> dict:
    points = [json.loads(line) for line in path.read_text().splitlines()]
    distances = [math.hypot(point['robot'][0] - point['x'], point['robot'][1] - point['y'])
                 for point in points if point['robot'] is not None]
    near_misses = 0
    in_near_miss = False
    for distance in distances:
        close = distance < 0.8
        if close and not in_near_miss:
            near_misses += 1
        in_near_miss = close
    signs = []
    for point in points:
        sign = 1 if point['y'] >= 0.8 else -1 if point['y'] <= -0.8 else 0
        if sign and (not signs or sign != signs[-1]):
            signs.append(sign)
    stop_events = 0
    stop_distances = []
    stop_origin = None
    last_action = None
    for point in points:
        action = point.get('monitor_action')
        if action == 1 and last_action != 1:
            stop_events += 1
            stop_origin = point['robot']
        if stop_origin is not None and point['robot'] is not None:
            if abs(point.get('robot_speed_mps') or 0) <= 0.03:
                stop_distances.append(math.dist(stop_origin, point['robot']))
                stop_origin = None
        if action != 1 and last_action == 1:
            stop_origin = None
        last_action = action
    return dict(samples=len(points), min_center_distance_m=min(distances, default=None),
                near_miss_events=near_misses,
                monitor_stop_events=stop_events,
                max_observed_stop_distance_m=max(stop_distances, default=None),
                yielded_samples=sum(bool(point['yielding']) for point in points),
                endpoint_sign_changes=max(0, len(signs) - 1),
                final_cart_y=points[-1]['y'] if points else None)


def collect(study: Path) -> dict:
    protocol = json.loads((study / 'protocol.json').read_text())
    rows = []
    for name, profile in protocol['profiles'].items():
        for seed in protocol['seeds']:
            for config in protocol['configurations']:
                attempt = study / 'attempts' / name / str(seed) / config
                record = trial_row(attempt / 'trial.sqlite3')
                if record is None:
                    continue
                trace = attempt / 'results/runtime_logs' / f"traffic_{profile['scenario']}_seed{seed}.jsonl"
                metrics = trace_metrics(trace) if trace.exists() else {}
                complete_crossings = (metrics.get('endpoint_sign_changes', 0) >= 2
                                      if profile['scenario'] == 'repeated_traffic' else True)
                safe = (bool(record['collision_observed']) and record['collision_events'] == 0
                        and metrics.get('min_center_distance_m') is not None
                        and metrics['min_center_distance_m'] >= protocol['safety']['min_center_distance_m'])
                rows.append(dict(profile=name, configuration=config, seed=seed,
                                 success=bool(record['success']), collision_observed=bool(record['collision_observed']),
                                 collision_events=record['collision_events'],
                                 duration_seconds=record['duration_seconds'],
                                 path_length_meters=record['path_length_meters'],
                                 complete_crossings=complete_crossings, safety_pass=safe, **metrics))
    expected = len(protocol['profiles']) * len(protocol['seeds']) * len(protocol['configurations'])
    paired = []
    by_key = {(row['profile'], row['seed'], row['configuration']): row for row in rows}
    for name in protocol['profiles']:
        for seed in protocol['seeds']:
            a = by_key.get((name, seed, 'A_baseline'))
            d = by_key.get((name, seed, 'D_validated_memory'))
            if a and d:
                paired.append(dict(profile=name, seed=seed,
                                   baseline_success=a['success'], memory_success=d['success'],
                                   baseline_contacts=a['collision_events'], memory_contacts=d['collision_events'],
                                   baseline_near_misses=a['near_miss_events'],
                                   memory_near_misses=d['near_miss_events'],
                                   duration_delta_seconds=d['duration_seconds'] - a['duration_seconds'],
                                   path_delta_meters=d['path_length_meters'] - a['path_length_meters']))
    return dict(expected=expected, measured=len(rows), complete=len(rows) == expected,
                all_goals_reached=len(rows) == expected and all(row['success'] for row in rows),
                all_safe=len(rows) == expected and all(row['safety_pass'] for row in rows),
                repeated_coverage_complete=(len(rows) == expected and
                                            all(row['complete_crossings'] for row in rows
                                                if row['profile'].startswith('repeated_'))),
                rows=rows, paired=paired)


def run(study: Path, domain: int) -> None:
    protocol = json.loads((study / 'protocol.json').read_text())
    for name, digest in protocol.get('source_sha256', {}).items():
        if sha256(ROOT / name) != digest:
            raise ValueError(f'frozen source changed: {name}')
    for source, digest in ((MAP, protocol['map_sha256']), (GOAL, protocol['goal_sha256']),
                           (Path(protocol['prior']), protocol['prior_sha256'])):
        if sha256(source) != digest:
            raise ValueError(f'frozen input changed: {source}')
    for name, profile in protocol['profiles'].items():
        for seed in protocol['seeds']:
            for config in protocol['configurations']:
                attempt = study / 'attempts' / name / str(seed) / config
                db = attempt / 'trial.sqlite3'
                if trial_row(db):
                    continue
                if attempt.exists():
                    raise ValueError(f'incomplete attempt retained at {attempt}; inspect it before retrying')
                attempt.mkdir(parents=True)
                command = [sys.executable, str(ROOT / 'scripts/run_seeded_trial.py'),
                           '--environment', 'warehouse', '--configuration', config,
                           '--scenario', profile['scenario'], '--seed', str(seed),
                           '--map', str(MAP), '--goal', str(GOAL), '--initial-pose', '0', '0', '0',
                           '--headless', '--goal-timeout', '90', '--database', str(db),
                           '--map-session-id', 'warehouse-v1',
                           '--traffic-speed', str(profile['speed']),
                           '--traffic-crossing-delay', str(profile['delay']),
                           '--traffic-crossings', str(profile['crossings']),
                           '--traffic-block-seconds', str(profile['block']),
                           '--traffic-cart-height', str(profile['height'])]
                if config == 'D_validated_memory':
                    command += ['--prior-episodes-db', protocol['prior']]
                env = dict(os.environ, ROS_DOMAIN_ID=str(domain), GZ_PARTITION=str(uuid4()),
                           ROS_AUTOMATIC_DISCOVERY_RANGE='LOCALHOST',
                           ROS_LOG_DIR=str((attempt / 'ros_logs').resolve()))
                print(f'{name} seed={seed} {config}', flush=True)
                with (attempt / 'runner.log').open('w') as output:
                    result = subprocess.run(command, cwd=attempt, env=env, stdout=output,
                                            stderr=subprocess.STDOUT, timeout=300)
                (attempt / 'exit.json').write_text(json.dumps(dict(returncode=result.returncode)) + '\n')
                (study / 'report.json').write_text(json.dumps(collect(study), sort_keys=True, indent=2) + '\n')


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    f = sub.add_parser('freeze')
    f.add_argument('study', type=Path)
    f.add_argument('--seeds', type=int, nargs='+', default=[4201, 4202, 4203])
    f.add_argument('--prior', type=Path, default=DEFAULT_PRIOR)
    r = sub.add_parser('run')
    r.add_argument('study', type=Path)
    r.add_argument('--domain', type=int, default=93)
    s = sub.add_parser('report')
    s.add_argument('study', type=Path)
    args = parser.parse_args()
    if args.action == 'freeze':
        freeze(args.study.resolve(), args.seeds, args.prior)
    elif args.action == 'run':
        run(args.study.resolve(), args.domain)
    else:
        print(json.dumps(collect(args.study.resolve()), indent=2))


if __name__ == '__main__':
    main()
