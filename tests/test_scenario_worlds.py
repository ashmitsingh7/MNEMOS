from pathlib import Path
import importlib.util
import tempfile
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    'prepare_scenario_world', ROOT / 'scripts/prepare_scenario_world.py')
scenarios = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(scenarios)


class TestScenarioWorlds(unittest.TestCase):
    def test_scenarios_are_generated_without_mutating_base_world(self):
        source = ROOT / 'src/mnemos_simulation/worlds/lab.sdf'
        original = source.read_bytes()
        with tempfile.TemporaryDirectory() as directory:
            for scenario in scenarios.SCENARIOS:
                path = scenarios.create_world(scenario, 2.0, 0.0, Path(directory) / f'{scenario}.sdf')
                world = ET.parse(path).getroot().find('world')
                self.assertIsNotNone(world)
                obstacles = [model for model in world.findall('model') if model.get('name', '').endswith('_box')]
                if scenario in ('temporary_blockage', 'novel_obstacle'):
                    self.assertEqual(len(obstacles), 1)
                else:
                    self.assertEqual(len(obstacles), 0)
        self.assertEqual(source.read_bytes(), original)


if __name__ == '__main__':
    unittest.main()
