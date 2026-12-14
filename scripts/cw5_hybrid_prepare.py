"""Audit changed pilot witnesses and prepare the national GLO30 cache.
No IGN network calls, no live publication, no automatic approval."""
import argparse,collections,inspect,json,math,pathlib,sqlite3,subprocess
from atlas_walk_cw5_terrain_cache import TerrainCache,MODEL,key
from atlas_walk_cw5_terrain_r2 import sha,validate
from atlas_walk_cw5_national_candidate import verified_regional_source
from cw5_national_staged_batches import SOURCE,PLAN,REGIONS,CATALOGUE,SEED,batch_plan,validate_demand
from cw5_glo30_witness_replay import CANDIDATE
from cw5_glo30_comparison import tile_name,download,NOTICE,DISCLAIMER
import atlas_walk_partition as pack
import atlas_walk_national as national
import atlas_walk_cw5_witness as wm
def read(p):return json.loads(p.read_text())
def write(p,r):p.write_text(json.dumps(r,indent=2)+"\n")
def audit(a):
    assert sha(a.root/"shard-plan.json")==PLAN and sha(a.root/"regional-sources.json")==REGIONS
    assert subprocess.check_output(["git","-C",str(a.catalogue),"rev-parse","HEAD"],text=True).strip()==CATALOGUE
    assert sha(a.ign)==SEED and validate(a.ign)==18478
    assert sha(a.candidate)==read(a.candidate.parent/"report.json")["sha256"]
    assert read(a.candidate.parent/"report.json")["model"]==CANDIDATE
    frozen=read(a.replay)
    targets={k:v for k,v in frozen.items() if v["candidateQualified"] and not v["sameWitness"]}
    assert len(targets)==10 and sum(not v["ignQualified"] for v in targets.values())==1
    a.shard="g90_11";a.plan=a.root/"shard-plan.json";a.regional_manifest=a.root/"regional-sources.json";a.regional_manifest_sha=REGIONS;a.source_sha=SOURCE
    plan=read(a.plan);keys=[tuple(map(int,x[1:].split("_"))) for x in plan["shards"][a.shard]]
    verified_regional_source(a,plan,keys)
    national.ROOT=a.catalogue.resolve()
    old=TerrainCache(a.ign);new=TerrainCache(a.candidate,CANDIDATE)
    original=wm.witness;details={};traces=[]
    def capture(place,chain,pts,queries,values,meta,arrival,departure):
        oldvals=old.lookup(queries)
        oldmap={key(p):z for p,z in zip(queries,oldvals)}
        cp=[pts[i][:3] for i in chain]
        ip=[[p[0],p[1],oldmap[key(p)]] for p in cp]
        op=dict(place)
        # When there is no catalogue elevation, the witness uses its own
        # model's summit value. Reconstruct the original catalogue reference.
        op["ele"]=oldvals[0] if not isinstance(current_place.get("ele"),(int,float)) else current_place["ele"]
        def qualifies(p,points):
            return json.loads(subprocess.check_output(["node","scripts/cw5-discovery-qualify.cjs"],input=json.dumps([{"id":p["id"],"place":p,"points":points}]),text=True))[0]["qualified"]
        cq=qualifies(place,cp)
        iq=qualifies(op,ip) if op["ele"] is not None else [False]*len(ip)
        assert all(cq) and meta["sampledMeters"]>=20 and meta["sampleCount"]==len(cp)
        assert all(z is not None for _,_,z in cp)
        record={"meta":meta,"arrival":arrival,"departure":departure,"candidatePoints":cp,"ignPoints":ip,"candidateReferenceEle":place["ele"],"ignReferenceEle":op["ele"],"ignMissingInFullDemand":sum(z is None for z in oldvals),"ignMissingOnChain":sum(p[2] is None for p in ip),"allChainPointsPassIGN":all(iq) and all(p[2] is not None for p in ip),"ignFailingChainPoints":sum(not x for x in iq)}
        traces.append(record)
    # Instrument the exact existing witness function at one assertion-checked
    # location; never change graph, scoring, selected path or validation logic.
    src=inspect.getsource(original)
    anchor="        selected.append([arrival,departure,meta]);selected_points.append(a)"
    assert src.count(anchor)==1
    src=src.replace(anchor,"        if summit: audit_capture(place,chain,pts,queries,values,meta,arrival,departure)\n"+anchor)
    ns=dict(wm.__dict__);ns["audit_capture"]=capture
    exec(compile(src,"<diagnostic-copy-of-witness>","exec"),ns)
    instrumented=ns["witness"];current_place={}
    def wrapped(place,local,nodes,edges,owner,inner,home,partition_key,max_approaches=1,terrain_cache=None,grade_unknown=(),network=None):
        nonlocal current_place
        if place["id"] not in targets:return None,"diagnostic-not-targeted"
        current_place=dict(place);traces.clear()
        args=(place,local,nodes,edges,owner,inner,home,partition_key,max_approaches)
        r,why=instrumented(*args,new,grade_unknown,network)
        assert r==targets[place["id"]]["candidateWitness"] and why==targets[place["id"]]["candidateReason"]
        assert traces and len(traces)==1+len(r[6])
        # A fresh comparison against the same immutable IGN reference does
        # not establish ground truth; missing values are always unresolved.
        rr,reason=original(*args,old,grade_unknown,network)
        assert rr==targets[place["id"]]["ignWitness"] and reason==targets[place["id"]]["ignReason"]
        ok=all(t["allChainPointsPassIGN"] and t["ignMissingInFullDemand"]==0 for t in traces)
        details[place["id"]]={"name":place.get("n") or place.get("name") or place["id"],"ignReason":reason,"candidateReason":why,"allCandidateApproachesPassFrozenIGN":ok,"approaches":list(traces),"decision":"candidate-chain-crosschecked" if ok else "requires-IGN-or-independent-review"}
        print("CW5_HYBRID_CASE",json.dumps({"id":place["id"],"name":details[place["id"]]["name"],"decision":details[place["id"]]["decision"],"approaches":[{"ignPass":t["allChainPointsPassIGN"],"missing":t["ignMissingInFullDemand"],"failing":t["ignFailingChainPoints"]} for t in traces]}),flush=True)
        return r,why
    wm.witness=wrapped;a.out.mkdir(parents=True,exist_ok=True)
    try:
        pack.build(a.source,a.out/"graph-diagnostic",a.shard,keys_override=keys,source_scope="national staged shard; not live",source_sha256=SOURCE,consolidated=True,discovery_witness=True,max_approaches=3,terrain_cache=old,terrain_demand_only=True)
    finally:
        wm.witness=original;old.close();new.close()
    assert set(details)==set(targets)
    report={"status":"diagnostic-not-certified","cases":len(details),"crosschecked":sum(d["allCandidateApproachesPassFrozenIGN"] for d in details.values()),"requiresReview":[k for k,d in details.items() if not d["allCandidateApproachesPassFrozenIGN"]],"details":details,"nationalSwitchAuthorized":False}
    write(a.out/"report.json",report)
    print("CW5_HYBRID_CASE_GATE",json.dumps({k:v for k,v in report.items() if k!="details"}),flush=True)
