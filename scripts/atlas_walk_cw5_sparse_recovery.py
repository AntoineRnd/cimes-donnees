"""Recover the exact 401 overnight blocked owners, without live publication.
Empty means zero eligible mapped segments in this pinned extract, NOT proof
that a place is inaccessible or physically empty.
"""
import argparse, hashlib, inspect, json, pathlib, shutil, subprocess, tempfile, time, types
import atlas_walk_graph as original
import atlas_walk_cw5_sparse_graph as sparse
import atlas_walk_partition as cw5
import atlas_walk_cw5_metropole as metro
import atlas_walk_cw5_batch_plan as planner
import atlas_walk_cw5_fast_stage as fast
import atlas_walk_cw5_overnight as overnight
import atlas_walk_national as catalogue

CHECKPOINT_SHA=(
    "3f5838a30aef072fee2999ee32139d9b3810330234edab90a55a428a4045e5b5",
    "0e3dcd00fb0eff0f3f81bcd5dad59fc6e337eb5498b48e4e5f81c8bb0e3ab473")
DENSITY_GUARD='    if handler.count<100: raise ValueError("Insufficient network")\n'
def ensure_adapter():
    baseline=inspect.getsource(original.build)
    assert baseline.count(DENSITY_GUARD)==1
    assert inspect.getsource(sparse.build).strip()==baseline.replace(DENSITY_GUARD,"").strip()

def read_checked(path,expected):
    data=path.read_bytes()
    assert hashlib.sha256(data).hexdigest()==expected,"Checkpoint hash mismatch"
    return json.loads(data)

def validate_checkpoints(paths,inv,plan):
    done={};blocked={}
    for worker,path in enumerate(paths):
        state=read_checked(path,CHECKPOINT_SHA[worker])
        assert state["worker"]==worker and state["status"]=="staged-not-live"
        assigned={p:l["id"] for l in plan["lots"][worker::2] for p in l["packs"]}
        a,b=state["completed"],state["blocked"]
        assert not(set(a)&set(b)) and set(a)|set(b)==set(assigned)
        assert not(set(done)|set(blocked))&(set(a)|set(b))
        assert all(v["lot"]==assigned[k] and v["reason"]=="Insufficient network" for k,v in b.items())
        assert all(v["lot"]==assigned[k] and overnight.release.check_digest(v["sha256"],64) and v["bytes"]>0 for k,v in a.items())
        assert state["stored_pack_bytes"]==sum(v["bytes"] for v in a.values())
        done.update(a);blocked.update(b)
    assert len(done)==1193 and len(blocked)==401 and set(done)|set(blocked)==set(inv["packs"])
    assert sum(v["bytes"] for v in done.values())==2151142207
    return done,blocked

def stage_sparse(source,ident,target,inv):
    counts=[]
    def capture(source,out,bounds,version):
        sparse.build(source,out,bounds,version)
        counts.append(json.loads((pathlib.Path(out)/"index.json").read_text())["edges"])
    previous=cw5.graph
    cw5.graph=types.SimpleNamespace(build=capture,selftest=original.selftest)
    try:
        manifest=metro.stage(source,overnight.SOURCE_SHA,[metro.parse_id(ident)],target,inv,overnight.CATALOGUE_SHA)
    finally:
        cw5.graph=previous
    row=overnight.check_owner(target,manifest,inv,ident)
    assert len(counts)==1
    blocks=row["blocks"]
    counts_by_block={k:v["count"] for k,v in blocks.items()}
    owned=sum(n for k,n in counts_by_block.items() if k.startswith("snap_"))
    # A pack without its own edges can still hold access cells or place snaps
    # supported by a neighbouring owner; keep the complete pack in all cases.
    if owned:
        kind="sparse-owned-network"
    elif counts[0]:
        kind="halo-network-only"
    else:
        assert not any(counts_by_block.values()),"Zero graph with nonzero payload"
        kind="no-eligible-mapped-network"
    return {"sha256":row["sha256"],"bytes":row["bytes"],"halo_edges":counts[0],
            "owned_segments":owned,"links":blocks["links"]["count"],"places":blocks["places"]["count"],
            "access_cells":blocks["access"]["count"],"classification":kind}

