"""Deterministic warehouse traffic fixtures and simulated motion schedule."""
import importlib.util
from pathlib import Path
import tempfile
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('traffic_world', ROOT / 'scripts/prepare_scenario_world.py')
worlds = importlib.util.module_from_spec(spec)
spec.loader.exec_module(worlds)
spec = importlib.util.spec_from_file_location('traffic_driver', ROOT / 'scripts/drive_warehouse_traffic.py')
driver = importlib.util.module_from_spec(spec)
try:
    spec.loader.exec_module(driver)
except ModuleNotFoundError:
    driver = None
spec = importlib.util.spec_from_file_location('traffic_study', ROOT / 'scripts/traffic_study.py')
study = importlib.util.module_from_spec(spec)
spec.loader.exec_module(study)


class WarehouseTraffic(unittest.TestCase):
    def test_traffic_worlds_are_repeatable_and_keep_contact_sensing(self):
        with tempfile.TemporaryDirectory() as directory:
            for scenario in worlds.TRAFFIC_SCENARIOS:
                first = worlds.create_world(scenario, 3.2, .1, Path(directory) / 'first.sdf')
                second = worlds.create_world(scenario, 3.2, .1, Path(directory) / 'second.sdf')
                self.assertEqual(first.read_bytes(), second.read_bytes())
                model = ET.parse(first).find("world/model[@name='traffic_cart']")
                self.assertIsNotNone(model.find('link/collision'))
                self.assertEqual(model.findtext('link/sensor/contact/topic'), '/mnemos/contact')
                self.assertIsNone(ET.parse(first).find("world/model[@name='moving_traffic_box']"))
            with self.assertRaisesRegex(ValueError, 'warehouse'):
                worlds.create_world('moving_traffic', 2., 0., Path(directory) / 'lab.sdf', 'lab')
            low = worlds.create_world('repeated_traffic', 3.2, .1,
                                      Path(directory) / 'low.sdf', cart_height=.18)
            cart = ET.parse(low).find("world/model[@name='traffic_cart']")
            self.assertEqual(cart.findtext('link/collision/geometry/box/size'), '0.48 0.38 0.180')
            self.assertEqual(cart.findtext('link/collision/pose'), '0 0 0.090 0 0 0')

    @unittest.skipUnless(driver, 'source ROS Jazzy')
    def test_reopening_and_crossing_schedule(self):
        self.assertEqual(driver.position('aisle_reopening', 6.99), 0.)
        self.assertEqual(driver.position('aisle_reopening', 7.), .9)
        self.assertEqual(driver.position('moving_traffic', 0.), -.9)
        self.assertEqual(driver.position('moving_traffic', 3.), .9)
        self.assertEqual(driver.position('moving_traffic', 6.), .9)
        self.assertAlmostEqual(driver.position('repeated_traffic', 0., .6, 1.5, 3), -.9)
        self.assertAlmostEqual(driver.position('repeated_traffic', 3., .6, 1.5, 3), .9)
        self.assertAlmostEqual(driver.position('repeated_traffic', 7.5, .6, 1.5, 3), -.9)
        self.assertAlmostEqual(driver.position('repeated_traffic', 12., .6, 1.5, 3), .9)
        self.assertAlmostEqual(driver.segment_clearance((1.6, 0), -.5, .5), 0)
        self.assertAlmostEqual(driver.segment_clearance((2.6, 0), -.5, .5), 1)
        self.assertTrue(driver.crossing_allowed(0., .25, .35))
        self.assertFalse(driver.crossing_allowed(.6, .25, .7))
        self.assertFalse(driver.crossing_allowed(1.2, .25, .7))
        self.assertTrue(driver.crossing_allowed(2.4, .25, .7))

    def test_study_trace_counts_crossings_and_near_misses(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'trace.jsonl'
            import json
            points = [dict(x=1.6, y=y, robot=[1.6 + distance, y], yielding=False)
                      for y, distance in [(-.9, 1.2), (.9, .79), (-.9, .77), (.9, 1.2)]]
            points[1]['monitor_action'] = 1
            points[1]['robot_speed_mps'] = .1
            points[2]['monitor_action'] = 1
            points[2]['robot_speed_mps'] = 0
            path.write_text(''.join(json.dumps(point) + '\n' for point in points))
            metrics = study.trace_metrics(path)
            self.assertEqual(metrics['endpoint_sign_changes'], 3)
            self.assertEqual(metrics['near_miss_events'], 1)
            self.assertAlmostEqual(metrics['min_center_distance_m'], .77)
            self.assertEqual(metrics['monitor_stop_events'], 1)
            self.assertIsNotNone(metrics['max_observed_stop_distance_m'])
