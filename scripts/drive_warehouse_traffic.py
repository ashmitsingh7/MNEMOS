#!/usr/bin/env python3
"""Move the warehouse traffic cart on simulation time after Nav2 begins driving."""
import argparse
import json
import math
from pathlib import Path
import subprocess

import rclpy
from geometry_msgs.msg import Twist
from nav_msgs.msg import Odometry
from nav2_msgs.msg import CollisionMonitorState
from rclpy.node import Node
from rosgraph_msgs.msg import Clock

WORLD = 'mnemos_warehouse'


def position(scenario: str, seconds: float, speed: float = 0.6,
             crossing_delay: float = 1.5, crossings: int = 3,
             block_seconds: float = 7.0) -> float:
    if scenario == 'aisle_reopening':
        return 0.0 if seconds < block_seconds else 0.9
    travel = 1.8 / speed
    if scenario == 'moving_traffic':
        return -0.9 + 1.8 * min(seconds / travel, 1.0)
    cycle = travel + crossing_delay
    crossing = min(int(seconds / cycle), crossings - 1)
    phase = min(max(0.0, seconds - crossing * cycle) / travel, 1.0)
    return (-0.9 + 1.8 * phase) if crossing % 2 == 0 else (0.9 - 1.8 * phase)


def segment_clearance(robot: tuple[float, float], start_y: float, end_y: float) -> float:
    nearest_y = min(max(robot[1], min(start_y, end_y)), max(start_y, end_y))
    return math.hypot(robot[0] - 1.6, robot[1] - nearest_y)


def crossing_allowed(robot_x: float, robot_speed: float, speed: float) -> bool:
    """Only leave an endpoint if the robot cannot reach the conflict zone first."""
    if robot_x >= 2.35:
        return True
    if robot_x >= 0.85:
        return False
    time_to_conflict = (0.85 - robot_x) / max(abs(robot_speed), 0.25)
    return time_to_conflict > 0.9 / speed + 0.5


