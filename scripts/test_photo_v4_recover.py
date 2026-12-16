import json,pathlib,tempfile,unittest,hashlib
from photo_v4_recover import ingest,assess,load_frozen
class Recovery(unittest.TestCase):
    def test_distance_veto(self):
        p={"lat":43.1,"lon":5.9,"type":"fort"}
        self.assertEqual(assess(p,{"coordinates":[{"lat":51.2,"lon":2.9}],"quality":"priority_review"})[0],"rejected_distance")
        self.assertEqual(assess(p,{"coordinates":[],"quality":"priority_review"})[0],"identity_unconfirmed")
        self.assertEqual(assess(p,{"coordinates":[{"lat":43.101,"lon":5.9}],"quality":"review"})[0],"nearby_review")
        self.assertEqual(assess(p,{"coordinates":[{"lat":43.101,"lon":5.9}],"quality":"review","identity_hold":True})[0],"rejected_identity")
    def test_all_audits_and_errors(self):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d)
            for name in ("exceptional-audit.json","ids-00-audit.json","baseline.json","deep.json"):
                (root/name).write_text(json.dumps({"searched":1,"errors":{"timeout":1},"results":[{"id":"n1","candidates":[],"request_errors":{} if name=="deep.json" else {"timeout":1}}]}))
            (root/"manifest.json").write_text("{}")
            places,counts,sources=ingest(root)
            self.assertEqual(len(sources),4)
            self.assertEqual(len(places),1)
            self.assertEqual(sum(a["complete"] for a in places["n1"]["attempts"]),1)
    def test_registry_checksum(self):
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d)/"frozen.json";p.write_text('{"n1":2}')
            self.assertEqual(load_frozen(p,hashlib.sha256(p.read_bytes()).hexdigest()),{"n1":2})
            with self.assertRaises(ValueError):load_frozen(p,"old")
if __name__=="__main__":unittest.main()
