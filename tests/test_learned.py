"""Öğrenen etki sıralaması (Faz 9): model, birlikte değişim ve sızıntısız değerlendirme."""

import unittest

import networkx as nx

from backend.app.impact.accuracy import Predictor
from backend.app.impact.learned import (
    FEATURES,
    CoChange,
    FeatureBuilder,
    Model,
    _solve,
    evaluate_learned,
    rank_cochange,
    train,
)


def files_graph(*files: str) -> nx.DiGraph:
    g = nx.DiGraph()
    for f in files:
        g.add_node(f, node_type="file")
    return g


def commit(i: int, *files: str) -> dict:
    return {"sha": f"{i:040x}", "parent": f"{i + 1000:040x}", "time": 1000 + i, "subject": "",
            "files": list(files)}


class ModelTests(unittest.TestCase):
    def test_solve(self):
        x = _solve([[4.0, 1.0], [1.0, 3.0]], [1.0, 2.0])
        self.assertAlmostEqual(x[0], 1 / 11, places=9)
        self.assertAlmostEqual(x[1], 7 / 11, places=9)

    def test_learns_informative_feature(self):
        samples = [([float(i % 2), (i * 7 % 5) / 5], i % 2) for i in range(200)]
        samples += [([1.0, 0.3], 0), ([0.0, 0.6], 1)]  # ayrılabilir olmasın
        model = train(samples)
        self.assertGreater(model.weights[1], 1.0)
        self.assertGreater(model.score([1.0, 0.5]), 0.8)
        self.assertLess(model.score([0.0, 0.5]), 0.2)
        again = Model.from_dict(model.to_dict())
        self.assertAlmostEqual(again.score([1.0, 0.5]), model.score([1.0, 0.5]))

    def test_separable_data_stays_bounded(self):
        # Tam ayrılabilir, ölçekleri çok farklı özellikler: sönümsüz Newton burada ıraksıyordu
        samples = [([float(i % 2), 1000.0 * (i % 2), 0.0], i % 2) for i in range(300)]
        samples += [([0.0, 0.0, 1.0], 0)] * 5
        model = train(samples)
        self.assertTrue(all(abs(w) < 50 for w in model.weights))
        self.assertGreater(model.score([1.0, 1000.0, 0.0]), 0.9)


class CoChangeTests(unittest.TestCase):
    def test_counts_pairs_and_skips_large_commits(self):
        history = CoChange(max_files=3)
        history.add(["a", "b"])
        history.add(["a", "b", "c"])
        history.add(["a", "b", "c", "d"])  # toplu düzenleme: sayılmaz
        self.assertEqual(history.count["a"], 2)
        self.assertEqual(history.partners("a")["b"], 2)
        self.assertEqual(history.partners("a")["c"], 1)
        self.assertNotIn("d", history.count)
        self.assertEqual([f for f, _ in rank_cochange(history, "a", {"a", "b", "c"})], ["b", "c"])

    def test_features(self):
        g = files_graph("x/a.py", "x/b.py", "y/c.js")
        g.add_edge("x/b.py", "x/a.py", relation_type="imports_file")
        history = CoChange()
        history.add(["x/a.py", "y/c.js"])
        rows = dict(FeatureBuilder(Predictor(g)).rows("x/a.py", history))
        b = dict(zip(FEATURES, rows["x/b.py"], strict=True))
        c = dict(zip(FEATURES, rows["y/c.js"], strict=True))
        self.assertGreater(b["reach"], 0)
        self.assertEqual(b["same_dir"], 1.0)
        self.assertEqual(b["co_conf"], 0.0)
        self.assertEqual(c["co_conf"], 1.0)
        self.assertEqual(c["same_ext"], 0.0)
        self.assertEqual(c["seed_history"], 1.0)


class EvaluateLearnedTests(unittest.TestCase):
    def setUp(self):
        self.predictor = Predictor(files_graph("x/a.py", "y/b.py", "x/c.py", "x/d.py"))

    def run_eval(self, commits):
        return evaluate_learned(commits, lambda _c: self.predictor)

    def test_no_leakage_from_own_or_future_commits(self):
        # 4 x (a, b), sonra bir kez (c, d). Eğitim: ilk 2 commit; sınama: 2 x (a, b) + (c, d).
        commits = [commit(i, "x/a.py", "y/b.py") for i in range(4)] + [commit(9, "x/c.py", "x/d.py")]
        result = self.run_eval(commits)
        self.assertEqual(result["train"]["commits"], 2)
        self.assertEqual(result["test"]["queries"], 6)
        # c ve d daha önce hiç birlikte değişmedi: kendi commit'i sayılsaydı 6/6 olurdu
        self.assertAlmostEqual(result["methods"]["cochange"]["p@1"], 4 / 6, places=3)

    def test_learned_uses_history_beyond_folder(self):
        # a hep başka klasördeki b ile değişir; aynı klasördeki c, d yalnızca birbirleriyle
        commits = []
        for i in range(12):
            commits.append(commit(2 * i, "x/a.py", "y/b.py"))
            commits.append(commit(2 * i + 1, "x/c.py", "x/d.py"))
        result = self.run_eval(commits)
        methods = result["methods"]
        self.assertEqual(methods["learned"]["p@1"], 1.0)
        self.assertLess(methods["folder"]["p@1"], 1.0)
        self.assertGreater(result["coefficients"]["co_conf"], 0)
        self.assertIn("learned_static", methods)


if __name__ == "__main__":
    unittest.main()
