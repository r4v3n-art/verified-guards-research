import unittest
from collections import Counter

from analysis.compute_stats import collision, mcnemar, paired, summarize, wilson
from analysis.generate_tables import render

class StatisticsTests(unittest.TestCase):
    def test_wilson(self):
        a,b=wilson(5,10)
        self.assertAlmostEqual(a,0.23659309)
        self.assertAlmostEqual(b,0.76340691)
        self.assertAlmostEqual(wilson(0,10)[0],0)
        self.assertIsNone(wilson(0,0))

    def test_pairing_and_exact_tail(self):
        self.assertEqual(mcnemar(0,6),0.03125)
        self.assertEqual(mcnemar(2,5),0.453125)
        self.assertEqual(mcnemar(0,0),1)
        p=paired({"same":True,"loss":True,"gain":False,"l":True},{"same":True,"loss":False,"gain":True,"r":False})
        self.assertEqual((p["both"],p["a_only"],p["b_only"],p["neither"]), (1,1,1,0))
        self.assertEqual((p["only_in_a"],p["only_in_b"],p["delta_b_minus_a"]), (1,1,0))
        self.assertIsNone(paired({"a": True},{"b": False})["mcnemar_exact"])

    def test_collision(self):
        self.assertEqual(collision(Counter(a=3,b=1),Counter(a=1,b=1)),.5)
        self.assertIsNone(collision(Counter(a=4),Counter()))
        self.assertEqual(collision(Counter(a=1),Counter(b=1)),0)

    def test_summary_seed_scope(self):
        rows=[]
        for arm in ("soft_continue","guarded_continue"):
            for seed in (1,2):
                for step in (1,2):
                    blocked=arm.startswith("guarded") and step==2
                    rows.append(dict(suite="polyglot",arm=arm,seed=seed,task_id="x",step=step,
                                     trial_complete=step==2,verifier_passed=False,
                                     proposal_hash="same",is_repeat=step==2,guard_blocked=blocked,
                                     verifier_called=not blocked,prompt_tokens=10,completion_tokens=2,
                                     trial_elapsed_ms=step*10))
        d=summarize(rows)
        self.assertEqual(len(d["comparisons"]),2)
        self.assertEqual(len(d["seed_discordance"]),2)
        self.assertEqual({x["g"] for x in d["cross_collision"]},{1.0})
        self.assertEqual(d["arms"][0]["verifier_calls_saved"],1)
        self.assertEqual(d["arms"][0]["total_tokens"],24)
        self.assertIn("Exact p",render(dict(d,dry_run=False)))
        with self.assertRaises(ValueError):
            summarize(rows+rows)
