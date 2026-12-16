import unittest
from photo_identity_v2 import subject_match,title_terms,evidence_rank,discover,near

class IdentityV2(unittest.TestCase):
    def setUp(self):
        self.p={"n":"Fort du Rabot","lat":45.19485,"lon":5.722594}
    def test_name(self):
        self.assertTrue(subject_match(self.p["n"],"Fort Rabot Grenoble"))
        self.assertTrue(subject_match(self.p["n"],"Fort du Rabot Grenoble 2017.jpg"))
        self.assertFalse(subject_match(self.p["n"],"Charles Rabot en Norvège"))
        self.assertFalse(subject_match("Église","Église Grenoble"))
        self.assertIn('intitle:"fort"',title_terms(self.p["n"]))
        self.assertIn('intitle:"rabot"',title_terms(self.p["n"]))
    def test_priority_requires_local(self):
        self.assertEqual(evidence_rank(self.p,"Fort Rabot.jpg",["subject-category"]),"review")
        self.assertEqual(evidence_rank(self.p,"Fort Rabot.jpg",["subject-category","commons-geo-all"]),"priority_review")
        self.assertEqual(evidence_rank(self.p,"Charles Rabot.jpg",["commons-geo-all"]),"weak")
        self.assertEqual(evidence_rank(self.p,"Fort Rabot.jpg",["subject-category"],[{"lat":45.1948,"lon":5.7226}]),"priority_review")
        self.assertFalse(near(self.p,[{"lat":60.0,"lon":10.0}]))
    def test_discovery_without_wikidata(self):
        calls=[]
        result=[]
        target="Fort du Rabot Grenoble 2017-04-04.jpg"
        def request(url,params):
            calls.append(params)
            if "geo.api" in url:return [{"nom":"Grenoble"}]
            if params.get("list")=="search" and params.get("srnamespace")==6:
                return {"query":{"search":[{"title":"File:"+target},{"title":"File:Charles Rabot.jpg"}]}}
            if params.get("list")=="geosearch":
                return {"query":{"geosearch":[{"title":"File:"+target}]}}
            if params.get("srnamespace")==14:
                return {"query":{"search":[{"title":"Category:Fort Rabot"},{"title":"Category:Charles Rabot"}]}}
            if params.get("prop")=="coordinates":
                return {"query":{"pages":{"1":{"title":"Category:Fort Rabot","coordinates":[{"lat":45.1948,"lon":5.7226}]}}}}
            if params.get("list")=="categorymembers":
                return {"query":{"categorymembers":[{"title":"File:"+target}]}}
            raise AssertionError(params)
        e=discover(self.p,request,lambda f,s:result.append((f,s)))
        self.assertIn((target,"localized-title"),result)
        self.assertIn((target,"commons-geo-all"),result)
        self.assertIn((target,"subject-category-local"),result)
        self.assertIn("Category:Fort Rabot",e[target.casefold()])
        self.assertFalse(any("Charles" in f for f,s in result))
        self.assertTrue(any(c.get("gsprimary")=="all" for c in calls))

if __name__=="__main__":unittest.main()
