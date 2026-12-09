#!/usr/bin/env python3
"""Launch one seeded Nav2 simulation trial and persist its measured outcome."""
from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
import signal
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'experiments/runners'))
from ablation_runner import LAUNCH_PROFILES, SCENARIOS
from prepare_scenario_world import TRAFFIC_SCENARIOS, HARD_SCENARIOS


def terminate_group(process: subprocess.Popen) -> None:
    # ROS launch can exit before its Gazebo grandchild. Both belong to the
    # new session created for this attempt, so check the whole process group.
    for sig, grace in ((signal.SIGINT, 20), (signal.SIGTERM, 5)):
        try:
            os.killpg(process.pid, sig)
        except ProcessLookupError:
            break
        deadline = time.monotonic() + grace
        while time.monotonic() < deadline:
            parent_exited = process.poll() is not None
            try:
                os.killpg(process.pid, 0)
            except ProcessLookupError:
                return
            if parent_exited and sig == signal.SIGINT:
                break
            time.sleep(0.1)
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    process.wait()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--configuration', choices=tuple(LAUNCH_PROFILES), required=True)
    parser.add_argument('--scenario', choices=(*SCENARIOS, *TRAFFIC_SCENARIOS, *HARD_SCENARIOS), required=True)
    parser.add_argument('--seed', type=int, required=True)
    parser.add_argument('--environment', choices=('lab', 'warehouse', 'aws_warehouse'),
                        help='Defaults to lab for the archived lab fixture and warehouse otherwise.')
    parser.add_argument('--map-session-id', help='Stable map identity when replaying frozen episodes.')
    parser.add_argument('--map', type=Path, required=True)
    parser.add_argument('--nav2-params', type=Path,
                        help='Optional Nav2 profile for an explicitly separate pilot or study.')
    parser.add_argument('--goal', type=Path, required=True)
    parser.add_argument('--database', type=Path, default=Path('results/trials.sqlite3'))
    parser.add_argument('--initial-pose', type=float, nargs=3, metavar=('X', 'Y', 'YAW'))
    parser.add_argument('--goal-timeout', type=float, default=120.0)
    parser.add_argument('--near-miss-threshold', type=float, default=0.30)
    parser.add_argument('--startup-timeout', type=float, default=90.0)
    parser.add_argument('--headless', action='store_true', help='Run Gazebo without its GUI.')
    parser.add_argument('--bag-reference', help='Recording identifier saved with each new episode.')
    parser.add_argument('--memory-metrics', type=Path,
                        help='Optional JSON metric annotations; omit until labeled evidence exists.')
    parser.add_argument('--prior-episodes-db', type=Path,
                        help='Optional captured episode DB copied into this isolated C/D trial.')
    parser.add_argument('--traffic-speed', type=float, default=0.6)
    parser.add_argument('--traffic-crossing-delay', type=float, default=1.5)
    parser.add_argument('--traffic-crossings', type=int, default=3)
    parser.add_argument('--traffic-block-seconds', type=float, default=7.0)
    parser.add_argument('--traffic-yield-distance', type=float, default=0.9)
    parser.add_argument('--traffic-cart-height', type=float, default=0.56,
                        help='Cart collision height; below the 0.25 m lidar plane models poor visibility.')
    args = parser.parse_args()
    if not args.map.is_file() or not args.goal.is_file():
        parser.error('--map and --goal must be existing files')
    if args.nav2_params and not args.nav2_params.is_file():
        parser.error('--nav2-params must be an existing file')
    if args.goal_timeout <= 0 or args.startup_timeout <= 0:
        parser.error('timeouts must be positive')
    if not math.isfinite(args.near_miss_threshold) or args.near_miss_threshold <= 0:
        parser.error('--near-miss-threshold must be finite and positive')
    if args.seed < 0:
        parser.error('--seed must be non-negative')
    if args.prior_episodes_db and not args.prior_episodes_db.is_file():
        parser.error('--prior-episodes-db must be an existing SQLite file')
    if args.prior_episodes_db and args.configuration not in ('C_episodic_memory', 'D_validated_memory'):
        parser.error('--prior-episodes-db is only valid for C/D memory configurations')
    if args.initial_pose and any(not math.isfinite(value) for value in args.initial_pose):
        parser.error('--initial-pose values must be finite')
    if (any(not math.isfinite(value) for value in (
            args.traffic_speed, args.traffic_crossing_delay, args.traffic_block_seconds,
            args.traffic_yield_distance, args.traffic_cart_height))
            or not 0 < args.traffic_speed <= 1 or args.traffic_crossing_delay < 0
            or args.traffic_crossings < 1 or args.traffic_block_seconds < 0
            or args.traffic_yield_distance < 0.7
            or not 0.15 <= args.traffic_cart_height <= 0.8):
        parser.error('invalid traffic parameters')
    goal_record = json.loads(args.goal.read_text(encoding='utf-8'))
    if not isinstance(goal_record, dict) or not all(key in goal_record for key in ('x', 'y')):
        parser.error('goal must be a JSON object with x and y coordinates')
    try:
        goal_x, goal_y = float(goal_record['x']), float(goal_record['y'])
    except (TypeError, ValueError):
        parser.error('goal x and y must be numeric')

    log_dir = Path('results/runtime_logs')
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / f'{args.configuration}_{args.scenario}_seed{args.seed}.log'
    episode_database = Path('results/episodes') / (
        f'{args.configuration}_{args.scenario}_seed{args.seed}.sqlite3')
    episode_database.parent.mkdir(parents=True, exist_ok=True)
    if episode_database.exists():
        parser.error(f'{episode_database} already exists; use a fresh seed to avoid reusing trial memory')
    if args.prior_episodes_db:
        shutil.copy2(args.prior_episodes_db, episode_database)
    scenario_world = Path('results/scenario_worlds') / f'{args.scenario}_seed{args.seed}.sdf'
    prepare_command = [
        sys.executable, str(ROOT / 'scripts/prepare_scenario_world.py'),
        '--scenario', args.scenario, '--goal-x', str(goal_x), '--goal-y', str(goal_y),
        '--output', str(scenario_world), '--environment', args.environment or (
            'lab' if args.map.resolve() == ROOT / 'experiments/fixtures/startup/lab.yaml' else 'warehouse'),
        '--seed', str(args.seed),
        '--cart-height', str(args.traffic_cart_height),
    ]
    subprocess.run(prepare_command, check=True)
    launch_args = [
        'ros2', 'launch', 'mnemos_bringup', 'full_system.launch.py',
        'with_navigation:=true', f'map:={args.map.resolve()}', f'seed:={args.seed}',
        f'headless:={str(args.headless).lower()}',
        f'world:={scenario_world.resolve()}',
        f'database_path:={episode_database.resolve()}',
        *LAUNCH_PROFILES[args.configuration],
    ]
    if args.map_session_id:
        launch_args.append(f'map_session_id:={args.map_session_id}')
    if args.nav2_params:
        launch_args.append(f'nav2_params:={args.nav2_params.resolve()}')
    if args.bag_reference:
        launch_args.append(f'bag_reference:={args.bag_reference}')
    launch: subprocess.Popen | None = None
    traffic: subprocess.Popen | None = None
    # Preserve previous attempts, including when a seed is repeated on a new map.
    with log_path.open('a') as log:
        print(f'\nTrial start: map={args.map.resolve()} goal={goal_record}', file=log, flush=True)
        try:
            launch = subprocess.Popen(launch_args, stdout=log, stderr=subprocess.STDOUT,
                                     start_new_session=True)
            safety_command = [sys.executable, str(ROOT / 'scripts/check_command_safety.py')]
            deadline = time.monotonic() + args.startup_timeout
            while time.monotonic() < deadline:
                if launch.poll() is not None:
                    raise RuntimeError(f'launch exited with code {launch.returncode}; see {log_path}')
                check = subprocess.run(safety_command, capture_output=True, text=True, timeout=12)
                if check.returncode == 0:
                    break
                time.sleep(1.0)
            else:
                raise TimeoutError(f'arbiter did not take sole /cmd_vel ownership; see {log_path}')

            if args.scenario in TRAFFIC_SCENARIOS:
                traffic_log = log_dir / f'traffic_{args.scenario}_seed{args.seed}.log'
                traffic_trace = log_dir / f'traffic_{args.scenario}_seed{args.seed}.jsonl'
                with traffic_log.open('w') as output:
                    traffic = subprocess.Popen([
                        sys.executable, str(ROOT / 'scripts/drive_warehouse_traffic.py'),
                        '--scenario', args.scenario, '--output', str(traffic_trace.resolve()),
                        '--speed', str(args.traffic_speed),
                        '--crossing-delay', str(args.traffic_crossing_delay),
                        '--crossings', str(args.traffic_crossings),
                        '--block-seconds', str(args.traffic_block_seconds),
                        '--yield-distance', str(args.traffic_yield_distance),
                    ], stdout=output, stderr=subprocess.STDOUT, start_new_session=True)
            command = [
                sys.executable, str(ROOT / 'scripts/run_nav2_goals.py'),
                '--goal', str(args.goal.resolve()), '--database', str(args.database.resolve()),
                '--configuration', args.configuration, '--scenario', args.scenario,
                '--seed', str(args.seed), '--goal-timeout', str(args.goal_timeout),
                '--near-miss-threshold', str(args.near_miss_threshold),
                '--episode-source', (str(args.prior_episodes_db.resolve())
                                     if args.prior_episodes_db else 'empty_trial_database'),
            ]
            if args.initial_pose:
                command += ['--initial-pose', *(str(value) for value in args.initial_pose)]
            if args.memory_metrics:
                command += ['--memory-metrics', str(args.memory_metrics.resolve())]
            result = subprocess.run(command, timeout=args.goal_timeout + 95)
            if traffic is not None:
                if traffic.poll() is not None:
                    raise RuntimeError(f'traffic controller exited early; see {traffic_log}')
                if not traffic_trace.exists() or traffic_trace.stat().st_size == 0:
                    raise RuntimeError(f'traffic never started; see {traffic_log}')
            # Keep an independent world-frame pose alongside the Nav2/odometry result.
            try:
                print('Gazebo model pose after trial:', file=log, flush=True)
                subprocess.run(['gz', 'model', '-m', 'mnemos', '-p'], stdout=log,
                               stderr=subprocess.STDOUT, timeout=5, check=True)
            except (OSError, subprocess.SubprocessError) as exc:
                print(f'Gazebo model pose unavailable: {exc}', file=log, flush=True)
            print(f'Trial process returned {result.returncode}; runtime log: {log_path}')
            return result.returncode
        finally:
            if traffic is not None:
                terminate_group(traffic)
            if launch is not None:
                terminate_group(launch)


if __name__ == '__main__':
    raise SystemExit(main())
