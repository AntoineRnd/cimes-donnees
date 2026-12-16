import unittest
from photo_deep_v3 import resolve,deep_discover,visual_penalty
class DeepTests(unittest.TestCase):
    def setUp(self):self.p={"n":"Château de Test","lat":45.0,"lon":5.0}
    def test_identity(self):
        def req(url,p):
            if p["action"]=="wbsearchentities":return {"search":[{"id":"Q1"},{"id":"Q2"}]}
            def entity(lat):return {"labels":{"fr":{"value":"Château de Test"}},"claims":{"P625":[{"mainsnak":{"datavalue":{"value":{"latitude":lat,"longitude":5}}}}]}}
            return {"entities":{"Q1":entity(45),"Q2":entity(46)}}
        self.assertEqual(resolve(self.p,req),"Q1")
    def test_ambiguity(self):
        def req(url,p):
            if p["action"]=="wbsearchentities":return {"search":[{"id":"Q1"},{"id":"Q2"}]}
            e={"labels":{"fr":{"value":"Château de Test"}},"claims":{"P625":[{"mainsnak":{"datavalue":{"value":{"latitude":45,"longitude":5}}}}]}}
            return {"entities":{"Q1":e,"Q2":e}}
        self.assertIsNone(resolve(self.p,req))
    def test_sources(self):
        def claim(v):return [{"mainsnak":{"datavalue":{"value":v}}}]
        def req(url,p):
            if p["action"]=="wbgetentities":return {"entities":{"Q1":{"claims":{"P18":claim("Main.jpg"),"P373":claim("Castle")},"sitelinks":{"frwiki":{"title":"Château de Test"}}}}}
            if p.get("list")=="search":return {"query":{"search":[{"title":"File:Depicts.jpg"}]}}
            if p.get("cmtitle")=="Category:Castle":return {"query":{"categorymembers":[{"ns":6,"title":"File:Castle.jpg"},{"ns":14,"title":"Category:Sub"}]}}
            if p.get("cmtitle")=="Category:Sub":return {"query":{"categorymembers":[{"ns":6,"title":"File:Sub.jpg"}]}}
            if p.get("prop")=="images":return {"query":{"pages":{"1":{"images":[{"title":"Fichier:Gallery.jpg"}]}}}}
            raise AssertionError(p)
        out=[]
        deep_discover(dict(self.p,wd="Q1"),req,lambda f,s:out.append((f,s)))
        self.assertEqual(set(out),{("Main.jpg","deep-p18"),("Depicts.jpg","depicts-p180"),("Castle.jpg","deep-category"),("Sub.jpg","deep-subcategory"),("Gallery.jpg","wikipedia-gallery")})
    def test_visual(self):
        self.assertTrue(visual_penalty(self.p,"Blason Château de Test.png"))
        self.assertTrue(visual_penalty(self.p,"Plaque Château de Test.jpg"))
        self.assertFalse(visual_penalty(self.p,"Château de Test façade.jpg"))
        self.assertFalse(visual_penalty({"n":"Plaque commémorative de Test"},"Plaque de Test.jpg"))
if __name__=="__main__":unittest.main()
