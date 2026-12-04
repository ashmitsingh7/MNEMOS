#!/usr/bin/env python3
"""Exercise the installed memory layer and NavFn on a frozen two-corridor map."""
import argparse
from contextlib import ExitStack
import json
import math
from pathlib import Path
import subprocess
import tempfile
import time

from ament_index_python.packages import get_package_prefix, get_package_share_directory
from geometry_msgs.msg import PoseStamped, TransformStamped, Twist
from lifecycle_msgs.srv import ChangeState
from nav2_msgs.action import ComputePathToPose
from nav2_msgs.srv import GetCostmap
from nav_msgs.msg import OccupancyGrid, Odometry
import rclpy
from rclpy.action import ActionClient
from rclpy.executors import SingleThreadedExecutor
from rclpy.parameter import Parameter
from rclpy.qos import DurabilityPolicy, QoSProfile
from sensor_msgs.msg import LaserScan
from std_msgs.msg import Bool, String
from tf2_ros import StaticTransformBroadcaster
import yaml

from mnemos_control.command_arbiter import CommandArbiter
from mnemos_intervention.recorder import InterventionRecorder
from mnemos_reasoning.memory_advisor import MemoryAdvisor


def corridor_map():
    grid = OccupancyGrid()
    grid.header.frame_id = 'map'
    grid.info.width, grid.info.height, grid.info.resolution = 88, 42, 0.05
    grid.info.origin.position.x, grid.info.origin.position.y = -2.2, -1.05
    grid.info.origin.orientation.w = 1.
    cells = []
    for j in range(grid.info.height):
        for i in range(grid.info.width):
            x, y = (i + 0.5) * 0.05 - 2.2, (j + 0.5) * 0.05 - 1.05
            wall = abs(y) > .9 or abs(x) > 2.05 or (abs(x) < .75 and abs(y) < .25)
            cells.append(-1 if i == 0 else (100 if wall else 0))
    grid.data = cells
    return grid