def acquire(a):
    import numpy as np
    import rasterio
    a.out.mkdir(parents=True,exist_ok=True);a.work.mkdir(parents=True,exist_ok=True)
    groups=batch_plan(a.root);assert len(groups)==119
    points=set();demands=[]
    for g in groups:
        d=a.demands/("CW5-national-demand-"+g["id"])
        r=validate_demand(d,g)
        with sqlite3.connect((d/"demand.sqlite").resolve().as_uri()+"?mode=ro",uri=True) as db:
            rows=set(db.execute("select lat,lon from demand"))
        assert len(rows)==r["coordinates"]
        points.update(rows);demands.append({"group":g["id"],"coordinates":len(rows),"sha256":r["demandSha256"]})
    assert len(points)==791861 and sum(r["coordinates"] for r in demands)==len(points)
    by_tile=collections.defaultdict(list)
    for lat,lon in sorted(points):by_tile[tile_name(lat/1e7,lon/1e7)].append((lat,lon))
    cache=TerrainCache(a.out/"candidate.sqlite",CANDIDATE)
    report={"status":"national-candidate-acquisition-in-progress-not-certified","model":CANDIDATE,"demandCoordinates":len(points),"demandGroups":demands,"tileCount":len(by_tile),"tiles":[],"covered":0,"nearestFallback":0,"credit":NOTICE,"disclaimer":DISCLAIMER,"publication":False,"nationalSwitchAuthorized":False}
    write(a.out/"report.json",report)
    try:
        for i,(name,coords) in enumerate(sorted(by_tile.items()),1):
            try:
                path,meta=download(name,a.work)
                with rasterio.open(path) as ds:
                    assert ds.crs.to_epsg()==4326 and ds.count==1 and ds.transform.b==ds.transform.d==0
                    data=ds.read(1,masked=True).astype("float64").filled(np.nan);data[data<=-9999]=np.nan
                    rows=[];fallback=0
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
                path.unlink()
                report["covered"]+=len(rows);report["nearestFallback"]+=fallback
                row={**meta,"points":len(coords),"covered":len(rows),"nearestFallback":fallback}
            except Exception as e:
                row={"tile":name,"points":len(coords),"error":type(e).__name__+":"+str(e)[:200]}
            report["tiles"].append(row);write(a.out/"report.json",report)
            print("CW5_NATIONAL_GLO30_PROGRESS",json.dumps({"tilesProcessed":i,"tilesTotal":len(by_tile),"covered":report["covered"],"total":len(points),"tile":row}),flush=True)
        assert cache.db.execute("pragma quick_check").fetchall()==[("ok",)]
        assert cache.db.execute("select count(*) from terrain where model=?",(CANDIDATE,)).fetchone()[0]==report["covered"]
    finally:cache.close()
    report.update({"missing":len(points)-report["covered"],"sha256":sha(a.out/"candidate.sqlite"),"status":"national-candidate-acquisition-measured-not-certified"})
    write(a.out/"report.json",report)
    print("CW5_NATIONAL_GLO30_GATE",json.dumps({k:v for k,v in report.items() if k not in ("tiles","demandGroups","credit","disclaimer")}),flush=True)
    assert not any("error" in r for r in report["tiles"]),"Tile failures; do not activate"
if __name__=="__main__":
    p=argparse.ArgumentParser();sub=p.add_subparsers(dest="command",required=True)
    b=sub.add_parser("audit")
    for n in ("root","catalogue","source","ign","candidate","replay","out"):b.add_argument("--"+n,type=pathlib.Path,required=True)
    b=sub.add_parser("acquire")
    for n in ("root","demands","work","out"):b.add_argument("--"+n,type=pathlib.Path,required=True)
    a=p.parse_args()
    if a.command=="audit":audit(a)
    else:acquire(a)
