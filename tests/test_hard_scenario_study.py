"""Pilot gate uses matched seeds and keeps failures rather than hiding them."""
from pathlib import Path
import json
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from hard_scenario_study import PILOT_SEEDS, pilot_specs, gate_scenario, initialize, verify


class PilotDesignTests(unittest.TestCase):
    def test_matrix_has_all_matched_pairs_and_stable_order(self):
        specs=pilot_specs(731)
        self.assertEqual(specs,pilot_specs(731))
        self.assertEqual(len(specs),40)
        keys={(s['scenario'],s['configuration'],s['seed']) for s in specs}
        self.assertEqual(len(keys),40)
        self.assertEqual({s['seed'] for s in specs},set(PILOT_SEEDS))

    def test_revised_pilot_records_profile_and_fresh_seeds(self):
        profile = ROOT/'experiments/fixtures/hard_scenarios/nav2_hard_pilot.yaml'
        prior = ROOT/'experiments/fixtures/hard_scenarios/scripted_prior.sqlite3'
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary)/'pilot'
            initialize(output,731,prior,9011,profile,60.)
            specs, stored_prior, meta = verify(output,731)
            self.assertEqual({s['seed'] for s in specs},set(range(9011,9016)))
            self.assertEqual(stored_prior,prior)
            self.assertEqual(meta['nav2_params_path'],str(profile))
            self.assertEqual(meta['goal_timeout_seconds'],60.)
            self.assertEqual(json.loads((output/'manifest.json').read_text()),specs)

    def test_failed_baseline_kept_with_null_scan_metric(self):
        a=[dict(seed=seed,success=seed!=9001,minimum_clearance_meters=None,
                near_miss_count=0,path_length_meters=4.,duration_seconds=20.)
           for seed in PILOT_SEEDS]
        d=[dict(row,success=True) for row in a]
        gate=gate_scenario(a,d)
        self.assertTrue(gate['keep'])
        self.assertEqual(gate['baseline_failures'],1)

    def test_clean_equal_scenario_dropped(self):
        a=[dict(seed=seed,success=True,minimum_clearance_meters=0.5,
                near_miss_count=0,path_length_meters=4.,duration_seconds=20.)
           for seed in PILOT_SEEDS]
        self.assertFalse(gate_scenario(a,[dict(row) for row in a])['keep'])
        with self.assertRaises(ValueError):gate_scenario(a[:-1],a[:-1])


if __name__=='__main__':unittest.main()
