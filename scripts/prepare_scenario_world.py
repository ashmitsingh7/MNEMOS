"""Create deterministic SDF scenario variants without modifying source assets."""
from __future__ import annotations

import argparse
import math
from pathlib import Path
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
SCENARIOS = ('familiar_clear', 'temporary_blockage', 'cleared_passage', 'novel_obstacle')


def create_world(scenario: str, goal_x: float, goal_y: float, destination: Path) -> Path:
    if scenario not in SCENARIOS:
        raise ValueError(f'unknown scenario: {scenario}')
    source = ROOT / 'src/mnemos_simulation/worlds/lab.sdf'
    tree = ET.parse(source)
    world = tree.getroot().find('world')
    assert world is not None
    original = world.find("model[@name='movable_box']")
    if original is None:
        raise ValueError('base lab world has no movable_box model to use as a scenario obstacle')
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

    destination.parent.mkdir(parents=True, exist_ok=True)
    tree.write(destination, encoding='utf-8', xml_declaration=True)
    return destination


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scenario', choices=SCENARIOS, required=True)
    parser.add_argument('--goal-x', type=float, required=True)
    parser.add_argument('--goal-y', type=float, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if not all(map(lambda value: abs(value) < 3.0, (args.goal_x, args.goal_y))):
        parser.error('goal coordinates must be within the lab bounds (-3, 3)')
    path = create_world(args.scenario, args.goal_x, args.goal_y, args.output)
    print(path)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