def exercise(output, directory, cleanup):
    config = yaml.safe_load((Path(get_package_share_directory('mnemos_bringup')) /
                            'config/nav2_params.yaml').read_text())
    config['planner_server']['ros__parameters']['use_sim_time'] = False
    params = config['global_costmap']['global_costmap']['ros__parameters']
    params.update(use_sim_time=False, robot_radius=.09, update_frequency=12.)
    params['inflation_layer']['inflation_radius'] = .18
    # Use static obstacles in this geometry fixture. The adviser's scan varies independently.
    params['obstacle_layer']['observation_sources'] = ''
    params['memory_layer'].update(memory_enabled=True, memory_session='corridor')
    yaml_path = directory / 'params.yaml'
    yaml_path.write_text(yaml.safe_dump(config))
    log = cleanup.enter_context((output / 'planner.log').open('w'))
    planner = subprocess.Popen([str(Path(get_package_prefix('nav2_planner')) /
        'lib/nav2_planner/planner_server'), '--ros-args', '--params-file', str(yaml_path)],
        stdout=log, stderr=subprocess.STDOUT)
    def stop_planner():
        planner.terminate()
        try:
            planner.wait(5)
        except subprocess.TimeoutExpired:
            planner.kill()
            planner.wait()
    cleanup.callback(stop_planner)

    rclpy.init(args=['--ros-args', '-p', f'database_path:={directory}/episodes.db',
                     '-p', 'map_session_id:=corridor'])
    cleanup.callback(rclpy.try_shutdown)
    executor = SingleThreadedExecutor()
    cleanup.callback(executor.shutdown)
    gate = rclpy.create_node('memory_route_gate')
    advisor = MemoryAdvisor()
    recorder = InterventionRecorder()
    arbiter = CommandArbiter()
    for node in (gate, advisor, recorder, arbiter):
        executor.add_node(node)
        cleanup.callback(node.destroy_node)

    def wait(predicate, label, timeout=10.):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if predicate():
                return
            if planner.poll() is not None:
                raise RuntimeError(f'planner exited during {label}; see {log.name}')
            executor.spin_once(timeout_sec=.05)
        raise TimeoutError(label)

    def result(future, label):
        wait(future.done, label)
        return future.result()

    map_pub = gate.create_publisher(OccupancyGrid, '/map', QoSProfile(
        depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL))
    map_pub.publish(corridor_map())
    broadcaster = StaticTransformBroadcaster(gate)
    transforms = []
    for parent, child, y in [('map', 'odom', .575), ('odom', 'base_footprint', 0.)]:
        tf = TransformStamped()
        tf.header.frame_id, tf.child_frame_id = parent, child
        tf.transform.rotation.w, tf.transform.translation.y = 1., y
        transforms.append(tf)
    broadcaster.sendTransform(transforms)
    pubs = [gate.create_publisher(kind, topic, 10) for kind, topic in [
        (Odometry, '/odom'), (LaserScan, '/scan'), (Twist, '/cmd_vel_autonomy'),
        (Bool, '/mnemos/human_override')]]
    distance, override = .5, False
    def inputs():
        odom = Odometry()
        odom.header.frame_id, odom.child_frame_id = 'odom', 'base_footprint'
        odom.header.stamp = gate.get_clock().now().to_msg()
        odom.pose.pose.orientation.w = 1.
        pubs[0].publish(odom)
        pubs[1].publish(LaserScan(range_min=.1, range_max=8., ranges=[distance] * 24))
        cmd = Twist()
        cmd.linear.x = .25
        pubs[2].publish(cmd)
        pubs[3].publish(Bool(data=override))
    gate.create_timer(.05, inputs)
    messages = []
    gate.create_subscription(String, '/mnemos/memory_advice',
                             lambda msg: messages.append(json.loads(msg.data)), 10)
    state = gate.create_client(ChangeState, '/planner_server/change_state')
    wait(state.service_is_ready, 'planner lifecycle service', 20.)
    for transition in (1, 3):
        req = ChangeState.Request()
        req.transition.id = transition
        assert result(state.call_async(req), 'planner transition').success

    costmap = gate.create_client(GetCostmap, '/global_costmap/get_costmap')
    action = ActionClient(gate, ComputePathToPose, '/compute_path_to_pose')
    wait(costmap.service_is_ready, 'global costmap')
    wait(action.server_is_ready, 'NavFn action')

    def grid():
        return list(result(costmap.call_async(GetCostmap.Request()), 'costmap snapshot').map.data)

    def route():
        goal = ComputePathToPose.Goal()
        goal.planner_id, goal.use_start = 'GridBased', True
        for field, x in [('start', -1.75), ('goal', 1.75)]:
            pose = PoseStamped()
            pose.header.frame_id = 'map'
            pose.pose.position.x, pose.pose.position.y = x, .10
            pose.pose.orientation.w = 1.
            setattr(goal, field, pose)
        handle = result(action.send_goal_async(goal), 'plan acceptance')
        assert handle.accepted
        outcome = result(handle.get_result_async(), 'NavFn result')
        assert outcome.status == 4 and outcome.result.error_code == 0
        return [(p.pose.position.x, p.pose.position.y) for p in outcome.result.path.poses]

    snapshots = {}
    def capture(name, costs):
        path = route()
        snapshots[name] = {'costs': costs, 'path': path}
        (output / f'{name}.json').write_text(json.dumps(snapshots[name]) + '\n')
        return min(path, key=lambda xy: abs(xy[0]))[1]

    wait(lambda: len(grid()) == 88 * 42, 'static map')
    baseline = grid()
    (output / 'baseline-costs.json').write_text(json.dumps({'values': sorted(set(baseline))}) + '\n')
    assert any(0 < cost < 253 for cost in baseline)
    assert capture('baseline', baseline) > .25
    override = True
    wait(lambda: recorder.store.count() == 1, 'operator capture')
    override = False
    episode = recorder.store.recent(1)[0]
    assert episode.map_x == 0. and episode.map_y == .575 and episode.kind.value == 'avoid'

    def await_grid(changed):
        costs = []
        def ready():
            nonlocal costs
            costs = grid()
            return (costs != baseline) == changed
        wait(ready, 'memory cost update')
        return costs

    applied = await_grid(True)
    assert len(applied) == len(baseline)
    for index, (a, b) in enumerate(zip(baseline, applied)):
        if a == b:
            continue
        x, y = (index % 88 + .5) * .05 - 2.2, (index // 88 + .5) * .05 - 1.05
        assert a == 0 and 0 < b <= 89 and math.hypot(x, y - .575) <= .550001
    assert capture('valid', applied) < -.25, 'expected alternate corridor'

    for name in ('contradicted', 'expired', 'disconnected'):
        if name == 'contradicted':
            distance = 7.
        elif name == 'expired':
            advisor.set_parameters([Parameter('maximum_age_seconds', value=0)])
        else:
            executor.remove_node(advisor)
        if name != 'disconnected':
            wait(lambda: messages and messages[-1].get('validation_status') ==
                 ('contradicted' if name == 'contradicted' else 'outdated'), name)
        capture(name, await_grid(False))
        assert snapshots[name] == snapshots['baseline'], name
        if name == 'contradicted':
            distance = .5
        elif name == 'expired':
            advisor.set_parameters([Parameter('maximum_age_seconds', value=86400)])
        if name != 'disconnected':
            await_grid(True)
    owners = gate.get_publishers_info_by_topic('/cmd_vel')
    assert [p.node_name for p in owners] == [arbiter.get_name()]
    print(f'PASS baseline=upper valid=lower contradicted=expired=disconnected=baseline '
          f'changed_cells={sum(a != b for a,b in zip(baseline, applied))} cmd_vel_owners=1')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    output = parser.parse_args().output
    output.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory() as directory, ExitStack() as cleanup:
        exercise(output, Path(directory), cleanup)


if __name__ == '__main__':
    main()
