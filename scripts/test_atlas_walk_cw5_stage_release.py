import gzip, hashlib, json, pathlib, struct, tempfile, unittest
from atlas_walk_cw5_stage_release import stage
def digest(b):return hashlib.sha256(b).hexdigest()
class StageTest(unittest.TestCase):
    def test_stage_and_conflicts(self):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d);ident="s180_20";bounds=[45,5,45.25,5.25]
            inv=root/"inventory.json";inv.write_text(json.dumps({"boundary_sha256":"a"*64,"packs":{ident:{"bounds":bounds},"s180_21":{"bounds":[45,5.25,45.25,5.5]}}}))
            parts=[];blocks={};offset=0
            for name in ("access","links","places"):
                blob=gzip.compress(b"[]",mtime=0);parts.append(blob)
                blocks[name]={"offset":offset,"bytes":len(blob),"count":0,"sha256":digest(blob)};offset+=len(blob)
            head=json.dumps({"schema":5,"id":ident,"bounds":bounds,"blocks":blocks}).encode()
            header=b"CWP5"+struct.pack("<I",len(head))+head
            pack=header+b"".join(parts)
            f=root/(ident+".cwp");f.write_bytes(pack)
            m=root/"manifest.json"
            row={"file":f.name,"bounds":bounds,"bytes":len(pack),"header_bytes":len(header),"sha256":digest(pack),"header_sha256":digest(header),"blocks":blocks}
            manifest={"schema":5,"status":"staged-not-live","source_sha256":"b"*64,"catalogue_commit":"c"*40,"boundary_sha256":"a"*64,"packs":{ident:row}}
            m.write_text(json.dumps(manifest))
            report=stage(inv,[m],root/"out")
            self.assertEqual(report["missing_inventory_count"],1)
            prefix=root/"out"/report["prefix"]
            index=json.loads((prefix/"index.json").read_text())
            self.assertEqual(index["status"],"staged-not-live")
            self.assertEqual(index["empty"],[])
            self.assertEqual(digest((prefix/(ident+".json")).read_bytes()),index["packs"][ident]["manifest_sha256"])
            self.assertEqual((prefix/(ident+".cwp")).read_bytes(),pack)
            mixed=root/"mixed.json";mixed.write_text(json.dumps({**manifest,"source_sha256":"d"*64}))
            with self.assertRaisesRegex(ValueError,"Mixed"):stage(inv,[m,mixed],root/"mixed-out")
            f.write_bytes(pack[:-1]+bytes([pack[-1]^1]))
            with self.assertRaisesRegex(ValueError,"integrity"):stage(inv,[m],root/"corrupt")
if __name__=="__main__":unittest.main()
