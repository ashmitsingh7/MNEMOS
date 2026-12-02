#!/usr/bin/env python3
"""Run a conservative scan-reactive mapping loop and export the latest grid.

This is a repeatable simulation helper, not a substitute for inspecting the
resulting map. It starts full_system.launch.py and saves an occupancy grid as
PGM/YAML when RTAB-Map publishes one.
"""
from __future__ import annotations

import argparse
import math
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

import rclpy
from geometry_msgs.msg import Twist
from nav_msgs.msg import OccupancyGrid, Odometry
from rclpy.node import Node
from sensor_msgs.msg import LaserScan
from std_msgs.msg import Bool


def save_grid(grid: OccupancyGrid, yaml_path: Path) -> None:
    info = grid.info
    if info.width <= 0 or info.height <= 0 or len(grid.data) != info.width * info.height:
        raise ValueError('occupancy grid dimensions do not match its data')
    if not math.isfinite(info.resolution) or info.resolution <= 0:
        raise ValueError('occupancy grid resolution must be finite and positive')
    if not any(int(value) >= 0 for value in grid.data):
        raise ValueError('occupancy grid contains no observed cells')
    pgm_path = yaml_path.with_suffix('.pgm')
    pgm_path.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    for y in range(info.height - 1, -1, -1):
        row = []
        for x in range(info.width):
            value = int(grid.data[y * info.width + x])
            gray = 205 if value < 0 else 255 - round(max(0, min(100, value)) * 2.55)
            row.append(str(gray))
        rows.append(' '.join(row))
    tmp_pgm = pgm_path.with_suffix('.pgm.tmp')
    tmp_yaml = yaml_path.with_suffix(yaml_path.suffix + '.tmp')
    tmp_pgm.write_text(f'P2\n{info.width} {info.height}\n255\n' + '\n'.join(rows) + '\n')
    origin = info.origin
    q = origin.orientation
    yaw = math.atan2(2.0 * (q.w * q.z + q.x * q.y),
                     1.0 - 2.0 * (q.y * q.y + q.z * q.z))
    yaml = (f'image: {pgm_path.name}\nresolution: {info.resolution:.9g}\n'
            f'origin: [{origin.position.x:.9g}, {origin.position.y:.9g}, {yaw:.9g}]\n'
            'negate: 0\noccupied_thresh: 0.65\nfree_thresh: 0.196\nmode: trinary\n')
    tmp_yaml.write_text(yaml)
    tmp_pgm.replace(pgm_path)
    tmp_yaml.replace(yaml_path)


class MappingCapture(Node):
    def __init__(self, duration: float) -> None:
        super().__init__('mnemos_mapping_capture')
        self.duration = duration
        self.started = time.monotonic()
        self.route_started: float | None = None
        self.finished = False
        self.readiness_lost = False
        self.ready = False
        self.scan: LaserScan | None = None
        self.turn_until = 0.0
        self.turn_sign = 1.0
        self.latest_grid: OccupancyGrid | None = None
        self.last_position: tuple[float, float] | None = None
        self.path_length = 0.0
        self.override_pub = self.create_publisher(Bool, '/mnemos/human_override', 10)
        self.cmd_pub = self.create_publisher(Twist, '/cmd_vel_autonomy', 10)
        self.create_subscription(Bool, '/mnemos/slam_inputs_ready', self._readiness, 10)
        self.create_subscription(LaserScan, '/scan', self._scan, 10)
        self.create_subscription(OccupancyGrid, '/rtabmap/map', self._map, 10)
        self.create_subscription(Odometry, '/odom', self._odom, 20)
        self.timer = self.create_timer(0.05, self._step)

    def _readiness(self, message: Bool) -> None:
        if self.route_started is not None and not message.data:
            self.readiness_lost = True
        self.ready = message.data

    def _scan(self, message: LaserScan) -> None:
        self.scan = message

    def _map(self, message: OccupancyGrid) -> None:
        self.latest_grid = message

    def _odom(self, message: Odometry) -> None:
        position = message.pose.pose.position
        current = (float(position.x), float(position.y))
        if self.last_position is not None:
            self.path_length += math.dist(self.last_position, current)
        self.last_position = current

    def _sector_min(self, start_deg: float, end_deg: float) -> float | None:
        if self.scan is None:
            return None
        lo, hi = sorted((math.radians(start_deg), math.radians(end_deg)))
        values = []
        saw_clear_ray = False
        for i, value in enumerate(self.scan.ranges):
            angle = self.scan.angle_min + i * self.scan.angle_increment
            if lo <= angle <= hi:
                if math.isfinite(value) and self.scan.range_min <= value <= self.scan.range_max:
                    values.append(value)
                elif math.isinf(value) and value > 0:
                    saw_clear_ray = True
        if values:
            return min(values)
        return self.scan.range_max if saw_clear_ray else None

    def _step(self) -> None:
        now = time.monotonic()
        if self.ready and self.route_started is None:
            self.route_started = now
        elapsed = 0.0 if self.route_started is None else now - self.route_started
        self.override_pub.publish(Bool(data=False))
        command = Twist()
        if self.ready and self.scan is not None and elapsed < self.duration:
            front = self._sector_min(-22.5, 22.5)
            left = self._sector_min(35.0, 110.0)
            right = self._sector_min(-110.0, -35.0)
            if front is None or left is None or right is None:
                command = Twist()
            elif now < self.turn_until:
                command.angular.z = 0.35 * self.turn_sign
            elif front < 0.85:
                self.turn_sign = 1.0 if left >= right else -1.0
                self.turn_until = now + 2.1
                command.angular.z = 0.35 * self.turn_sign
            elif min(left, right) < 0.38:
                # A narrow side clearance is a conservative stop condition.
                command = Twist()
            else:
                command.linear.x = 0.12
        self.cmd_pub.publish(command)
        if elapsed >= self.duration:
            if not self.finished:
                self.get_logger().info('Mapping route complete; waiting for a final grid update.')
                self.finished = True
            self.cmd_pub.publish(Twist())
            self.timer.cancel()


