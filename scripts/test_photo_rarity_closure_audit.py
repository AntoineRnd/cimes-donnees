import unittest
from photo_rarity_closure_audit import reasons
def row(**kw):
    return {"id":"test","named":"1","category":"lac","score":"2.8","score_upper":"3.1","rarity_before":"remarquable","rarity":"remarquable","language_status":"unverified_lower_bound",**kw}
def category(**kw):
    return {"percentile_eligible":True,"category_exceptional":{"needed":10,"cutoff_score":3.0},"category_remarkable":{"needed":10,"cutoff_score":1.5},**kw}
class ClosureAuditTests(unittest.TestCase):
    def test_category_boundary(self):
        self.assertIn("exceptional_category_boundary",reasons(row(),category(),None))
        self.assertNotIn("exceptional_category_boundary",reasons(row(score="3.1",score_upper="3.3"),category(),None))
        self.assertFalse(reasons(row(),category(category_exceptional={"needed":0}),None))
    def test_witness_preserved(self):
        self.assertEqual(reasons(row(id="n1325415159",rarity_before="exceptionnelle"),category(),None),["witness"])
    def test_national_crossing(self):
        self.assertIn("national_threshold_crossing",reasons(row(score="4.1",score_upper="4.3"),category(category_exceptional={"needed":0}),None))
    def test_new_exceptional_heritage(self):
        self.assertIn("unverified_frwiki",reasons(row(rarity="exceptionnelle"),category(),{"heritage_gate":True,"frwiki":None}))
    def test_remarkable_crossing(self):
        self.assertIn("remarkable_category_boundary",reasons(row(score="1.3",score_upper="1.6",rarity_before="classique"),category(),None))
if __name__=="__main__":unittest.main()
