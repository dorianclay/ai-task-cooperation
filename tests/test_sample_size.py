"""Sample-size planning: distribution quantiles against table values, and the pair counts."""
import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import sample_size as s


class Quantiles(unittest.TestCase):
    def test_t_and_chi2_match_tables(self):
        for p, df, want in [(0.975, 5, 2.5706), (0.975, 11, 2.2010), (0.975, 30, 2.0423), (0.975, 1000, 1.9623)]:
            self.assertAlmostEqual(s.t_quantile(p, df), want, places=3)
        for p, df, want in [(0.2, 5, 2.3425), (0.025, 5, 0.8312), (0.975, 10, 20.4832)]:
            self.assertAlmostEqual(s.chi2_quantile(p, df), want, places=3)


class Planning(unittest.TestCase):
    def test_pairs_needed_reaches_the_target_and_rounds_to_blocks(self):
        n = s.pairs_needed(1.0, 0.5)
        self.assertEqual(n % s.BLOCK, 0)
        self.assertLessEqual(s.half_width(1.0, n), 0.5)
        self.assertGreater(s.half_width(1.0, n - s.BLOCK), 0.5)      # the block below would not do
        self.assertEqual(s.pairs_needed(0.0, 0.5), s.BLOCK)           # no spread: the minimum block
        self.assertGreater(s.pairs_needed(1.0, 0.25), s.pairs_needed(1.0, 0.5))

    def test_upper_limit_of_sd_is_larger_and_shrinks_with_n(self):
        self.assertGreater(s.sd_upper(1.0, 6), 1.0)
        self.assertLess(s.sd_upper(1.0, 48), s.sd_upper(1.0, 6))

    def test_gaps_match_by_pair_number(self):
        cells = {("m", "none", "stated", "off"): {0: 2.0, 1: 1.0, 2: 3.0},
                 ("m", "none", "done", "off"): {0: 1.0, 1: 1.0}}
        self.assertEqual(s.gaps(cells), {("m", "none", "stated-done", "off"): {0: 1.0, 1: 0.0}})


if __name__ == "__main__":
    unittest.main()
