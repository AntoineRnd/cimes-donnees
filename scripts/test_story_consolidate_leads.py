import unittest
from story_consolidate_leads import draft,protection
class ConsolidateTests(unittest.TestCase):
    def test_explicit_facts(self):
        text,facts=draft({"century":"XVIIe siècle","secondary":"XIXe siècle","protection":"1920/03/04 : inscrit MH"})
        self.assertEqual(len(facts),3)
        self.assertIn("XVIIe siècle",text)
        self.assertIn("1920",text)
    def test_uncertain_material_not_invented(self):
        self.assertEqual(draft({"date":"1700-1750","century":"XVIIe ; XVIIIe siècle"}),(None,{}))
        self.assertIsNone(protection("1920/02/30 : classé MH"))
        self.assertIsNone(protection("1920/03/04 : inscrit MH ; 1999/01/01 : classé MH"))
    def test_date_no_construction_assumption(self):
        text,facts=draft({"date":"1700"})
        self.assertEqual(facts,{"documented_date":1700})
        self.assertNotIn("construction",text)
if __name__=="__main__":unittest.main()
