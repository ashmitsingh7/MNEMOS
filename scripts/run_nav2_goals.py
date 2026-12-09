#!/usr/bin/env python3
"""Run JSON-defined NavigateToPose goals and append every attempt to the ledger.

Collision counts are marked unobserved until the Gazebo contact stream is
received or a count is supplied explicitly. This avoids treating missing
instrumentation as zero collisions.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys
import time

import rclpy
from geometry_msgs.msg import PoseWithCovarianceStamped, PoseStamped
from nav2_msgs.action import NavigateToPose
from nav2_msgs.msg import BehaviorTreeLog
from nav_msgs.msg import Odometry, Path as NavigationPath
from sensor_msgs.msg import LaserScan
from ros_gz_interfaces.msg import Contacts
from lifecycle_msgs.srv import GetState
from rclpy.action import ActionClient
from rclpy.node import Node
from rclpy.parameter import Parameter
from rclpy.qos import QoSProfile, DurabilityPolicy, qos_profile_sensor_data
from std_msgs.msg import String

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src/mnemos_evaluation'))
from mnemos_evaluation.ledger import TrialLedger, TrialRecord
from mnemos_evaluation.navigation_metrics import NavigationMetrics


def yaw_quaternion(yaw: float) -> tuple[float, float, float, float]:
    return 0.0, 0.0, math.sin(yaw / 2.0), math.cos(yaw / 2.0)


class GoalRunner(Node):
    def __init__(self, ledger: TrialLedger, near_miss_threshold: float = 0.30) -> None:
        super().__init__('mnemos_scripted_goal_runner',
                         parameter_overrides=[Parameter('use_sim_time', value=True)])
        self.ledger = ledger
        self.client = ActionClient(self, NavigateToPose, '/navigate_to_pose')
        self.pose: tuple[float, float] | None = None
        self.path_length = 0.0
        self.interventions = 0
        self.in_human = False
        self.contact_events = 0
        self.contact_last_seen: dict[tuple[str, str], float] = {}
        self.contacts_observed = False
        self.metrics = NavigationMetrics(near_miss_threshold)
        self.measuring = False
        self.create_subscription(Odometry, '/odom', self._odom, 20)
        self.create_subscription(Contacts, '/mnemos/contact', self._contacts, 20)
        self.create_subscription(LaserScan, '/scan', self._scan, qos_profile_sensor_data)
        self.create_subscription(NavigationPath, '/plan', self._plan, 10)
        self.create_subscription(BehaviorTreeLog, '/behavior_tree_log', self._behavior_log, 10)
        self.create_subscription(String, '/mnemos/command_arbitration', self._arbitration, 20)
        self.initial_pose_pub = self.create_publisher(PoseWithCovarianceStamped, '/initialpose', 1)
        self.localized = False
        self.create_subscription(PoseWithCovarianceStamped, '/amcl_pose', self._amcl,
                                 QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL))
        self.navigator_state = self.create_client(GetState, '/bt_navigator/get_state')

    def _amcl(self, msg: PoseWithCovarianceStamped) -> None:
        self.localized = msg.header.frame_id == 'map'

    def _scan(self, msg: LaserScan) -> None:
        if self.measuring:
            self.metrics.observe_scan(msg.ranges, msg.angle_min, msg.angle_increment,
                                      msg.range_min, msg.range_max)

    def _plan(self, msg: NavigationPath) -> None:
        if self.measuring:
            self.metrics.observe_plan(len(msg.poses))

    def _behavior_log(self, msg: BehaviorTreeLog) -> None:
        if self.measuring:
            self.metrics.observe_behavior_changes(msg.event_log)

    def wait_for_navigation(self, initial_pose, timeout: float = 45.0) -> None:
        deadline = time.monotonic() + timeout
        next_initial_pose = 0.0
        while time.monotonic() < deadline:
            if (initial_pose is not None and (not self.localized or next_initial_pose == 0.0)
                    and time.monotonic() >= next_initial_pose):
                self.set_initial_pose(*initial_pose)
                next_initial_pose = time.monotonic() + 2.0
            if self.navigator_state.wait_for_service(timeout_sec=0.5):
                future = self.navigator_state.call_async(GetState.Request())
                rclpy.spin_until_future_complete(self, future, timeout_sec=1.0)
                if self.localized and future.done() and future.result().current_state.id == 3:
                    return
            rclpy.spin_once(self, timeout_sec=0.2)
        raise TimeoutError('Timed out waiting for AMCL pose and active Nav2 navigator')

    def _odom(self, msg: Odometry) -> None:
        p = msg.pose.pose.position
        current = (float(p.x), float(p.y))
        if self.pose is not None:
            self.path_length += math.dist(self.pose, current)
        self.pose = current

    def _contacts(self, msg: Contacts) -> None:
        self.contacts_observed = True
        now = time.monotonic()
        current = set()
        for contact in msg.contacts:
            first, second = contact.collision1.name, contact.collision2.name
            first_is_robot = first.startswith('mnemos::')
            second_is_robot = second.startswith('mnemos::')
            if first.startswith('ground::') or second.startswith('ground::'):
                continue
            if first_is_robot != second_is_robot:
                current.add(tuple(sorted((first, second))))

        release_after = 0.2
        for pair in current:
            last_seen = self.contact_last_seen.get(pair)
            if last_seen is None or now - last_seen > release_after:
                self.contact_events += 1
            self.contact_last_seen[pair] = now
        self.contact_last_seen = {
            pair: last_seen for pair, last_seen in self.contact_last_seen.items()
            if now - last_seen <= release_after
        }

    def _arbitration(self, msg: String) -> None:
        try:
            human = json.loads(msg.data).get('source') == 'human'
        except (json.JSONDecodeError, AttributeError):
            return
        if human and not self.in_human:
            self.interventions += 1
        self.in_human = human

    def set_initial_pose(self, x: float, y: float, yaw: float) -> None:
        msg = PoseWithCovarianceStamped()
        msg.header.frame_id = 'map'
        msg.header.stamp = self.get_clock().now().to_msg()
        msg.pose.pose.position.x = x
        msg.pose.pose.position.y = y
        _, _, msg.pose.pose.orientation.z, msg.pose.pose.orientation.w = yaw_quaternion(yaw)
        msg.pose.covariance[0] = 0.25
        msg.pose.covariance[7] = 0.25
        msg.pose.covariance[35] = 0.0685
        self.initial_pose_pub.publish(msg)

    def run_goal(self, goal: dict, *, configuration: str, scenario: str, seed: int,
                 timeout: float, collision_count: int | None,
                 initial_pose: tuple[float, float, float] | None,
                 memory_metrics: dict[str, float | None],
                 memory_metrics_source: str | None,
                 episode_source: str) -> TrialRecord:
        started = time.monotonic()
        success = False
        note = ''
        try:
            self.wait_for_navigation(initial_pose)
            if not self.client.wait_for_server(timeout_sec=min(timeout, 30.0)):
                raise TimeoutError('NavigateToPose action server unavailable')
            self.path_length = 0.0
            self.interventions = 0
            self.in_human = False
            self.contact_events = 0
            self.contact_last_seen.clear()
            self.contacts_observed = False
            self.metrics.reset()
            msg = NavigateToPose.Goal()
            msg.pose = PoseStamped()
            msg.pose.header.frame_id = 'map'
            msg.pose.header.stamp = self.get_clock().now().to_msg()
            msg.pose.pose.position.x = float(goal['x'])
            msg.pose.pose.position.y = float(goal['y'])
            yaw = float(goal.get('yaw', 0.0))
            _, _, msg.pose.pose.orientation.z, msg.pose.pose.orientation.w = yaw_quaternion(yaw)
            started = time.monotonic()
            self.measuring = True
            send_future = self.client.send_goal_async(msg)
            rclpy.spin_until_future_complete(self, send_future, timeout_sec=10.0)
            if not send_future.done():
                raise TimeoutError('timed out waiting for Nav2 to accept the goal')
            handle = send_future.result()
            if handle is None or not handle.accepted:
                raise RuntimeError('goal rejected by Nav2')
            result_future = handle.get_result_async()
            rclpy.spin_until_future_complete(self, result_future, timeout_sec=timeout)
            if not result_future.done():
                cancel_future = handle.cancel_goal_async()
                rclpy.spin_until_future_complete(self, cancel_future, timeout_sec=3.0)
                raise TimeoutError(f'goal exceeded {timeout:.1f}s timeout')
            result = result_future.result()
            success = int(result.status) == 4  # action_msgs/GoalStatus.STATUS_SUCCEEDED
            if not success:
                note = f'Nav2 action status={result.status}'
        except Exception as exc:  # Keep failed attempts in the ledger.
            note = str(exc)
        self.measuring = False
        return TrialRecord(
            configuration=configuration, scenario=scenario, success=success,
            duration_seconds=time.monotonic() - started,
            path_length_meters=self.path_length, interventions=self.interventions,
            collision_events=self.contact_events if collision_count is None else collision_count,
            notes=(f"goal={goal}; episodes={episode_source}; "
                   f"memory_dataset={memory_metrics_source or 'unannotated'}; {note}").strip(), seed=seed,
            collision_observed=self.contacts_observed or collision_count is not None,
            minimum_clearance_meters=self.metrics.minimum_clearance_meters,
            near_miss_count=self.metrics.near_miss_count,
            replan_count=self.metrics.replan_count,
            recovery_behavior_count=self.metrics.recovery_behavior_count,
            **memory_metrics)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--goal', type=Path, required=True,
                        help='JSON object with map-frame x, y, and optional yaw (one trial per process).')
    parser.add_argument('--database', type=Path, default=Path('results/trials.sqlite3'))
    parser.add_argument('--configuration', required=True)
    parser.add_argument('--scenario', required=True)
    parser.add_argument('--seed', type=int, required=True)
    parser.add_argument('--goal-timeout', type=float, default=120.0)
    parser.add_argument('--near-miss-threshold', type=float, default=0.30,
                        help='Robot body clearance threshold in meters; near-miss entries use 5 cm hysteresis.')
    parser.add_argument('--collision-count', type=int,
                        help='Observed collision count; omit when collision sensing is unavailable.')
    parser.add_argument('--initial-pose', type=float, nargs=3, metavar=('X', 'Y', 'YAW'))
    parser.add_argument('--memory-metrics', type=Path,
                        help='JSON annotations with retrieval_precision, contradiction_abstention_rate, stale_memory_reuse_rate.')
    parser.add_argument('--episode-source', default='unspecified',
                        help='Prior episode DB provenance label recorded in the trial ledger.')
    args = parser.parse_args()
    goal = json.loads(args.goal.read_text(encoding='utf-8'))
    if not isinstance(goal, dict) or not all(k in goal for k in ('x', 'y')):
        parser.error('goal file must contain one JSON object with x and y')
    try:
        if not all(math.isfinite(float(goal[k])) for k in ('x', 'y')):
            raise ValueError
        if 'yaw' in goal and not math.isfinite(float(goal['yaw'])):
            raise ValueError
    except (TypeError, ValueError):
        parser.error('goal coordinates and yaw must be finite numbers')
    if args.collision_count is not None and args.collision_count < 0:
        parser.error('--collision-count cannot be negative')
    if args.goal_timeout <= 0:
        parser.error('--goal-timeout must be positive')
    if not math.isfinite(args.near_miss_threshold) or args.near_miss_threshold <= 0:
        parser.error('--near-miss-threshold must be finite and positive')
    if args.seed < 0:
        parser.error('--seed must be non-negative')
    if args.initial_pose and any(not math.isfinite(value) for value in args.initial_pose):
        parser.error('--initial-pose values must be finite')
    metric_names = ('retrieval_precision', 'contradiction_abstention_rate', 'stale_memory_reuse_rate')
    memory_metrics: dict[str, float | None] = {name: None for name in metric_names}
    memory_metrics_source = None
    if args.memory_metrics:
        supplied = json.loads(args.memory_metrics.read_text(encoding='utf-8'))
        if (not isinstance(supplied, dict) or
                supplied.get('report_kind') != 'labeled_memory_dataset_evaluation' or
                supplied.get('data_kind') != 'measured' or supplied.get('contains_synthetic_data') is not False):
            parser.error('--memory-metrics must come from a measured labeled-memory dataset report')
        if supplied.get('seed') != args.seed:
            parser.error('memory dataset report seed must match the navigation trial seed')
        memory_metrics_source = str(supplied.get('source', 'unknown'))
        try:
            memory_metrics.update({name: None if supplied.get(name) is None else float(supplied[name])
                                   for name in metric_names})
            if any(value is not None and not math.isfinite(value)
                   for value in memory_metrics.values()):
                raise ValueError
        except (TypeError, ValueError):
            parser.error('memory metric annotations must be finite numbers or null')

    rclpy.init()
    node = GoalRunner(TrialLedger(args.database), args.near_miss_threshold)
    try:
        record = node.run_goal(goal, configuration=args.configuration, scenario=args.scenario,
                               seed=args.seed, timeout=args.goal_timeout,
                               collision_count=args.collision_count,
                               initial_pose=None if args.initial_pose is None else tuple(args.initial_pose),
                               memory_metrics=memory_metrics,
                               memory_metrics_source=memory_metrics_source,
                               episode_source=args.episode_source)
        node.ledger.append(record)
        print(json.dumps({**record.__dict__, 'created_at': None}, default=str))
    finally:
        node.destroy_node()
        rclpy.shutdown()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
