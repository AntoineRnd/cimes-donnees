"""Replay both terrain models on the same immutable graph and exact summit inventory.
Diagnostic only: no changed model is published or relabeled as IGN."""
import argparse,collections,json,math,pathlib,sqlite3
import numpy as np
import rasterio
from cw5_glo30_comparison import tile_name,download,NOTICE,DISCLAIMER
from atlas_walk_cw5_terrain_cache import TerrainCache,MODEL,key
from atlas_walk_cw5_terrain_r2 import sha,validate
from atlas_walk_cw5_national_candidate import verified_regional_source
from cw5_national_staged_batches import SOURCE,PLAN,REGIONS,CATALOGUE,SEED
import atlas_walk_partition as pack
import atlas_walk_national as national
import atlas_walk_cw5_witness as witness_module
CANDIDATE="Copernicus:WorldDEM30:EGM2008:bilinear-with-nearest-edge-v1"
def acquire(root,work,out):
    expected={"g90_11":"320b22e39d52ec63350f1ea3bc88e7d15e98c0e28fddef46a27a4127df58ab07","g96_3":"cfbdf32f21d691bdee43b3faccb4ffecb791298609c18567c6a9ead0f843495d","g97_4":"0115cd043bdb0e14ed951da2dcb0d11b16f3068181b1a067b4ae7ec9b48591dc"}
    points=set()
    for shard,digest in expected.items():
        p=root/("CW5-national-shard-pilot-"+shard+"-not-certified")/"demand.sqlite"
        assert sha(p)==digest
        with sqlite3.connect(p.resolve().as_uri()+"?mode=ro",uri=True) as db:
            assert db.execute("pragma quick_check").fetchall()==[("ok",)]
            points.update(db.execute("select lat,lon from demand"))
    assert len(points)==18261
    out.mkdir(parents=True,exist_ok=True);work.mkdir(parents=True,exist_ok=True)
    by_tile=collections.defaultdict(list)
    for lat,lon in sorted(points):by_tile[tile_name(lat/1e7,lon/1e7)].append((lat,lon))
    meta=[];n=0;fallback=0
    cache=TerrainCache(out/"candidate.sqlite",CANDIDATE)
    try:
        for name,coords in sorted(by_tile.items()):
            path,m=download(name,work)
            with rasterio.open(path) as ds:
                assert ds.crs.to_epsg()==4326 and ds.count==1 and ds.transform.b==ds.transform.d==0
                data=ds.read(1,masked=True).astype("float64").filled(np.nan)
                data[data<=-9999]=np.nan
                rows=[]
                for lat,lon in coords:
                    x,y=lon/1e7,lat/1e7
                    cf,rf=(~ds.transform)*(x,y);cf-=.5;rf-=.5;c0,r0=math.floor(cf),math.floor(rf)
                    z=None
                    if 0<=r0<ds.height-1 and 0<=c0<ds.width-1:
                        d=data[r0:r0+2,c0:c0+2];dx,dy=cf-c0,rf-r0
                        if np.isfinite(d).all():z=float(d[0,0]*(1-dx)*(1-dy)+d[0,1]*dx*(1-dy)+d[1,0]*(1-dx)*dy+d[1,1]*dx*dy)
                    if z is None:
                        r,c=ds.index(x,y)
                        if 0<=r<ds.height and 0<=c<ds.width and np.isfinite(data[r,c]):
                            z=float(data[r,c]);fallback+=1
                    if z is not None:rows.append((CANDIDATE,lat,lon,z))
                with cache.db:cache.db.executemany("insert into terrain values (?,?,?,?)",rows)
                n+=len(rows)
            m["points"]=len(coords);m["covered"]=len(rows);meta.append(m)
            path.unlink()
    finally:cache.close()
    report={"model":CANDIDATE,"coordinates":len(points),"covered":n,"missing":len(points)-n,"nearestFallback":fallback,"sha256":sha(out/"candidate.sqlite"),"tiles":meta,"credit":NOTICE,"disclaimer":DISCLAIMER,"status":"diagnostic-not-certified"}
    (out/"report.json").write_text(json.dumps(report,indent=2))
    print("CW5_GLO30_PROOF_INPUT",json.dumps({k:v for k,v in report.items() if k not in ("tiles","credit","disclaimer")}),flush=True)
