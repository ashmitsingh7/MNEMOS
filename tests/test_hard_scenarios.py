"""Deterministic hard scenes and goal-scoped navigation measurements."""
from pathlib import Path
from types import SimpleNamespace
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
sys.path.insert(0, str(ROOT / 'src/mnemos_evaluation'))
from prepare_scenario_world import HARD_SCENARIOS, HARD_OBSTACLES, create_world, hard_obstacle_poses
from mnemos_evaluation.ledger import TrialLedger, TrialRecord
from mnemos_evaluation.navigation_metrics import NavigationMetrics


class HardScenarioTests(unittest.TestCase):
    def test_all_scenes_have_seeded_obstacles_and_contacts(self):
        with tempfile.TemporaryDirectory() as temporary:
            for scenario in HARD_SCENARIOS:
                a = Path(temporary) / f'{scenario}-a.sdf'
                b = Path(temporary) / f'{scenario}-b.sdf'
                create_world(scenario, 3.2, 0.1, a, seed=9001)
                create_world(scenario, 3.2, 0.1, b, seed=9001)
                self.assertEqual(a.read_bytes(), b.read_bytes())
                models = [m for m in ET.parse(a).findall('world/model')
                          if m.get('name', '').startswith('hard_')]
                self.assertEqual(len(models), len(HARD_OBSTACLES[scenario]))
                self.assertTrue(all(m.findtext('link/sensor/contact/topic') == '/mnemos/contact'
                                    for m in models))
                self.assertNotEqual(hard_obstacle_poses(scenario, 9001),
                                    hard_obstacle_poses(scenario, 9002))

    def test_hard_scene_requires_seed_and_original_warehouse(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'world.sdf'
            with self.assertRaises(ValueError):
                create_world('narrow_aisle', 3.2, 0.1, path)
            with self.assertRaises(ValueError):
                create_world('narrow_aisle', 3.2, 0.1, path, environment='aws_warehouse', seed=9001)

    def test_clearance_events_replans_and_recoveries(self):
        metrics = NavigationMetrics(0.30)
        self.assertIsNone(metrics.minimum_clearance_meters)
        metrics.observe_scan([float('inf'), float('nan')], 0, 0.1, 0.12, 8.0)
        self.assertIsNone(metrics.minimum_clearance_meters)
        for distance in (0.38, 0.37, 0.46, 0.38):
            metrics.observe_scan([distance], 0, 0.1, 0.12, 8.0)
        self.assertAlmostEqual(metrics.minimum_clearance_meters, 0.28)
        self.assertEqual(metrics.near_miss_count, 2)
        for poses in (0, 2, 3, 2):
            metrics.observe_plan(poses)
        self.assertEqual(metrics.replan_count, 2)
        changes = [SimpleNamespace(node_name='Spin', previous_status='IDLE', current_status='RUNNING'),
                   SimpleNamespace(node_name='FollowPath', previous_status='IDLE', current_status='RUNNING'),
                   SimpleNamespace(node_name='ClearGlobalCostmap-Context', previous_status='IDLE', current_status='RUNNING')]
        metrics.observe_behavior_changes(changes)
        self.assertEqual(metrics.recovery_behavior_count, 2)
        metrics.reset()
        self.assertEqual(metrics.near_miss_count, 0)

    def test_new_metrics_survive_ledger_round_trip(self):
        with tempfile.TemporaryDirectory() as temporary:
            ledger = TrialLedger(Path(temporary) / 'trial.sqlite3')
            ledger.append(TrialRecord('A_baseline', 'narrow_aisle', True, 10., 4., 0, 0,
                                      seed=9001, minimum_clearance_meters=0.12,
                                      near_miss_count=3, replan_count=7,
                                      recovery_behavior_count=1))
            self.assertEqual(ledger.samples('A_baseline', 'narrow_aisle', 'near_miss_count'),
                             [(9001, 3.0)])
            self.assertEqual(ledger.samples('A_baseline', 'narrow_aisle', 'minimum_clearance_meters'),
                             [(9001, 0.12)])


if __name__ == '__main__':
    unittest.main()
