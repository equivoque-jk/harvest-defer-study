"""Synthetic-only unit checks, runnable via unittest discovery in experiment_g2c."""
import itertools
import math
import unittest
from statistics import mean

import numpy as np

from measures import analyze, rank_mass, TAUS, QS


def case(b, y, seed=1, width=32, layout="compact", s=None):
    if s is None:
        s = [0] * len(b)
    return [
        dict(pair_id=f"{width}_{seed}_{layout}", event_id=str(i),
             seed=seed, instance=f"{width}_{seed}", width=width, layout=layout,
             step=i+12, ordinal=i+2, fold=-1, b=sc, Y=val, repeat=0, s=ss,
             J=tuple(int(sc > float(t) + 1e-12) for t in TAUS))
        for i, (sc, val, ss) in enumerate(zip(b, y, s, strict=True))]


def enumerate_expectation(rows, pool, target, score=None):
    """Exhaustively score all admissible subsets for each integer budget."""
    def exact(k):
        groups = list(itertools.combinations(pool, k))
        if score is not None:
            value = [sum(score(rows[j]) for j in group) for group in groups]
            groups = [g for g, v in zip(groups, value) if v == max(value)]
        return mean(-sum(rows[j]["Y"] for j in g) / len(rows) for g in groups)
    mix = target - math.floor(target)
    return (1-mix)*exact(math.floor(target)) + mix*exact(math.ceil(target))