def selftest():
    ensure_adapter()
    old=cw5.stage_catalogue
    def empty_catalogue(work,bounds):
        dest=work/"data/rhone-alpes/lieux/all-regions.json";dest.parent.mkdir(parents=True)
        dest.write_text('{"elements":[]}')
    cw5.stage_catalogue=empty_catalogue
    try:
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d)
            for tag,expected in [("private",0),("yes",2)]:
                xml=root/(tag+".osm");pbf=root/(tag+".pbf")
                xml.write_text('<osm version="0.6"><node id="1" version="1" lat="45.10" lon="5.10"/><node id="2" version="1" lat="45.10" lon="5.1005"/><node id="3" version="1" lat="45.10" lon="5.101"/><way id="10" version="1"><nd ref="1"/><nd ref="2"/><nd ref="3"/><tag k="highway" v="footway"/><tag k="access" v="'+tag+'"/></way></osm>')
                subprocess.run(["osmium","cat",str(xml),"-o",str(pbf)],check=True)
                try:
                    original.build(pbf,root/("legacy-"+tag),[45,5,45.25,5.25],"legacy")
                except ValueError as exc:
                    assert str(exc)=="Insufficient network"
                else:
                    raise AssertionError("Legacy density guard unexpectedly changed")
                sparse.build(pbf,root/("sparse-"+tag),[45,5,45.25,5.25],"sparse")
                assert json.loads((root/("sparse-"+tag)/"index.json").read_text())["edges"]==expected
                inv={"packs":{"s180_20":{"bounds":[45.0,5.0,45.25,5.25]}},"boundary_sha256":overnight.BOUNDARY_SHA}
                result=stage_sparse(pbf,"s180_20",root/("pack-"+tag),inv)
                assert result["owned_segments"]==expected and result["halo_edges"]==expected
                assert result["classification"]==("sparse-owned-network" if expected else "no-eligible-mapped-network")
    finally:
        cw5.stage_catalogue=old
    print("Sparse qualification: 0 and 2 eligible edges, private access excluded, complete CW5 packs validated; legacy guard unchanged.")

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--selftest",action="store_true")
    p.add_argument("--source",type=pathlib.Path);p.add_argument("--boundary",type=pathlib.Path)
    p.add_argument("--catalogue",type=pathlib.Path);p.add_argument("--work",type=pathlib.Path)
    p.add_argument("--checkpoints",nargs=2,type=pathlib.Path)
    a=p.parse_args()
    if a.selftest:selftest();return
    ensure_adapter()
    root=a.work.resolve();root.mkdir(parents=True,exist_ok=True)
    source=a.source.resolve();assert fast.digest(source)==overnight.SOURCE_SHA
    assert fast.digest(a.boundary)==overnight.BOUNDARY_SHA
    catalogue.ROOT=a.catalogue.resolve()
    assert subprocess.check_output(["git","-C",str(catalogue.ROOT),"rev-parse","HEAD"],text=True).strip()==overnight.CATALOGUE_SHA
    inv=metro.inventory(a.boundary);plan=planner.plan(inv)
    assert inv["pack_count"]==1594 and plan["lot_count"]==121
    done,blocked=validate_checkpoints(a.checkpoints,inv,plan)
    report={"status":"running-not-live","source_sha256":overnight.SOURCE_SHA,"catalogue_commit":overnight.CATALOGUE_SHA,
            "boundary_sha256":overnight.BOUNDARY_SHA,"original_count":len(done),"target_count":len(blocked),
            "dense_parity":{},"sparse_parity":{},"recovered":{}}
    def checkpoint():
        r=report["recovered"]
        report["remaining"]=sorted(set(blocked)-set(r))
        report["classification_counts"]={k:sum(v["classification"]==k for v in r.values()) for k in ("sparse-owned-network","halo-network-only","no-eligible-mapped-network")}
        report["recovered_bytes"]=sum(v["bytes"] for v in r.values())
        report["combined_pack_count"]=len(done)+len(r)
        report["complete_lots"]=sum(set(l["packs"])<=set(done)|set(r) for l in plan["lots"])
        overnight.write(root/"report.json",report)
    checkpoint()
    overnight.check_disk(root)
    filtered=root/"highways.pbf";fast.filter_highways(source,filtered)
    try:
        # Compare with already retained real packs; no existing pack is replaced.
        for ident in ("s195_8","s180_22"):
            crop=fast.extract_groups(filtered,{"dense":[metro.parse_id(ident)]},root/"dense_crop")["dense"]
            result=stage_sparse(crop,ident,root/"dense_check"/ident,inv)
            assert result["sha256"]==done[ident]["sha256"],"Dense parity mismatch: "+ident
            report["dense_parity"][ident]=result
            checkpoint();shutil.rmtree(crop.parent);shutil.rmtree(root/"dense_check")
        start=time.monotonic()
        for lot in plan["lots"]:
            pending=[k for k in lot["packs"] if k in blocked]
            if not pending:continue
            if time.monotonic()-start>120*60:
                report["status"]="time-limit-partial-not-live";break
            overnight.check_disk(root)
            crop=fast.extract_groups(filtered,{"lot":[metro.parse_id(k) for k in lot["packs"]]},root/"lot_crop")["lot"]
            for ident in pending:
                temp=root/"candidate"/ident
                result=stage_sparse(crop,ident,temp,inv)
                assert 0<=result["halo_edges"]<100,"Original density failure not reproduced: "+ident
                kind=result["classification"]
                # First real example of every observed class must match an independent
                # rebuild from the unfiltered national snapshot, before acceptance.
                if kind not in report["sparse_parity"]:
                    direct=stage_sparse(source,ident,root/"direct_check"/ident,inv)
                    assert direct==result,"Sparse direct parity mismatch: "+ident
                    report["sparse_parity"][kind]={"id":ident,**result}
                    shutil.rmtree(root/"direct_check")
                target=root/"owners"/ident;target.parent.mkdir(exist_ok=True)
                temp.rename(target)
                report["recovered"][ident]={"lot":lot["id"],**result}
                checkpoint()
            shutil.rmtree(crop.parent)
        else:
            report["status"]="all-blocked-classified-not-live"
    except Exception:
        report["status"]="failed-not-live";raise
    finally:
        checkpoint()
        print(json.dumps({k:report[k] for k in ("status","original_count","combined_pack_count","classification_counts","recovered_bytes","complete_lots")},indent=2),flush=True)

if __name__=="__main__":main()
