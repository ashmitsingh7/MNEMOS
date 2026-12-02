from pathlib import Path
import importlib.util
import tempfile
import unittest

from nav_msgs.msg import OccupancyGrid

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    'capture_mapping_run', ROOT / 'scripts/capture_mapping_run.py')
mapping = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mapping)


class TestMapExport(unittest.TestCase):
    def test_grid_is_written_as_nav2_pgm_and_yaml(self):
        grid = OccupancyGrid()
        grid.info.width = 2
        grid.info.height = 2
        grid.info.resolution = 0.05
        grid.info.origin.position.x = -1.0
        grid.info.origin.position.y = 0.5
        grid.info.origin.orientation.w = 1.0
        grid.data = [0, 100, -1, 50]
        with tempfile.TemporaryDirectory() as directory:
            yaml_path = Path(directory) / 'lab.yaml'
            mapping.save_grid(grid, yaml_path)
            self.assertEqual(yaml_path.read_text().splitlines()[0], 'image: lab.pgm')
            self.assertIn('origin: [-1, 0.5, 0]', yaml_path.read_text())
            self.assertIn('free_thresh: 0.196', yaml_path.read_text())
            self.assertEqual((Path(directory) / 'lab.pgm').read_text().splitlines()[3:],
                             ['205 128', '255 0'])

    def test_all_unknown_map_is_rejected(self):
        grid = OccupancyGrid()
        grid.info.width = 1
        grid.info.height = 1
        grid.info.resolution = 0.05
        grid.info.origin.orientation.w = 1.0
        grid.data = [-1]
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                mapping.save_grid(grid, Path(directory) / 'empty.yaml')


if __name__ == '__main__':
    unittest.main()
