import unittest
from photo_rarity_review_panels import live_score,would_promote,select_examples
def row(**kw):
    return {"id":"n1","current_rarity":"remarquable","category":"col","castle_protected":False,"summit_protected":False,"generic":False,"heritage_gate":False,"frwiki":None,"total_filtered":3.85,"base":1.5,"mh_bonus":0,"memorial_bonus":0,"nature_bonus":0,"languages_live_filtered":25,"languages_stored":27,"paris_8km":False,**kw}
class ReviewPanelTests(unittest.TestCase):
    def test_col(self):
        r=row()
        self.assertAlmostEqual(live_score(r),3.850)
        self.assertTrue(would_promote(r,.5))
        self.assertFalse(would_promote(r,.25))
    def test_protected(self):
        for k in ("castle_protected","summit_protected","generic"):
            self.assertFalse(would_promote(row(**{k:True}),.5))
        self.assertFalse(would_promote(row(heritage_gate=True,frwiki=False),.5))
        self.assertFalse(would_promote(row(current_rarity="exceptionnelle"),.5))
        self.assertFalse(would_promote(row(total_filtered=None),.5))
    def test_deterministic_sample(self):
        rows=[row(id=str(i),paris_8km=i%2==0) for i in range(50)]
        a=select_examples(rows)
        b=select_examples(list(reversed(rows)))
        self.assertEqual(len(a),20)
        self.assertEqual(a,b)
        self.assertEqual(sum(r["paris_8km"] for r in a),10)
        self.assertEqual(len(select_examples(rows[:3])),3)
if __name__=="__main__":unittest.main()
