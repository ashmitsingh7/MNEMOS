#!/usr/bin/env python3
"""Audit /cmd_vel ownership and optionally exercise arbiter transitions in sim.

The active check refuses to publish commands unless a ROS /clock publisher is
present, to avoid accidentally exercising the robot command path on hardware.
"""
from __future__ import annotations

import argparse
import json
import time

import rclpy
from geometry_msgs.msg import Twist
from rclpy.node import Node
from std_msgs.msg import Bool, String


class SafetyCheck(Node):
    def __init__(self) -> None:
        super().__init__('mnemos_command_safety_check')
        self.autonomy_pub = self.create_publisher(Twist, '/cmd_vel_autonomy', 10)
        self.human_pub = self.create_publisher(Twist, '/cmd_vel_human', 10)
        self.override_pub = self.create_publisher(Bool, '/mnemos/human_override', 10)
        self.state = {'source': None, 'linear': None, 'angular': None}
        self.create_subscription(String, '/mnemos/command_arbitration', self._status, 10)
        self.create_subscription(Twist, '/cmd_vel', self._command, 10)

    def _status(self, msg: String) -> None:
        try:
            self.state['source'] = json.loads(msg.data).get('source')
        except (json.JSONDecodeError, AttributeError):
            self.state['source'] = None

    def _command(self, msg: Twist) -> None:
        self.state['linear'] = msg.linear.x
        self.state['angular'] = msg.angular.z

    def tick_for(self, duration: float) -> None:
        until = time.monotonic() + duration
        while rclpy.ok() and time.monotonic() < until:
            rclpy.spin_once(self, timeout_sec=0.02)

    def send(self, publisher, *, linear: float = 0.0, angular: float = 0.0,
             override: bool | None = None, duration: float = 0.2) -> None:
        end = time.monotonic() + duration
        while time.monotonic() < end:
            if override is not None:
                self.override_pub.publish(Bool(data=override))
            if publisher is not None:
                msg = Twist()
                msg.linear.x, msg.angular.z = linear, angular
                publisher.publish(msg)
            rclpy.spin_once(self, timeout_sec=0.02)

    def expect(self, source: str, linear: float, angular: float = 0.0,
               timeout: float = 1.0) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            rclpy.spin_once(self, timeout_sec=0.02)
            if (self.state['source'] == source and self.state['linear'] is not None and
                    abs(self.state['linear'] - linear) <= 0.02 and
                    abs(self.state['angular'] - angular) <= 0.02):
                return
        raise RuntimeError(f'expected {source} ({linear:.2f}, {angular:.2f}); observed {self.state}')


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--exercise', action='store_true',
                        help='Publish bounded simulated commands and test arbitration transitions.')
    args = parser.parse_args()
    rclpy.init()
    node = SafetyCheck()
    try:
        node.tick_for(0.3)
        publishers = node.get_publishers_info_by_topic('/cmd_vel')
        owners = sorted(f'{p.node_namespace.rstrip("/")}/{p.node_name}' for p in publishers)
        print(f'/cmd_vel publishers: {owners}')
        if len(publishers) != 1 or publishers[0].node_name != 'mnemos_command_arbiter':
            raise RuntimeError('/cmd_vel must have exactly one publisher: mnemos_command_arbiter')
        if not args.exercise:
            print('Ownership check passed. Add --exercise to check live arbiter transitions.')
            return 0
        if not node.get_publishers_info_by_topic('/clock'):
            raise RuntimeError('--exercise requires a simulator publishing /clock; refusing command tests')

        node.send(node.autonomy_pub, linear=0.12, override=False)
        node.expect('autonomy', 0.12)
        node.send(None, override=True, duration=0.1)
        node.tick_for(0.45)  # Autonomous command becomes stale while override is active.
        node.expect('failsafe_stop', 0.0)
        node.send(node.human_pub, linear=0.10, override=True)
        node.expect('human', 0.10)
        node.send(node.human_pub, linear=1.0, override=True)
        node.expect('human', 0.45)  # Arbiter speed cap.
        node.send(None, override=False, duration=0.1)
        node.send(node.autonomy_pub, linear=0.0, override=False)
        node.expect('autonomy', 0.0)
        print('Arbiter transitions, stale-stop behavior, and speed cap passed.')
        return 0
    finally:
        if args.exercise:
            zero = Twist()
            for _ in range(5):
                node.override_pub.publish(Bool(data=False))
                node.autonomy_pub.publish(zero)
                node.human_pub.publish(zero)
                rclpy.spin_once(node, timeout_sec=0.02)
        node.destroy_node()
        rclpy.shutdown()


if __name__ == '__main__':
    raise SystemExit(main())
