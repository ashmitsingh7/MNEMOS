import math
from pathlib import Path
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from warehouse_study import SEEDS, manifest, status, trial_matrix, write_manifest


class WarehouseStudyTests(unittest.TestCase):
    def test_warehouse_map_matches_static_boxes(self):
        import yaml
        from PIL import Image
        sim = ROOT / 'src/mnemos_simulation'
        document = ET.parse(sim / 'worlds/warehouse.sdf')
        meta = yaml.safe_load((sim / 'maps/warehouse.yaml').read_text())
        with Image.open(sim / 'maps' / meta['image']) as image:
            def cell(x, y):
                col = math.floor((x - meta['origin'][0]) / meta['resolution'])
                row = math.floor((y - meta['origin'][1]) / meta['resolution'])
                return image.getpixel((col, image.height - 1 - row))
            for model in document.findall('world/model'):
                if model.get('name') == 'ground':
                    continue
                x, y, *_ = map(float, model.findtext('pose').split())
                self.assertEqual(cell(x, y), 0, model.get('name'))
            for point in ((0, 0), (1.6, 0.05), (3.2, 0.1)):
                self.assertEqual(cell(*point), 254)
            self.assertEqual(cell(-7.4, -5.4), 205)

    def test_nav2_encloses_amr_body_and_wheels(self):
        import yaml
        sim = ET.parse(ROOT / 'src/mnemos_simulation/worlds/mnemos_robot.sdf')
        urdf = ET.parse(ROOT / 'src/mnemos_robot_description/urdf/mnemos.urdf')
        size = sim.findtext(".//collision[@name='body_collision']/geometry/box/size")
        self.assertEqual(size, urdf.find(".//link[@name='base_link']/collision/geometry/box").get('size'))
        length, width, _ = map(float, size.split())
        params = yaml.safe_load((ROOT / 'src/mnemos_bringup/config/nav2_params.yaml').read_text())
        for costmap in ('global_costmap', 'local_costmap'):
            radius = params[costmap][costmap]['ros__parameters']['robot_radius']
            self.assertGreaterEqual(radius, max(0.25, math.hypot(length, width)/2))

    def test_progress_distinguishes_manifest_from_outcomes(self):
        with tempfile.TemporaryDirectory() as folder:
            study = Path(folder)
            specs = trial_matrix(SEEDS)
            write_manifest(specs, study / 'manifest.csv')
            self.assertEqual(status(study)['remaining'], 320)
            write_manifest([specs[0], *specs[:-1]], study / 'manifest.csv')
            with self.assertRaisesRegex(ValueError, 'duplicated'):
                manifest(study)
