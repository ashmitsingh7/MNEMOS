"""The scored matrix enforces 20 paired seeds in all four arms."""
from pathlib import Path
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from hard_scenario_scored import manifest,plot_paired_metrics,CONFIGS,SEEDS,METRICS


class ScoredDesignTests(unittest.TestCase):
    def test_matrix_exact_and_deterministic(self):
        protocol={'kept_scenarios':['recurring_hazard_aisle','narrow_aisle']}
        first=manifest(protocol,731)
        self.assertEqual(first,manifest(protocol,731))
        self.assertEqual(len(first),2*len(CONFIGS)*len(SEEDS))
        self.assertEqual(len({(s['scenario'],s['configuration'],s['seed']) for s in first}),len(first))
        self.assertEqual({s['seed'] for s in first},set(SEEDS))

    def test_paired_plot_renders_known_intervals(self):
        scenario='narrow_aisle'
        analysis={'mean_difference_D_minus_A':0.1,
                  'bootstrap_mean_difference_95pct_CI':[0.02,0.18]}
        summary={'primary_analyses':{scenario:{'primary_metric':'minimum_clearance_meters'}},
                 'all_paired_metrics_exploratory_except_primary':{
                     scenario:{metric:{'analysis':analysis} for metric in METRICS}}}
        with tempfile.TemporaryDirectory() as temporary:
            image=Path(temporary)/'paired.png'
            plot_paired_metrics(summary,image)
            self.assertGreater(image.stat().st_size,1000)


if __name__=='__main__':unittest.main()
