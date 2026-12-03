"""Deterministic checks for expired episode and sensor evidence."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src/mnemos_reasoning'), str(ROOT / 'src/mnemos_memory')]
from mnemos_memory.model import Episode, EpisodeKind, ValidationStatus
from mnemos_memory.retrieval import compare
from mnemos_reasoning.advice import advise
from mnemos_reasoning.validation import validate

try:
    import rclpy
except ImportError:
    rclpy = None


def avoid_episode():
    return Episode(EpisodeKind.AVOID, 0., 0., 0., (1.,) * 24, confidence=1.,
                   created_at=100., map_session_id='default')


class EpisodeExpiry(unittest.TestCase):
    def test_identical_geometry_cannot_revive_expired_episode(self):
        episode = avoid_episode()
        at_limit = validate(episode, episode, now=110., maximum_age_seconds=10.)
        self.assertTrue(at_limit.admissible)
        expired = validate(episode, episode, now=110.001, maximum_age_seconds=10.)
        self.assertEqual(expired.status, ValidationStatus.OUTDATED)
        self.assertEqual(advise(episode, compare(episode, episode), expired).cost_bias, 0.)


@unittest.skipUnless(rclpy, 'source ROS Jazzy to exercise adviser callbacks')
class SensorExpiry(unittest.TestCase):
    def test_adviser_requires_both_live_streams_and_recovers(self):
        from nav_msgs.msg import Odometry
        from sensor_msgs.msg import LaserScan
        from mnemos_reasoning.memory_advisor import MemoryAdvisor

        with tempfile.TemporaryDirectory() as directory:
            rclpy.init(args=['--ros-args', '-p', f'database_path:={directory}/memory.db'])
            self.addCleanup(rclpy.try_shutdown)
            node = MemoryAdvisor()
            self.addCleanup(node.destroy_node)
            node.store.insert(avoid_episode())
            node.cost_publisher = Mock()
            odom = Odometry()
            odom.pose.pose.orientation.w = 1.
            scan = LaserScan(range_min=0.1, range_max=8., ranges=[1.] * 24)

            def bias():
                node._advise()
                return node.cost_publisher.publish.call_args.args[0].data

            with patch('mnemos_reasoning.validation.time', return_value=101.), \
                 patch('mnemos_reasoning.memory_advisor.monotonic') as clock:
                clock.return_value = 10.
                self.assertEqual(bias(), 0.)
                node._odom(odom)
                self.assertEqual(bias(), 0.)
                node._scan(scan)
                self.assertTrue(0. < bias() <= 0.35)
                clock.return_value = 15.
                node._odom(odom)
                self.assertEqual(bias(), 0., 'expired scan')
                node._scan(scan)
                self.assertGreater(bias(), 0.)
                clock.return_value = 20.
                node._scan(scan)
                self.assertEqual(bias(), 0., 'expired odometry')
                node._odom(odom)
                self.assertGreater(bias(), 0.)
