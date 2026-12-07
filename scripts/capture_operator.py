#!/usr/bin/env python3
"""Record one keyboard-operated Gazebo trial in a fresh session directory."""
import argparse
import json
import os
from pathlib import Path
import select
import signal
import subprocess
import sys
import termios
import time
import tty
from uuid import uuid4

from run_seeded_trial import ROOT, SCENARIOS, terminate_group

OVERRIDE = '/mnemos/human_override'
EVENTS = '/mnemos/intervention_events'
TOPICS = [OVERRIDE, EVENTS, '/cmd_vel_human', '/cmd_vel_autonomy', '/cmd_vel',
          '/odom', '/scan', '/tf', '/tf_static', '/clock', '/mnemos/command_arbitration']


def drive(trial, bag, scripted_action):
    import rclpy
    from geometry_msgs.msg import Twist
    from std_msgs.msg import Bool

    rclpy.init()
    node = rclpy.create_node('operator_keyboard')
    command = node.create_publisher(Twist, '/cmd_vel_human', 10)
    override = node.create_publisher(Bool, OVERRIDE, 10)
    active_until = 0
    speeds = {'w': (0.2, 0.), 'a': (0., 0.8), 'd': (0., -0.8), ' ': (0., 0.)}
    movement = Twist()
    original = None
    near_freight = False
    moving = False
    sent = False

    def observe_autonomy(msg):
        nonlocal moving
        moving = msg.linear.x >= (0.08 if scripted_action == 'avoid-blockage' else 0.14)

    def observe_scan(msg):
        nonlocal near_freight
        nearest = min((r for r in msg.ranges if msg.range_min <= r <= msg.range_max), default=float('inf'))
        near_freight = nearest < 0.62

    if scripted_action:
        if scripted_action == 'avoid-blockage':
            from sensor_msgs.msg import LaserScan
            from rclpy.qos import qos_profile_sensor_data
            node.create_subscription(LaserScan, '/scan', observe_scan, qos_profile_sensor_data)
        node.create_subscription(Twist, '/cmd_vel_autonomy', observe_autonomy, 10)
    else:
        original = termios.tcgetattr(sys.stdin)
        print('Watch Gazebo. Focus this terminal to drive. W forward, A/D turn, SPACE stop. '
              'Each key takes control for 0.8 s. Repeat to extend, R releases, Q ends the trial.',
              flush=True)
    try:
        if original is not None:
            tty.setcbreak(sys.stdin.fileno())
        while trial.poll() is None:
            if bag.poll() is not None:
                raise RuntimeError('Bag recorder stopped early. Inspect bag.log.')
            if scripted_action:
                rclpy.spin_once(node, timeout_sec=0.05)
                if moving and not sent and (scripted_action != 'avoid-blockage' or near_freight):
                    movement.linear.x, movement.angular.z = speeds['a' if scripted_action == 'avoid-blockage' else scripted_action]
                    active_until = time.monotonic() + 1.5
                    sent = True
                # Bound the publish rate even with queued autonomous messages.
                time.sleep(0.02)
            elif select.select([sys.stdin], [], [], 0.05)[0]:
                key = os.read(sys.stdin.fileno(), 1).decode(errors='ignore').lower()
                if key == 'q':
                    return 130
                if key == 'r':
                    active_until = 0
                if key in speeds:
                    movement.linear.x, movement.angular.z = speeds[key]
                    active_until = time.monotonic() + 0.8
            active = time.monotonic() < active_until
            if active:
                command.publish(movement)
            override.publish(Bool(data=active))
        return trial.returncode
    finally:
        if original is not None:
            termios.tcsetattr(sys.stdin, termios.TCSADRAIN, original)
        if rclpy.ok():
            override.publish(Bool(data=False))
            override.wait_for_all_acked(rclpy.duration.Duration(seconds=0.5))
            node.destroy_node()
            rclpy.shutdown()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    parser.add_argument('--seed', required=True, type=int)
    parser.add_argument('--ui', choices=('lidar_fpv', 'terminal'), default='lidar_fpv')
    parser.add_argument('--scenario', choices=SCENARIOS, default='temporary_blockage')
    parser.add_argument('--environment', choices=('lab', 'warehouse', 'aws_warehouse'), default='warehouse')
    parser.add_argument('--domain', type=int, default=79, help='Unused local simulation ROS domain')
    parser.add_argument('--headless', action='store_true', help='Run without the Gazebo window.')
    parser.add_argument('--scripted-check', choices=('turn', 'wait', 'avoid-blockage'),
                        help='Run a headless synthetic capture when autonomy moves. No keyboard input.')
    args = parser.parse_args()
    if (args.ui == 'terminal' and not args.scripted_check and not sys.stdin.isatty()) or args.seed < 0 or not 0 <= args.domain <= 101:
        parser.error('Use an interactive terminal, a nonnegative seed and a domain from 0 to 101.')
    run = args.directory.resolve()
    if run.exists():
        parser.error(f'{run} exists. Choose a fresh session directory.')
    if args.ui == 'terminal' and not args.scripted_check:
        input(f'Press Enter when ready to start simulated trial {args.seed}. ')
    run.mkdir(parents=True)
    reference = str(uuid4())
    os.environ.update(ROS_DOMAIN_ID=str(args.domain), ROS_AUTOMATIC_DISCOVERY_RANGE='LOCALHOST',
                      GZ_PARTITION=reference)
    config = 'B_interpretation'
    metadata = dict(bag_reference=reference, seed=args.seed, scenario=args.scenario,
                    configuration=config, environment=args.environment, input_device='scripted' if args.scripted_check else 'keyboard')
    metadata.update(ui_mode=args.ui, ui_version='lidar-fpv-1' if args.ui == 'lidar_fpv' else 'terminal-1',
                    git_revision=subprocess.check_output(['git', '-C', str(ROOT), 'rev-parse', 'HEAD'], text=True).strip())
    (run / 'session.json').write_text(json.dumps(metadata, indent=2) + '\n')
    fixture = ROOT / 'experiments/fixtures/startup'
    map_file, goal = fixture / 'lab.yaml', fixture / 'goal.json'
    if args.environment == 'warehouse':
        map_file = ROOT / 'src/mnemos_simulation/maps/warehouse.yaml'
        goal = ROOT / 'experiments/fixtures/warehouse/goal.json'
    if args.environment == 'aws_warehouse':
        map_file = ROOT / 'src/mnemos_simulation/maps/aws_warehouse.yaml'
        goal = ROOT / 'experiments/fixtures/aws_warehouse/goal.json'
    command = [sys.executable, str(ROOT / 'scripts/run_seeded_trial.py'), '--configuration', config,
               '--scenario', args.scenario, '--seed', str(args.seed), '--bag-reference', reference,
               '--environment', args.environment, '--map', str(map_file), '--goal', str(goal),
               '--database', 'trial.sqlite3', '--initial-pose', '0', '0', '0']
    if args.environment == 'warehouse':
        command += ['--map-session-id', 'warehouse-v1']
    if args.environment == 'aws_warehouse':
        command += ['--map-session-id', 'aws-warehouse-v1']
    if args.headless or args.scripted_check:
        command.append('--headless')
    with (run / 'bag.log').open('w') as bag_log, (run / 'trial.log').open('w') as trial_log:
        bag = subprocess.Popen(['ros2', 'bag', 'record', '-s', 'sqlite3', '-o', 'bag',
                                '--disable-keyboard-controls', '--topics', *TOPICS],
                               cwd=run, stdout=bag_log, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            trial = subprocess.Popen(command, cwd=run, stdout=trial_log, stderr=subprocess.STDOUT,
                                     start_new_session=True)
            try:
                if args.ui == 'lidar_fpv':
                    if args.scripted_check:
                        os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
                        os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')
                    from mnemos_intervention.operator_console import run_console
                    return run_console(trial, bag, args.scripted_check)
                return drive(trial, bag, {'turn': 'a', 'wait': ' '}.get(args.scripted_check, args.scripted_check))
            finally:
                if trial.poll() is None:
                    os.killpg(trial.pid, signal.SIGINT)
                    trial.wait()
        finally:
            terminate_group(bag)
            print(f'Session saved in {run}', flush=True)


if __name__ == '__main__':
    raise SystemExit(main())
