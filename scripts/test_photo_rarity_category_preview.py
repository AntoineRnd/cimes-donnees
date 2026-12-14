import unittest
from photo_rarity_category_preview import category,languages,quota,fill,exceptional_eligible,remarkable_eligible
def row(i,score=3,**kw):
    return {"id":i,"score":score,"languages_used":5,"photo":False,"category":"lac","generic":False,"protected_summit":False,"unnamed":False,"heritage_gate":False,"frwiki":None,**kw}
class CategoryPreviewTests(unittest.TestCase):
    def test_category_mapping(self):
        self.assertEqual(category({"c":"monument","t2":"musee"}),"musee")
        self.assertEqual(category({"c":"sommet","t2":"dune"}),"dune")
        self.assertEqual(category({"c":"fontaine","t2":"monument"}),"fontaine")
        self.assertEqual(category({"c":"chateau","t2":"manoir"}),"chateau")
    def test_language_uncertainty(self):
        self.assertEqual(languages(5,None),(3,5,"unverified_lower_bound"))
        self.assertEqual(languages(5,["frwiki","cebwiki","warwiki"]),(3,5,"observed_exclusion"))
        self.assertEqual(languages(0,None),(0,0,"zero_stored"))
        self.assertEqual(languages(1,None),(0,1,"unverified_lower_bound"))
    def test_ceil_minimum(self):
        self.assertEqual(quota(1000,25),25)
        self.assertEqual(quota(1001,25),26)
        self.assertEqual(quota(1000,275),275)
    def test_fill_preserves_existing(self):
        rows=[row("old",1),row("higher",4),row("lower",3)]
        current={"old":"exceptionnelle","higher":"remarquable","lower":"classique"}
        added,report=fill(rows,current,2,"exceptionnelle",exceptional_eligible)
        self.assertEqual([x["id"] for x in added],["higher"])
        self.assertEqual(current["old"],"exceptionnelle")
        self.assertEqual(report["cutoff_score"],4)
    def test_tie_report(self):
        rows=[row(str(i)) for i in range(10)]
        current={r["id"]:"remarquable" for r in rows}
        added,report=fill(rows,current,2,"exceptionnelle",exceptional_eligible)
        self.assertEqual(len(added),2)
        self.assertEqual(report["extra_if_inclusive_tuple"],8)
    def test_protection(self):
        r=row("x")
        for patch in ({"category":"lavoir"},{"protected_summit":True},{"generic":True},{"heritage_gate":True,"frwiki":False}):
            self.assertFalse(exceptional_eligible({**r,**patch}))
        self.assertFalse(remarkable_eligible({**r,"protected_summit":True}))
        self.assertFalse(remarkable_eligible({**r,"unnamed":True}))
if __name__=="__main__":unittest.main()
