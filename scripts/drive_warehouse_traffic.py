#!/usr/bin/env python3
"""Move the warehouse traffic cart on simulation time after Nav2 begins driving."""
import argparse
import json
import math
from pathlib import Path
import subprocess

import rclpy
from geometry_msgs.msg import Twist
from rclpy.node import Node
from rosgraph_msgs.msg import Clock

WORLD = 'mnemos_warehouse'


def position(scenario: str, seconds: float) -> float:
    if scenario == 'aisle_reopening':
        return 0.0 if seconds < 7.0 else 0.9
    # One crossing, then the cart parks at the side of the aisle.
    return -0.9 + 1.8 * min(seconds / 3.0, 1.0)


class Traffic(Node):
    def __init__(self, scenario: str, output: Path):
        super().__init__('mnemos_warehouse_traffic')
        self.scenario = scenario
        self.output = output.open('x', encoding='utf-8')
        self.sim_time = None
        self.started_at = None
        self.next_update = 0.0
        self.last_y = None
        self.create_subscription(Clock, '/clock', self.clock, 10)
        self.create_subscription(Twist, '/cmd_vel_autonomy', self.motion, 10)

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
        y = position(self.scenario, elapsed)
        if y == self.last_y:
            self.next_update = elapsed + 0.35
            return
        request = f'name:"traffic_cart", position:{{x:1.6, y:{y:.4f}, z:0}}, orientation:{{w:1}}'
        result = subprocess.run([
            'gz', 'service', '-s', f'/world/{WORLD}/set_pose',
            '--reqtype', 'gz.msgs.Pose', '--reptype', 'gz.msgs.Boolean',
            '--timeout', '2000', '--req', request,
        ], capture_output=True, text=True, timeout=5)
        if result.returncode or 'true' not in result.stdout.lower():
            raise RuntimeError(f'Gazebo rejected traffic pose: {result.stderr or result.stdout}')
        self.output.write(json.dumps(dict(sim_time=self.sim_time, elapsed=elapsed, x=1.6, y=y)) + '\n')
        self.output.flush()
        self.last_y = y
        self.next_update = elapsed + 0.35

    def close(self) -> None:
        self.output.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scenario', choices=('moving_traffic', 'aisle_reopening'), required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    rclpy.init()
    node = Traffic(args.scenario, args.output)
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