def run(args: argparse.Namespace) -> int:
    launch_log = args.output.with_suffix('.launch.log')
    launch_log.parent.mkdir(parents=True, exist_ok=True)
    scenario_world = args.output.with_name(args.output.stem + '_clear_world.sdf')
    subprocess.run([
        sys.executable, str(Path(__file__).with_name('prepare_scenario_world.py')),
        '--scenario', 'familiar_clear', '--goal-x', '1.0', '--goal-y', '1.0',
        '--output', str(scenario_world),
    ], check=True)
    with launch_log.open('w') as log:
        launch = subprocess.Popen(
            ['ros2', 'launch', 'mnemos_bringup', 'full_system.launch.py',
             'with_navigation:=false', 'headless:=true', f'seed:={args.seed}',
             f'slam_database_path:={args.output.with_suffix(".db").resolve()}',
             f'world:={scenario_world.resolve()}'],
            stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            rclpy.init()
            node = MappingCapture(args.duration)
            deadline = time.monotonic() + args.duration + args.startup_timeout + 10.0
            while rclpy.ok() and time.monotonic() < deadline:
                rclpy.spin_once(node, timeout_sec=0.1)
                if node.readiness_lost:
                    raise RuntimeError(f'SLAM input readiness was lost during capture; see {launch_log}')
                if launch.poll() is not None:
                    raise RuntimeError(f'full_system launch exited with {launch.returncode}; see {launch_log}')
                if node.latest_grid is not None and node.finished:
                    break
            node.cmd_pub.publish(Twist())
            if not node.finished:
                raise RuntimeError(f'SLAM inputs did not become ready or route timed out; see {launch_log}')
            if node.path_length < args.minimum_distance:
                raise RuntimeError(
                    f'robot traveled only {node.path_length:.2f} m; refusing a stationary/poor-coverage map')
            if node.latest_grid is None:
                raise RuntimeError(f'no /rtabmap/map received; see {launch_log}')
            save_grid(node.latest_grid, args.output)
            print(f'Measured odometry path length: {node.path_length:.2f} m')
            print(f'Saved latest received grid ({node.latest_grid.info.width}x{node.latest_grid.info.height}) to {args.output}')
            print('Inspect the map before using it for navigation; this script does not validate map quality.')
            node.destroy_node()
            rclpy.shutdown()
            return 0
        finally:
            if launch.poll() is None:
                os.killpg(launch.pid, signal.SIGINT)
                try:
                    launch.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    os.killpg(launch.pid, signal.SIGTERM)
                    launch.wait(timeout=5)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True, help='Output map YAML path, e.g. maps/lab.yaml')
    parser.add_argument('--duration', type=float, default=90.0, help='Exploration duration in seconds')
    parser.add_argument('--startup-timeout', type=float, default=60.0,
                        help='Maximum additional wait for SLAM/map startup')
    parser.add_argument('--seed', type=int, default=1, help='Gazebo random seed')
    parser.add_argument('--minimum-distance', type=float, default=1.0,
                        help='Minimum odometry path length required before saving a map')
    args = parser.parse_args()
    if args.duration <= 0 or args.startup_timeout <= 0 or args.minimum_distance <= 0:
        parser.error('duration, startup-timeout, and minimum-distance must be positive')
    if args.output.suffix.lower() != '.yaml':
        parser.error('--output must end in .yaml')
    return run(args)


if __name__ == '__main__':
    raise SystemExit(main())
