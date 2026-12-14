import unittest
from photo_rarity_category_preview import category,languages,quota,fill,exceptional_eligible,exceptional_percentile_eligible,remarkable_eligible,ELIGIBLE,MIN_CATEGORY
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
    def test_actual_snapshot_counts_not_historical_estimate(self):
        self.assertEqual(languages(20,["frwiki","enwiki","cebwiki"],exact=True),(2,2,"snapshot_verified"))
        self.assertEqual(languages(0,["frwiki","enwiki"],exact=True),(2,2,"snapshot_verified"))
        self.assertEqual(languages(7,[],exact=True),(0,0,"snapshot_verified"))
        self.assertEqual(languages(7,None,exact=True),(5,7,"unverified_lower_bound"))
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
    def test_whole_group_small_overshoot(self):
        rows=[row(str(i),score=4 if i<11 else 3) for i in range(20)]
        current={r["id"]:"remarquable" for r in rows}
        added,report=fill(rows,current,10,"exceptionnelle",exceptional_eligible,whole_score_groups=True)
        self.assertEqual(len(added),11)
        self.assertEqual(report["boundary_decision"],"include_whole_group")
    def test_whole_group_strict_twenty_percent(self):
        rows=[row(str(i),score=4 if i<8 else 3) for i in range(12)]
        current={r["id"]:"remarquable" for r in rows}
        added,report=fill(rows,current,10,"exceptionnelle",exceptional_eligible,whole_score_groups=True)
        self.assertEqual(len(added),8)
        self.assertEqual(report["boundary_decision"],"stop_before_group")
        self.assertEqual(report["shortfall"],2)
    def test_existing_counts_in_overshoot(self):
        rows=[row("old"+str(i),score=5) for i in range(8)]+[row("tie"+str(i),score=3) for i in range(4)]
        current={r["id"]:"exceptionnelle" if r["id"].startswith("old") else "remarquable" for r in rows}
        added,report=fill(rows,current,10,"exceptionnelle",exceptional_eligible,whole_score_groups=True)
        self.assertEqual(len(added),0)
        self.assertEqual(report["potential_overshoot"],2)
    def test_explicit_category_policy(self):
        self.assertEqual(MIN_CATEGORY,40)
        self.assertIn("lac",ELIGIBLE)
        self.assertNotIn("source",ELIGIBLE)
        self.assertNotIn("lavoir",ELIGIBLE)
    def test_player_feedback_floors(self):
        self.assertFalse(exceptional_percentile_eligible(row("x",2.999)))
        self.assertTrue(exceptional_percentile_eligible(row("x",3.0)))
        self.assertFalse(remarkable_eligible(row("x",0.999)))
        self.assertTrue(remarkable_eligible(row("x",1.0)))
    def test_excluded_public_spaces(self):
        self.assertNotIn("place",ELIGIBLE)
        for name in ("Square Sainte-Odile","Cours Cambronne","Place de la République","Le Square Montholon"):
            self.assertFalse(exceptional_percentile_eligible({**row("x",4.0),"name":name}))
        self.assertFalse(exceptional_percentile_eligible({**row("x",4.0),"category":"place"}))
        self.assertTrue(exceptional_percentile_eligible({**row("x",4.0),"name":"Lac des Aigles"}))
    def test_floor_no_backfill_below_minimum(self):
        rows=[row("old",0),row("eligible",3),row("low",2.9)]
        current={"old":"exceptionnelle","eligible":"remarquable","low":"remarquable"}
        added,report=fill(rows,current,3,"exceptionnelle",exceptional_percentile_eligible,whole_score_groups=True)
        self.assertEqual([r["id"] for r in added],["eligible"])
        self.assertEqual(report["shortfall"],1)
        self.assertEqual(current["old"],"exceptionnelle")
if __name__=="__main__":unittest.main()
