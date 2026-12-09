from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src/mnemos_evaluation'))
from mnemos_evaluation.paired_statistics import paired_comparison


class PairedStatisticsTests(unittest.TestCase):
    def test_exact_signed_rank_and_bootstrap_reproducible(self):
        left=[0.,0.,0.]
        right=[1.,2.,3.]
        a=paired_comparison(left,right,seed=7,bootstrap_iterations=1000)
        b=paired_comparison(left,right,seed=7,bootstrap_iterations=1000)
        self.assertEqual(a,b)
        self.assertEqual(a['wilcoxon_signed_rank_two_sided_exact_p'],0.25)
        self.assertEqual(a['rank_biserial_effect_size'],1.0)
        self.assertEqual(a['mean_difference_D_minus_A'],2.0)
        self.assertLessEqual(a['bootstrap_mean_difference_95pct_CI'][0],2.0)
        self.assertGreaterEqual(a['bootstrap_mean_difference_95pct_CI'][1],2.0)

    def test_ties_zeros_and_negative_effect(self):
        a=paired_comparison([0,0,2],[0,0,0],seed=1,bootstrap_iterations=100)
        self.assertEqual(a['nonzero_pair_count'],1)
        self.assertEqual(a['wilcoxon_signed_rank_two_sided_exact_p'],1.0)
        self.assertEqual(a['rank_biserial_effect_size'],-1.0)
        b=paired_comparison([2,2],[2,2],seed=1,bootstrap_iterations=100)
        self.assertEqual(b['bootstrap_mean_difference_95pct_CI'],[0,0])
        self.assertEqual(b['wilcoxon_signed_rank_two_sided_exact_p'],1.0)

    def test_unmatched_or_invalid_rejected(self):
        with self.assertRaises(ValueError):paired_comparison([1],[1,2],seed=1)
        with self.assertRaises(ValueError):paired_comparison([float('nan')],[1],seed=1)


if __name__=='__main__':unittest.main()
