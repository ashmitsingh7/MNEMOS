"""Asset resolution and navigation fixture checks for the Harmonic warehouse port."""
from pathlib import Path
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import json
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from prepare_scenario_world import create_world


class AWSWarehouseTests(unittest.TestCase):
    def test_world_has_local_resources_and_contact_observability(self):
        assets = ROOT / 'src/mnemos_simulation'
        tree = ET.parse(assets / 'worlds/aws_warehouse.sdf')
        self.assertEqual(tree.find('world').get('name'), 'mnemos_aws_warehouse')
        self.assertFalse(tree.findall('.//include'))
        self.assertIsNotNone(tree.find("world/model[@name='ground']"))
        self.assertGreaterEqual(len(tree.findall('world/model')), 20)
        for uri in tree.findall('.//uri'):
            self.assertTrue(uri.text.startswith('model://'))
            self.assertTrue((assets / 'models' / uri.text.removeprefix('model://')).is_file())
        for model in tree.findall('world/model'):
            self.assertEqual(model.findtext('static'), 'true')
            for link in model.findall('link'):
                collisions = {c.get('name') for c in link.findall('collision')}
                observed = {s.findtext('contact/collision') for s in link.findall('sensor')}
                self.assertLessEqual(collisions, observed)

    def test_texture_references_resolve(self):
        for mesh in (ROOT / 'src/mnemos_simulation/models').glob('*/meshes/*_visual.DAE'):
            for image in ET.parse(mesh).findall('.//{*}library_images/{*}image/{*}init_from'):
                self.assertTrue((mesh.parent / image.text).is_file(), str(mesh))

    def test_goal_and_start_have_map_clearance(self):
        grid = Image.open(ROOT / 'src/mnemos_simulation/maps/aws_warehouse.png').convert('L')
        goal = json.loads((ROOT / 'experiments/fixtures/aws_warehouse/goal.json').read_text())
        for x,y in [(0,0),(goal['x'],goal['y'])]:
            col, row = int((x+7)/.05), grid.height-1-int((y+10.5)/.05)
            for dx in range(-7,8):
                for dy in range(-7,8):
                    self.assertGreater(grid.getpixel((col+dx,row+dy)), 220)

    def test_scenario_generation_and_traffic_guard(self):
        with tempfile.TemporaryDirectory() as directory:
            p = Path(directory) / 'world.sdf'
            create_world('familiar_clear',0,4,p,'aws_warehouse')
            self.assertEqual(ET.parse(p).find('world').get('name'), 'mnemos_aws_warehouse')
            with self.assertRaises(ValueError):
                create_world('repeated_traffic',0,4,p,'aws_warehouse')
