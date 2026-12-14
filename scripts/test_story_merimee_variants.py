import unittest
from story_merimee_variants import key,variants,expand,explicit_date
class VariantsTests(unittest.TestCase):
    def setUp(self):
        self.p={"n":"Église St-Martin","c":"eglise","lat":45.0,"lon":4.0}
        self.r={"ref":"PA00123456","title":"Église paroissiale","other":"","deno":"église","coords":"45.0001,4","vocable":"Saint-Martin","history":"x"*100,"century":"XVIIe siècle","date":"","updated":"2026-12-10"}
    def test_vocable_and_abbreviation(self):
        self.assertIn(key(self.p["n"]),variants(self.r))
        m,_=expand({"n1":self.p},{"n1"},[self.r],[])
        self.assertEqual(m["n1"]["match_rule"],"religious_vocable")
    def test_protect_baseline_and_ambiguity(self):
        self.assertFalse(expand({"n1":self.p},{"n1"},[self.r],[{"id":"other","reference":self.r["ref"]}])[0])
        self.assertFalse(expand({"n1":self.p,"n2":dict(self.p)},{"n1"},[self.r],[])[0])
        self.assertFalse(expand({"n1":self.p},{"n1"},[{**self.r,"coords":"45.001,4"}],[])[0])
    def test_explicit_alias_only(self):
        v=variants({**self.r,"other":"Chapelle Saint-Jean ; Église Saint-Martin","vocable":""})
        self.assertIn("eglise saint martin",v)
        self.assertNotIn("saint martin",v)
        self.assertIsNone(explicit_date("1700-1750"))
        self.assertEqual(explicit_date("1700"),1700)
if __name__=="__main__":unittest.main()
