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
            with self.assertRaisesRegex(ValueError, 'warehouse'):
                worlds.create_world('moving_traffic', 2., 0., Path(directory) / 'lab.sdf', 'lab')

    @unittest.skipUnless(driver, 'source ROS Jazzy')
    def test_reopening_and_crossing_schedule(self):
        self.assertEqual(driver.position('aisle_reopening', 6.99), 0.)
        self.assertEqual(driver.position('aisle_reopening', 7.), .9)
        self.assertEqual(driver.position('moving_traffic', 0.), -.9)
        self.assertEqual(driver.position('moving_traffic', 3.), .9)
        self.assertEqual(driver.position('moving_traffic', 6.), .9)