def replay(a):
    import subprocess
    plan=json.loads((a.root/"shard-plan.json").read_text())
    assert sha(a.root/"shard-plan.json")==PLAN and sha(a.root/"regional-sources.json")==REGIONS
    assert subprocess.check_output(["git","-C",str(a.catalogue),"rev-parse","HEAD"],text=True).strip()==CATALOGUE
    keys=[tuple(map(int,x[1:].split("_"))) for x in plan["shards"][a.shard]]
    a.plan=a.root/"shard-plan.json";a.regional_manifest=a.root/"regional-sources.json";a.regional_manifest_sha=REGIONS;a.source_sha=SOURCE
    verified_regional_source(a,plan,keys)
    assert sha(a.ign)==SEED and validate(a.ign)==18478
    meta=json.loads((a.candidate.parent/"report.json").read_text())
    assert meta["model"]==CANDIDATE and sha(a.candidate)==meta["sha256"]
    national.ROOT=a.catalogue.resolve()
    old=TerrainCache(a.ign);new=TerrainCache(a.candidate,CANDIDATE)
    original=witness_module.witness;records={}
    def compare(place,local,nodes,edges,owner,inner,home,partition_key,max_approaches=1,terrain_cache=None,grade_unknown=(),network=None):
        args=(place,local,nodes,edges,owner,inner,home,partition_key,max_approaches)
        r,reason=original(*args,old,grade_unknown,network)
        if (place.get("t") or place.get("c"))=="sommet":
            c,why=original(*args,new,grade_unknown,network)
            assert place["id"] not in records
            records[place["id"]]={"ignReason":reason,"candidateReason":why,"ignQualified":r is not None,"candidateQualified":c is not None,"sameWitness":r==c,"ignWitness":r,"candidateWitness":c}
        return r,reason
    witness_module.witness=compare
    a.out.mkdir(parents=True,exist_ok=True)
    try:
        pack.build(a.source,a.out/"reference-build",a.shard,keys_override=keys,source_scope="national staged shard; not live",source_sha256=SOURCE,consolidated=True,discovery_witness=True,max_approaches=3,terrain_cache=old)
    finally:
        witness_module.witness=original;old.close();new.close()
    status=json.loads((a.out/"reference-build/summit-status.json").read_text())
    original_status=json.loads(a.expected.read_text())
    assert status==original_status,"Frozen IGN baseline changed"
    assert set(records)<=set(status)
    def candidate_state(row):
        return "qualified" if row["candidateQualified"] else "altitude-missing" if row["candidateReason"].startswith("summit-") else "no-path"
    new_status={k:candidate_state(records[k]) if k in records else v for k,v in status.items()}
    for k,row in records.items():assert row["ignQualified"]==(status[k]=="qualified")
    changes=[{"id":k,"before":v,"after":new_status[k]} for k,v in status.items() if v!=new_status[k]]
    report={"shard":a.shard,"summits":len(status),"ignCounts":dict(collections.Counter(status.values())),"candidateCounts":dict(collections.Counter(new_status.values())),"changedStatuses":changes,"changedWitnesses":[k for k,r in records.items() if r["ignQualified"] and r["candidateQualified"] and not r["sameWitness"]],"newQualified":[k for k,v in status.items() if v!="qualified" and new_status[k]=="qualified"],"lostQualified":[k for k,v in status.items() if v=="qualified" and new_status[k]!="qualified"],"status":"diagnostic-not-certified"}
    (a.out/"report.json").write_text(json.dumps(report,indent=2));(a.out/"witness-comparisons.json").write_text(json.dumps(records))
    print("CW5_GLO30_WITNESS_COMPARISON",json.dumps({**report,"changedWitnessesCount":len(report["changedWitnesses"])}),flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();sub=p.add_subparsers(dest="command",required=True)
    b=sub.add_parser("acquire")
    for n in ("root","work","out"):b.add_argument("--"+n,type=pathlib.Path,required=True)
    b=sub.add_parser("replay")
    for n in ("root","catalogue","source","ign","candidate","expected","out"):b.add_argument("--"+n,type=pathlib.Path,required=True)
    b.add_argument("--shard",required=True)
    a=p.parse_args()
    if a.command=="acquire":acquire(a.root,a.work,a.out)
    else:replay(a)
