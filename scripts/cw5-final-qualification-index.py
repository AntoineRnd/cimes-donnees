"""Reassemble authenticated national candidate from existing packs only.
Qualification index is deliberately rejected by shipped and live readers.
No writes to R2, no terrain calls, no national rebuild.
"""
import argparse,hashlib,json,pathlib
from cw5_national_staged_batches import inputs,SOURCE,PLAN,CATALOGUE
from atlas_walk_cw5_stage_release import check_pack,sha,json_bytes

def read(p):return json.loads(p.read_text())
def main(a):
    plan,_=inputs(a.frozen)
    scope=read(a.scope/"report.json")
    assert scope["status"]=="national-inventory-scope-verified-not-live" and scope["passes"]
    assert scope["sourceSha256"]==SOURCE and scope["catalogueCommit"]==CATALOGUE and scope["packs"]==1594
    assert scope["publication"] is False and not scope["unexplainedOutsideOwners"]
    gate=read(a.border/"gate.json")
    assert (gate["seams"],gate["owners"],gate["blocks"],gate["differences"])==(20,40,20042,0)
    inv=read(a.inventory/"pack-inventory.json")
    expected={o for v in plan["shards"].values() for o in v}
    assert set(inv)==expected and len(expected)==1594
    a.out.mkdir(parents=True,exist_ok=False)
    index={"schema":5,"status":"local-qualification-not-live","attachment_policy":"discovery-witness-v2-experimental","missing_inventory_count":0,
           "source_sha256":SOURCE,"catalogue_commit":CATALOGUE,
           "boundary_sha256":scope["geometrySha256"],"base_index_sha256":plan["baseIndexSha256"],
           "empty_proof_sha256":PLAN,"empty":plan["empty"],"packs":{}}
    # The boundary hash here identifies the independently checked official scope,
    # and empty proof identifies the pinned frozen plan; this is NOT a live index.
    assert len(set(index["empty"]))==136 and not expected&set(index["empty"])
    for shard,owners in sorted(plan["shards"].items()):
        paths=list(a.built.rglob(shard+"/manifest.json"))+list(a.built.glob("CW5-pilot-built-"+shard+"-not-certified/manifest.json"))
        assert len(paths)==1,(shard,paths)
        p=paths[0];m=read(p)
        assert m["schema"]==5 and m["report"]["source_sha256"]==SOURCE
        assert m["report"]["attachment_policy"]==index["attachment_policy"],(shard,m["report"]["attachment_policy"])
        assert set(m["packs"])==set(owners)
        for ident,row in sorted(m["packs"].items()):
            assert row["file"]==ident+".cwp" and ident not in index["packs"]
            assert inv[ident]=={**row,"verifiedSha256":row["sha256"]},ident
            f=p.parent/row["file"]
            h=check_pack(f,row)
            assert h["id"]==ident and h["bounds"]==row["bounds"]
            (a.out/(ident+".cwp")).symlink_to(f.resolve())
            side=json_bytes({**row,"id":ident,"source_sha256":SOURCE,"catalogue_commit":CATALOGUE})
            (a.out/(ident+".json")).write_bytes(side)
            index["packs"][ident]={k:row[k] for k in ("bytes","header_bytes","sha256","header_sha256")}
            index["packs"][ident].update(manifest_bytes=len(side),manifest_sha256=hashlib.sha256(side).hexdigest())
    assert set(index["packs"])==expected
    b=json_bytes(index);assert len(b)<=1000000
    (a.out/"index.json").write_bytes(b)
    print("CW5_NATIONAL_QUALIFICATION_ROOT",json.dumps({"sha256":hashlib.sha256(b).hexdigest(),"packs":len(expected),"empty":len(index["empty"]),"publication":False}),flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser()
    for name in ("frozen","scope","border","inventory","built","out"):p.add_argument("--"+name,type=pathlib.Path,required=True)
    main(p.parse_args())