class TestMeasures(unittest.TestCase):
    def test_plan_example(self):
        t = analyze(case([1.2, .2, -.4, 0], [-3, 2, 1, 0]))["threshold"]
        self.assertEqual([r["A_choices"] for r in t], [2, 1, 1, 1, 0, 0])
        self.assertEqual(t[0]["delta_BC"], .25)
        self.assertEqual(t[2]["delta_BC"], .75)
        self.assertEqual(t[2]["U"], 0.)
        self.assertEqual(t[2]["M"], 0.)
        self.assertEqual(t[2]["T"], .125)
        self.assertEqual(t[2]["frequency"], -.125)
        self.assertEqual(t[2]["allocation"], 0.)
        self.assertEqual(t[2]["selection"], .625)
        self.assertEqual(t[2]["first_identical_tau"], "0.25")
        self.assertEqual(t[2]["vs_zero"], .5)
        self.assertIsNone(t[-1]["per_protection"])
        self.assertEqual(t[-1]["delta_BC"], 0.)

    def test_enumerate_unequal_sizes(self):
        blocks = [case([1., .5, 1., -.2, .2], [-4, 2, 5, -2, -1], seed=1),
                  case([2.2, .6, -.9], [2, 5, -2], seed=2),
                  case([-.2, -.1], [-5, 6], seed=3)]
        result = analyze(list(itertools.chain(*blocks)))
        for j, row in enumerate(result["threshold"]):
            m, t, oracle = [], [], []
            for group in blocks:
                pool = list(range(len(group)))
                eligible = [i for i in pool if group[i]["J"][0]]
                k = sum(r["J"][j] for r in group)
                m.append(enumerate_expectation(group, pool, k))
                t.append(enumerate_expectation(group, eligible, k))
                oracle.append(enumerate_expectation(group, pool, k, lambda r: -r["Y"]))
            self.assertAlmostEqual(row["M"], mean(m))
            self.assertAlmostEqual(row["T"], mean(t))
            self.assertAlmostEqual(row["oracle"], mean(oracle))
            keep = row["p"]/row["p0"]
            # Uniform thinning, enumerate all 2^h subsets independently.
            expectations = []
            for group in blocks:
                available = [r for r in group if r["J"][0]]
                total = 0.
                for mask in itertools.product((0, 1), repeat=len(available)):
                    prob = keep**sum(mask) * (1-keep)**(len(mask)-sum(mask))
                    total -= prob*sum(v*r["Y"] for v,r in zip(mask, available))/len(group)
                expectations.append(total)
            self.assertAlmostEqual(row["V"], mean(expectations))
        for q, row in zip(QS, result["rank"]):
            for key, score in (("random", None), ("oracle", lambda r: -r["Y"]),
                               ("delta_BC", lambda r: r["b"])):
                exact = mean(enumerate_expectation(g, range(len(g)), q*len(g), score) for g in blocks)
                self.assertAlmostEqual(exact, row[key])

    def test_different_allocation(self):
        # Two conditions with two original protections. Drop all only in the second.
        rows = case([1., 1.], [-3,-3]) + case([.1,.1], [3,3], seed=2)
        row = analyze(rows)["threshold"][2]
        self.assertEqual(row["V"], 0.)
        self.assertEqual(row["T"], 1.5)
        self.assertEqual(row["allocation"], 1.5)
        self.assertEqual(row["selection"], 0.)
        self.assertEqual(row["selection_evaluable"], 0)
        self.assertEqual(row["dropped_conditions"], 1)
        self.assertEqual(row["retained_conditions"], 1)

    def test_tied_fractional_budget(self):
        for target, expected in ((.5, [.25,.25,0.]), (2.5, [1.,1.,.5])):
            np.testing.assert_allclose(rank_mass([1.,1.,.2], target), expected)

    def test_no_protection(self):
        for r in analyze(case([0., -1., 1e-12], [-3,-4,3]))["threshold"]:
            self.assertIsNone(r["keep"])
            self.assertEqual(r["no_original_conditions"], 1)
            self.assertEqual(r["V"], 0.)
            self.assertEqual(r["partial_conditions"], 0)

    def test_boundary_and_switches(self):
        a = [.25, .25+1e-12, .25+1.2e-12, .5]
        t = analyze(case(a, [-3,1,4,-2]))
        self.assertEqual(t["threshold"][1]["A_choices"], 2)
        self.assertEqual(t["threshold"][2]["A_choices"], 0)
        self.assertEqual(t["bands"][0]["removed_n"], 2)
        self.assertEqual(t["bands"][0]["restored_BC"], .25)
        self.assertEqual(t["bands"][0]["foregone_A"], .75)

    def test_simple_baseline(self):
        a = analyze(case([.1,-1.,0.], [3,-6,-2], s=[-1,0,1]))
        self.assertEqual(a["baselines"][2]["delta_BC"], 1.)
        self.assertEqual([r["s_delta_BC"] for r in a["s_details"]], [-1.,2.,0.])

    def test_bad_input(self):
        rows = case([1.,0.], [1,-2])
        for problem in [rows + rows, [dict(rows[0], J=(0,)*6)], [dict(rows[0], b=np.nan)], []]:
            with self.assertRaises(ValueError):
                analyze(problem)

    def test_synthetic_bootstrap(self):
        # Exactly one active circuit, both its layouts selected and moved together.
        rows = []
        for width, seed, layout in itertools.product((32,40), range(20), ("compact","spaced")):
            score = 1. if width == 32 and seed == 0 else -1.
            y = -1 if layout == "compact" else -3
            rows += case([score], [y], seed=seed, width=width, layout=layout)
        out = analyze(rows[::-1], boot=True)
        observed = out["threshold"][0]
        draws = np.random.default_rng(161216).integers(0, 20, (10000, 2, 20))
        n = (draws[:,0] == 0).sum(axis=1)
        self.assertEqual(observed["per_protection_valid"], int((n>0).sum()))
        self.assertAlmostEqual(observed["per_protection_lo"], 2.)
        self.assertAlmostEqual(observed["delta_BC_hi"], np.percentile(2*n/40, 97.5))
        self.assertEqual(out["threshold"][-1]["per_protection_valid"], 0)
        self.assertIsNone(out["threshold"][-1]["per_protection_hi"])
        self.assertEqual(len(out["leave_one"]), 40*6)
        self.assertEqual(out["draws"][0]["draws_sha256"],
                         "118ee472e926b64e75f5815897522880f28dcf780bfc8312f2c2a5b1182d50c6")


if __name__ == "__main__":
    unittest.main()
