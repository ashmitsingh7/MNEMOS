"""Create deterministic SDF scenario variants without modifying source assets."""
from __future__ import annotations

import argparse
import math
from pathlib import Path
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
SCENARIOS = ('familiar_clear', 'temporary_blockage', 'cleared_passage', 'novel_obstacle')
TRAFFIC_SCENARIOS = ('moving_traffic', 'aisle_reopening', 'repeated_traffic')


def create_world(scenario: str, goal_x: float, goal_y: float, destination: Path,
                 environment: str = 'warehouse', cart_height: float = 0.56) -> Path:
    if scenario not in (*SCENARIOS, *TRAFFIC_SCENARIOS):
        raise ValueError(f'unknown scenario: {scenario}')
    if environment not in ('lab', 'warehouse', 'aws_warehouse'):
        raise ValueError(f'unknown environment: {environment}')
    if not 0.15 <= cart_height <= 0.8:
        raise ValueError('cart height must be between 0.15 and 0.8 m')
    assets = ROOT / 'src/mnemos_simulation/worlds'
    source = assets / f'{environment}.sdf'
    tree = ET.parse(source)
    world = tree.getroot().find('world')
    assert world is not None
    original = world.find("model[@name='movable_box']")
    if original is None:
        original = ET.parse(assets / 'lab.sdf').find("world/model[@name='movable_box']")
    else:
        world.remove(original)

    if scenario in ('temporary_blockage', 'novel_obstacle'):
        x, y = goal_x * 0.5, goal_y * 0.5
        if scenario == 'novel_obstacle':
            # Place the novel box nearby, offset from the route midpoint.
            length = max(math.hypot(goal_x, goal_y), 1e-9)
            x, y = x - 0.85 * goal_y / length, y + 0.85 * goal_x / length
        obstacle = ET.fromstring(ET.tostring(original))
        obstacle.set('name', f'{scenario}_box')
        pose = obstacle.find('pose')
        if pose is None:
            pose = ET.Element('pose')
            obstacle.insert(1, pose)
        pose.text = f'{x:.4f} {y:.4f} 0.25 0 0 0'
        world.append(obstacle)

    if scenario in TRAFFIC_SCENARIOS:
        if environment != 'warehouse':
            raise ValueError('dynamic traffic scenarios require the warehouse')
        obstacle = ET.fromstring("""
        <model name="traffic_cart">
          <static>true</static>
          <pose>1.6 -0.9 0 0 0 0</pose>
          <link name="body">
            <collision name="body">
              <pose>0 0 0.28 0 0 0</pose>
              <geometry><box><size>0.48 0.38 0.56</size></box></geometry>
            </collision>
            <visual name="chassis">
              <pose>0 0 0.28 0 0 0</pose>
              <geometry><box><size>0.48 0.38 0.56</size></box></geometry>
              <material><diffuse>0.9 0.27 0.09 1</diffuse></material>
            </visual>
            <sensor name="contact" type="contact">
              <always_on>true</always_on><update_rate>50</update_rate>
              <contact><collision>body</collision><topic>/mnemos/contact</topic></contact>
            </sensor>
          </link>
        </model>""")
        if scenario == 'aisle_reopening':
            obstacle.find('pose').text = '1.6 0 0 0 0 0'
        for geometry in obstacle.findall('link/collision/geometry/box/size') + obstacle.findall('link/visual/geometry/box/size'):
            geometry.text = f'0.48 0.38 {cart_height:.3f}'
        for body_pose in obstacle.findall('link/collision/pose') + obstacle.findall('link/visual/pose'):
            body_pose.text = f'0 0 {cart_height / 2:.3f} 0 0 0'
        world.append(obstacle)

    destination.parent.mkdir(parents=True, exist_ok=True)
    tree.write(destination, encoding='utf-8', xml_declaration=True)
    return destination


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--environment', choices=('lab', 'warehouse', 'aws_warehouse'), default='warehouse')
    parser.add_argument('--scenario', choices=(*SCENARIOS, *TRAFFIC_SCENARIOS), required=True)
    parser.add_argument('--goal-x', type=float, required=True)
    parser.add_argument('--goal-y', type=float, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--cart-height', type=float, default=0.56)
    args = parser.parse_args()
    xmax, ymax = {'lab': (3, 3), 'warehouse': (6.5, 4.5), 'aws_warehouse': (7, 10.5)}[args.environment]
    if not (abs(args.goal_x) < xmax and abs(args.goal_y) < ymax):
        parser.error('goal coordinates are outside the selected environment')
    path = create_world(args.scenario, args.goal_x, args.goal_y, args.output,
                        args.environment, args.cart_height)
    print(path)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
