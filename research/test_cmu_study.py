"""Run with python research/test_cmu_study.py on Windows."""
import math
import unittest
from collections import Counter
from statistics import median, quantiles

import cmu_study as study


class StudyTests(unittest.TestCase):
    def test_granularity_and_day_boundaries(self):
        data = {("demo", s): {r: [100 * s + r + i for i in range(19)]
                              for r in range(1, 51)} for s in range(1, 9)}
        rows = list(study.features(data, 20, study.ZONES + study.transition_groups()))
        self.assertEqual(len(rows), 16)
        self.assertEqual([r[1] for r in rows], [0]*8 + [1]*4 + [2]*4)
        self.assertEqual([r[2] for r in rows[:3]], [110.5, 130.5, 210.5])
        self.assertEqual(rows[0][3], 113.5)
        self.assertEqual(len(rows[0]), 2 + 7 + 8)
        self.assertIn((11, 15), study.transition_groups())

    def test_tied_scores_do_not_separate(self):
        self.assertEqual(study.operating_point([(0, 0, 1), (0, 1, 1)], 2)[0], 0.5)
        trials = [(0, 0, 1), (0, 0, 2), (1, 0, 3), (1, 0, 4)]
        self.assertEqual(study.operating_point(trials, 2), (0, 2))
        self.assertEqual(study.errors(trials, 2, 2), Counter())
        self.assertEqual(study.errors(trials, 2, 3), Counter({(1, 0): 1}))

    def test_paired_weights(self):
        counts = Counter({(i, i): 1 for i in range(study.PEOPLE)})
        self.assertEqual(study.paired_interval(counts, counts, 2), (0, 0))
        self.assertEqual(study.paired_interval(counts, Counter(), 2), (-0.25, -0.25))

    @unittest.skipUnless(study.CSC.exists(), "Windows .NET Framework compiler required")
    def test_rich_scores_against_python(self):
        # Force overlap, different pause fractions, and signed flights.
        raw, reference = [], []
        for person in range(2):
            for w in range(9):
                phase = 0 if w < 7 else w - 6
                rows = []
                for r in range(5):
                    holds = [(10 + person + w + r + i) / 100 for i in range(10)]
                    dd = [(61 if i < w else 5 + 3*i + 2*w + r) / 100 for i in range(9)]
                    rows.append(holds + dd)
                raw.append([person, phase, *(x for row in rows for x in row)])
                expanded = [row + [row[10+i] - row[i] for i in range(9)] for row in rows]
                vector = list(map(median, zip(*expanded)))
                for lo, hi in [(0, 10), (10, 19), (19, 28)]:
                    values = [x for row in expanded for x in row[lo:hi]]
                    q = quantiles(values, method="inclusive")
                    vector.extend([median(values), q[2] - q[0]])
                vector.extend([sum(x < 0 for x in values)/45,
                               sum(x > 0.5 for row in rows for x in row[10:])/45])
                self.assertEqual(len(vector), 36)
                reference.append((person, phase, vector))
        with study.scorer() as exe:
            trials = study.score(exe, raw, rich=True)
        for phase, scores in trials.items():
            self.assertEqual(len(scores), 4)
            for a, b, linear, log in scores:
                train = [v for p, t, v in reference if p == a and t == 0]
                test = next(v for p, t, v in reference if p == b and t == phase)
                ds = []
                for x, ys in zip(test, zip(*train)):
                    if min(ys) == max(ys):
                        continue
                    center = sum(ys)/len(ys)
                    scale = sum(abs(y - center) for y in ys)/len(ys)
                    ds.append(abs(x - center)/scale)
                self.assertAlmostEqual(linear, sum(ds)/len(ds))
                self.assertAlmostEqual(log, sum(map(math.log1p, ds))/len(ds))

    @unittest.skipUnless(study.CSC.exists(), "Windows .NET Framework compiler required")
    def test_csharp_matches_independent_python(self):
        windows = [[p, 0, p + r, r*r, 7] for p in (0, 1) for r in range(1, 7)]
        windows.extend([[0, 1, 8, 14, 70], [1, 2, 2, 16, 7]])
        with study.scorer() as exe:
            trials = study.score(exe, windows)
        for phase in (1, 2):
            self.assertEqual(len(trials[phase]), 2)
            for owner, typist, linear, log in trials[phase]:
                self.assertEqual(typist, phase - 1)
                distances = []
                for col in (2, 3):
                    x = windows[phase - 3][col]
                    train = [w[col] for w in windows if w[:2] == [owner, 0]]
                    mean = sum(train) / len(train)
                    scale = sum(abs(v - mean) for v in train) / len(train)
                    distances.append(abs(x - mean) / scale)
                self.assertAlmostEqual(linear, sum(distances) / 2)
                self.assertAlmostEqual(log, sum(map(math.log1p, distances)) / 2)


if __name__ == "__main__":
    unittest.main()
