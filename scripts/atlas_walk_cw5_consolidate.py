"""Consolidate exact qualified national CW5 artifacts, never publish or certify."""
import argparse,json,pathlib,shutil
import atlas_walk_cw5_stage_release as release
import atlas_walk_cw5_overnight as overnight
import atlas_walk_cw5_sparse_recovery as sparse

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--prior",type=pathlib.Path,required=True)
    p.add_argument("--sparse",type=pathlib.Path,required=True)
    p.add_argument("--out",type=pathlib.Path,required=True)
    a=p.parse_args()
    prior=a.prior
    w0=prior/"cw5-worker-0-qualification"
    w1=prior/"cw5-worker-1-qualification"
    inventory=w0/"inventory.json"
    inv=json.loads(inventory.read_text())
    plan=json.loads((w0/"lots.json").read_text())
    assert inv==json.loads((w1/"inventory.json").read_text())
    assert plan==json.loads((w1/"lots.json").read_text())
    assert inv["pack_count"]==1594 and plan["lot_count"]==121
    for w in (w0,w1):
        parity=json.loads((w/"parity.json").read_text())
        assert parity["status"]=="pass" and len(parity["comparisons"])==2 and all(r["identical"] for r in parity["comparisons"].values())
    dense,blocked=sparse.validate_checkpoints([prior/f"cw5-worker-{w}-wave-4"/"checkpoint.json" for w in range(2)],inv,plan)
    report=json.loads((a.sparse/"report.json").read_text())
    assert report["status"]=="all-blocked-classified-not-live"
    assert (report["source_sha256"],report["catalogue_commit"],report["boundary_sha256"])==(overnight.SOURCE_SHA,overnight.CATALOGUE_SHA,overnight.BOUNDARY_SHA)
    assert report["remaining"]==[] and report["combined_pack_count"]==1594 and report["complete_lots"]==121
    recovered=report["recovered"]
    assert set(recovered)==set(blocked) and len(recovered)==401
    assert len(report["dense_parity"])==2
    for ident,row in report["dense_parity"].items():
        assert row["sha256"]==dense[ident]["sha256"]
    assert all(v["lot"]==blocked[k]["lot"] for k,v in recovered.items())
    expected={**dense,**recovered}
    manifests=[]
    seen=set()
    for path in sorted([*prior.glob("cw5-worker-*-wave-*/owners/*/manifest.json"),*a.sparse.glob("owners/*/manifest.json")]):
        m=json.loads(path.read_text())
        assert len(m["packs"])==1
        ident,row=next(iter(m["packs"].items()))
        assert ident not in seen and ident in expected and path.parent.name==ident
        assert (row["sha256"],row["bytes"])==(expected[ident]["sha256"],expected[ident]["bytes"])
        if ident in dense:
            wave=dense[ident]["wave"]
            assert path.parent.parent.parent.name.endswith(f"-wave-{wave}")
        else:
            assert path.is_relative_to(a.sparse)
        seen.add(ident);manifests.append(path)
    assert seen==set(inv["packs"])==set(expected)
    assert len(manifests)==1594
    assert shutil.disk_usage(a.out.parent).free>6_000_000_000,"Insufficient disk to consolidate"
    result=release.stage(inventory,manifests,a.out)
    assert result["pack_count"]==1594 and result["missing_inventory_count"]==0 and result["object_count"]==3189
    result.update({"classification_counts":report["classification_counts"],"complete_lots":121,"certificate_12km":False,"published":False})
    (a.out/"report.json").write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps(result,indent=2),flush=True)
if __name__=="__main__":main()