class Traffic(Node):
    def __init__(self, scenario: str, output: Path, speed: float = 0.6,
                 crossing_delay: float = 1.5, crossings: int = 3,
                 block_seconds: float = 7.0, yield_distance: float = 0.9):
        super().__init__('mnemos_warehouse_traffic')
        self.scenario = scenario
        self.output = output.open('x', encoding='utf-8')
        self.sim_time = None
        self.started_at = None
        self.next_update = 0.0
        self.last_y = None
        self.last_sim_time = None
        self.active_time = 0.0
        self.robot = None
        self.robot_time = None
        self.robot_speed = None
        self.monitor_action = None
        self.monitor_polygon = None
        self.retreat_target = None
        self.speed = speed
        self.crossing_delay = crossing_delay
        self.crossings = crossings
        self.block_seconds = block_seconds
        self.yield_distance = yield_distance
        self.create_subscription(Clock, '/clock', self.clock, 10)
        self.create_subscription(Twist, '/cmd_vel_autonomy', self.motion, 10)
        self.create_subscription(Odometry, '/odom', self.odom, 20)
        self.create_subscription(CollisionMonitorState, '/collision_monitor_state', self.monitor, 20)

    def monitor(self, message: CollisionMonitorState) -> None:
        self.monitor_action = int(message.action_type)
        self.monitor_polygon = message.polygon_name

    def odom(self, message: Odometry) -> None:
        pose = message.pose.pose.position
        self.robot = (float(pose.x), float(pose.y))
        self.robot_speed = float(message.twist.twist.linear.x)
        self.robot_time = self.sim_time

    def clock(self, message: Clock) -> None:
        self.sim_time = message.clock.sec + message.clock.nanosec / 1e9

    def motion(self, message: Twist) -> None:
        if self.started_at is None and self.sim_time is not None and (
                abs(message.linear.x) > 0.03 or abs(message.angular.z) > 0.15):
            self.started_at = self.sim_time
            self.get_logger().info(f'Traffic triggered at simulation time {self.started_at:.3f}')

    def step(self) -> None:
        if self.started_at is None or self.sim_time is None:
            return
        elapsed = max(0.0, self.sim_time - self.started_at)
        if elapsed < self.next_update:
            return
        delta = 0.0 if self.last_sim_time is None else min(max(self.sim_time - self.last_sim_time, 0.0), 0.5)
        candidate_time = self.active_time + delta
        previous_y = self.last_y if self.last_y is not None else (0.0 if self.scenario == 'aisle_reopening' else -0.9)
        candidate_y = position(self.scenario, candidate_time, self.speed,
                               self.crossing_delay, self.crossings, self.block_seconds)
        robot_fresh = (self.robot is not None and self.robot_time is not None and
                       self.sim_time - self.robot_time <= 0.5)
        clearance = (segment_clearance(self.robot, previous_y, candidate_y)
                     if robot_fresh else None)
        if self.retreat_target is not None:
            direction = 1.0 if self.retreat_target > previous_y else -1.0
            y = previous_y + direction * min(self.speed * delta,
                                              abs(self.retreat_target - previous_y))
            clearance = (segment_clearance(self.robot, previous_y, y)
                         if robot_fresh else None)
            if clearance is None or clearance < 0.7:
                y = previous_y
            elif abs(y - self.retreat_target) < 1e-6:
                self.retreat_target = None
            yielding = True
        else:
            starting_crossing = (self.scenario == 'repeated_traffic' and
                                 abs(previous_y) >= 0.85 and candidate_y != previous_y)
            unsafe_start = (starting_crossing and robot_fresh and
                            not crossing_allowed(self.robot[0], self.robot_speed or 0, self.speed))
            yielding = (candidate_y != previous_y and
                        (clearance is None or clearance < self.yield_distance or unsafe_start))
            if not yielding:
                self.active_time = candidate_time
            y = previous_y if yielding else candidate_y
            if yielding and robot_fresh and abs(previous_y) < 0.85:
                # A paused cart in the aisle can trap Nav2. Return to the
                # side away from the robot before retrying the crossing.
                direction = 1.0 if previous_y >= self.robot[1] else -1.0
                self.retreat_target = 0.9 * direction
                retreat = previous_y + direction * min(self.speed * delta,
                                                        abs(self.retreat_target - previous_y))
                if segment_clearance(self.robot, previous_y, retreat) >= 0.7:
                    y = retreat
                if self.scenario == 'repeated_traffic':
                    cycle = 1.8 / self.speed + self.crossing_delay
                    self.active_time = int(self.active_time / cycle) * cycle
        self.last_sim_time = self.sim_time
        self.next_update = elapsed + 0.1
        if y == self.last_y:
            self.record(elapsed, y, clearance, yielding)
            return
        request = f'name:"traffic_cart", position:{{x:1.6, y:{y:.4f}, z:0}}, orientation:{{w:1}}'
        result = subprocess.run([
            'gz', 'service', '-s', f'/world/{WORLD}/set_pose',
            '--reqtype', 'gz.msgs.Pose', '--reptype', 'gz.msgs.Boolean',
            '--timeout', '2000', '--req', request,
        ], capture_output=True, text=True, timeout=5)
        if result.returncode or 'true' not in result.stdout.lower():
            raise RuntimeError(f'Gazebo rejected traffic pose: {result.stderr or result.stdout}')
        self.record(elapsed, y, clearance, yielding)
        self.last_y = y

    def record(self, elapsed: float, y: float, clearance: float | None, yielding: bool) -> None:
        self.output.write(json.dumps(dict(sim_time=self.sim_time, elapsed=elapsed,
                                          active_time=self.active_time, x=1.6, y=y,
                                          robot=self.robot, center_clearance=clearance,
                                          robot_speed_mps=self.robot_speed,
                                          monitor_action=self.monitor_action,
                                          monitor_polygon=self.monitor_polygon,
                                          yielding=yielding)) + '\n')
        self.output.flush()

    def close(self) -> None:
        self.output.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scenario', choices=('moving_traffic', 'aisle_reopening', 'repeated_traffic'), required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--speed', type=float, default=0.6)
    parser.add_argument('--crossing-delay', type=float, default=1.5)
    parser.add_argument('--crossings', type=int, default=3)
    parser.add_argument('--block-seconds', type=float, default=7.0)
    parser.add_argument('--yield-distance', type=float, default=0.9)
    args = parser.parse_args()
    if (any(not math.isfinite(value) for value in (
            args.speed, args.crossing_delay, args.block_seconds, args.yield_distance))
            or not 0 < args.speed <= 1.0 or args.crossing_delay < 0
            or args.crossings < 1 or args.block_seconds < 0 or args.yield_distance < 0.7):
        parser.error('invalid traffic speed, delay, count, block time, or yield distance')
    rclpy.init()
    node = Traffic(args.scenario, args.output, args.speed, args.crossing_delay,
                   args.crossings, args.block_seconds, args.yield_distance)
    try:
        while rclpy.ok():
            rclpy.spin_once(node, timeout_sec=0.05)
            node.step()
    finally:
        node.close()
        node.destroy_node()
        rclpy.shutdown()


if __name__ == '__main__':
    main()
