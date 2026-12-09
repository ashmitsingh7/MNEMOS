"""Guard the compact warehouse carrier's visual and sensor alignment."""
from pathlib import Path
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
SDF = ROOT / 'src/mnemos_simulation/worlds/mnemos_robot.sdf'
URDF = ROOT / 'src/mnemos_robot_description/urdf/mnemos.urdf'


class AMRVisualTests(unittest.TestCase):
    def test_visual_parts_match_between_gazebo_and_rviz(self):
        sim = ET.parse(SDF).getroot().find('model/link')
        display = ET.parse(URDF).getroot().find("link[@name='base_link']")
        names = {'lower_chassis', 'upper_shell', 'left_status_strip',
                 'right_status_strip', 'front_marker', 'lidar_puck',
                 'camera_housing', 'camera_lens'}
        self.assertTrue(names <= {v.get('name') for v in sim.findall('visual')})
        self.assertTrue(names <= {v.get('name') for v in display.findall('visual')})
        for name in names:
            sim_pose = sim.find(f"visual[@name='{name}']/pose").text.split()[:3]
            rviz_pose = display.find(f"visual[@name='{name}']/origin").get('xyz').split()
            self.assertEqual([float(x) for x in sim_pose], [float(x) for x in rviz_pose])

    def test_sensor_apertures_clear_and_drive_geometry_unchanged(self):
        link = ET.parse(SDF).getroot().find('model/link')
        self.assertEqual(link.find("collision[@name='body_collision']/geometry/box/size").text,
                         '0.54 0.42 0.12')
        self.assertEqual(link.find("sensor[@name='lidar']/pose").text.split()[:3],
                         ['0.18', '0', '0.25'])
        self.assertEqual(link.find("sensor[@name='rgbd_camera']/pose").text.split()[:3],
                         ['0.19', '0', '0.31'])
        lens = link.find("visual[@name='camera_lens']")
        self.assertLess(float(lens.find('pose').text.split()[0]) +
                        float(lens.find('geometry/cylinder/length').text) / 2, 0.19)
        puck = link.find("visual[@name='lidar_puck']")
        self.assertLess(float(puck.find('pose').text.split()[2]) +
                        float(puck.find('geometry/cylinder/length').text) / 2, 0.25)


if __name__ == '__main__':
    unittest.main()
