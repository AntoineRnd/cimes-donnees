import unittest
from photo_batch_fast import chunks,prefetch_entities,prefetch_files,p18,file_key
class FastBatch(unittest.TestCase):
    def test_grouped_entities(self):
        calls=[]
        def req(url,p):
            ids=p["ids"].split("|");calls.append(ids)
            return {"entities":{q:{"id":q,"claims":{}} for q in ids}}
        places=[{"wd":"Q"+str(i)} for i in range(1,101)]+[{"wd":"Q1"},{"wd":"bad"},{}]
        self.assertEqual(len(prefetch_entities(places,req)),100)
        self.assertEqual([len(c) for c in calls],[40,40,20])
    def test_failed_group_not_marked_as_resolved(self):
        self.assertEqual(prefetch_entities([{"wd":"Q1"}],lambda u,p:{}),{})
    def test_files(self):
        calls=[]
        def req(url,p):
            calls.append(p)
            return {"query":{"pages":{"1":{"title":"File:A b.jpg","imageinfo":[{}]}}}}
        self.assertIn("a b.jpg",prefetch_files(["A_b.jpg"],req))
        self.assertEqual(len(calls),1)
    def test_claims(self):
        def claim(v,rank="normal"):return {"rank":rank,"mainsnak":{"datavalue":{"value":v}}}
        self.assertEqual(p18({"claims":{"P18":[claim("a.jpg"),claim("b.jpg","deprecated"),claim("c.svg"),claim(None)]}}),["a.jpg"])
if __name__=="__main__":unittest.main()
