"""National staged hybrid CW5 reconstruction. No external calls in build.
Prefer verified complete IGN queries when available; otherwise use GLO30
only for a positive provisional witness. Record all uncertain summit queries
for a later bounded IGN acquisition. No mixing models within one witness.
Never publish or certify these provisional packs."""
import argparse,collections,inspect,json,math,pathlib,sqlite3,subprocess
from atlas_walk_cw5_terrain_cache import TerrainCache,MODEL,key
from atlas_walk_cw5_terrain_r2 import sha,validate
from atlas_walk_cw5_national_candidate import verified_regional_source
from cw5_national_staged_batches import SOURCE,PLAN,REGIONS,CATALOGUE,SEED,inputs,batch_plan,select,source,validate_demand,qualify
import atlas_walk_partition as pack
import atlas_walk_national as national
import atlas_walk_cw5_witness as wm
CANDIDATE="Copernicus:WorldDEM30:EGM2008:bilinear-with-nearest-edge-v1"
NATIONAL_SHA="772b953d6db5754bb35b6344f6762fa4578ccab4305256c66c8dec2179968d66"
def read(p):return json.loads(p.read_text())
def write(p,r):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(r,sort_keys=True)+"\n")
def prepare(a):
    groups=batch_plan(a.root);assert len(groups)==119
    meta=read(a.candidate.parent/"report.json")
    assert meta["model"]==CANDIDATE and meta["sha256"]==sha(a.candidate)==NATIONAL_SHA
    assert meta["covered"]==791559 and meta["missing"]==302 and meta["demandCoordinates"]==791861
    assert sha(a.seed)==SEED and validate(a.seed)==18478
    a.out.mkdir(parents=True,exist_ok=True)
    old=sqlite3.connect(a.out/"ign.sqlite")
    old.execute("create table terrain(model text,lat integer,lon integer,z real not null,primary key(model,lat,lon))")
    artifacts=[]
    for p in [a.seed]+sorted(a.terrain.glob("CW5-national-terrain-*/terrain.sqlite")):
        if p!=a.seed:
            r=read(p.parent/"report.json");g=p.parent.name.removeprefix("CW5-national-terrain-")
            d=a.demands/("CW5-national-demand-"+g)
            assert sha(d/"demand.sqlite")==r["demandSha256"]
            assert sha(p)==r["snapshot"]["sha256"] and validate(p)==r["snapshot"]["rows"]
        with sqlite3.connect(p.resolve().as_uri()+"?mode=ro",uri=True) as db:
            assert db.execute("pragma quick_check").fetchall()==[("ok",)]
            with old:
                for lat,lon,z in db.execute("select lat,lon,z from terrain where model=?",(MODEL,)):
                    assert math.isfinite(z) and z>-9999
                    prev=old.execute("select z from terrain where model=? and lat=? and lon=?",(MODEL,lat,lon)).fetchone()
                    assert prev is None or prev[0]==z,"Conflicting IGN samples"
                    old.execute("insert or ignore into terrain values (?,?,?,?)",(MODEL,lat,lon,z))
        artifacts.append({"name":p.parent.name,"sha256":sha(p)})
    n=old.execute("select count(*) from terrain").fetchone()[0];old.close()
    assert len(artifacts)==10 and n==74891
    with sqlite3.connect(a.candidate.resolve().as_uri()+"?mode=ro",uri=True) as db:
        assert db.execute("pragma quick_check").fetchall()==[("ok",)]
        assert db.execute("select count(*) from terrain where model=?",(CANDIDATE,)).fetchone()[0]==meta["covered"]
        assert db.execute("select count(*) from terrain where model!=?",(CANDIDATE,)).fetchone()[0]==0
    write(a.out/"report.json",{"status":"separate-immutable-cache-not-certified","ignRows":n,"ignSha256":sha(a.out/"ign.sqlite"),"candidateSha256":NATIONAL_SHA,"references":artifacts})
    print("CW5_HYBRID_CACHE_READY",n,flush=True)
class CaptureCache:
    def __init__(self,cache):
        self.cache=cache;self.queries=[];self.values=[]
    def lookup(self,points):
        self.queries=[list(p[:2]) for p in points]
        self.values=self.cache.lookup(points)
        return self.values
def build(a):
    g=select(a.root,a.group);r=validate_demand(a.demand,g)
    expected=read(a.ign.parent/"report.json")
    assert sha(a.ign)==expected["ignSha256"] and validate(a.ign)==expected["ignRows"]
    assert sha(a.candidate)==NATIONAL_SHA
    assert subprocess.check_output(["git","-C",str(a.catalogue),"rev-parse","HEAD"],text=True).strip()==CATALOGUE
    national.ROOT=a.catalogue.resolve()
    old=TerrainCache(a.ign,MODEL);new=TerrainCache(a.candidate,CANDIDATE)
    # Create the download destination before boto3 opens its temporary file.
    a.out.mkdir(parents=True,exist_ok=True)
    src=source(a.root,g,a.out.parent/"region.osm.pbf")
    original=wm.witness;records={};pending=set();counts=collections.Counter()
    # Full IGN lookup first, then a provisional candidate. If the candidate
    # fails after consulting terrain, do not misclassify it as inaccessible.
    # Record exact unresolved coordinates, and preserve the original missing gate.
    def wrapped(place,local,nodes,edges,owner,inner,home,partition_key,max_approaches=1,terrain_cache=None,grade_unknown=(),network=None):
        args=(place,local,nodes,edges,owner,inner,home,partition_key,max_approaches)
        if (place.get("t") or place.get("c"))!="sommet":
            return original(*args,old,grade_unknown,network)
        ident=place["id"];assert ident not in records
        c=CaptureCache(old);row,why=original(*args,c,grade_unknown,network)
        if not c.queries:
            decision="geometry-only";result=row;reason=why
        elif all(z is not None for z in c.values):
            decision="ign-complete";result=row;reason=why
        else:
            d=CaptureCache(new);candidate,cr=original(*args,d,grade_unknown,network)
            assert c.queries==d.queries
            if candidate is not None:
                # Not ground-truth verified. Keep explicit provenance for
                # subsequent independent qualification; no live deployment.
                decision="glo30-provisional";result=candidate;reason=cr
            else:
                decision="ign-required";result=None;reason="summit-terrain-unavailable"
                pending.update(key(p) for p,z in zip(c.queries,c.values) if z is None)
        counts[decision]+=1
        records[ident]={"decision":decision,"reason":reason,"qualified":result is not None,"queries":len(c.queries)}
        return result,reason
    wm.witness=wrapped
    try:
        for shard in g["shards"]:
            plan=read(a.root/"shard-plan.json")
            a.shard=shard;a.plan=a.root/"shard-plan.json";a.regional_manifest=a.root/"regional-sources.json";a.regional_manifest_sha=REGIONS;a.source_sha=SOURCE;a.source=src
            keys=[tuple(map(int,x[1:].split("_"))) for x in plan["shards"][shard]]
            verified_regional_source(a,plan,keys)
            out=a.out/shard
            pack.build(src,out,shard,keys_override=keys,source_scope="national staged shard; not live",source_sha256=SOURCE,consolidated=True,discovery_witness=True,max_approaches=3,terrain_cache=old)
            actual=read(out/"summit-status.json");expected_status=read(a.demand/shard/"summit-status.json")
            assert set(actual)==set(expected_status)
            m=read(out/"manifest.json");assert set(m["packs"])==set(plan["shards"][shard])
            for owner,entry in m["packs"].items():
                f=out/(owner+".cwp")
                assert f.stat().st_size==entry["bytes"] and sha(f)==entry["sha256"]
    finally:
        wm.witness=original;old.close();new.close()
    with sqlite3.connect(a.demand/"demand.sqlite") as db:
        actual_keys=set(db.execute("select lat,lon from demand"))
    assert pending<=actual_keys
    with sqlite3.connect(a.out/"ign-pending.sqlite") as db:
        db.execute("create table demand(lat integer,lon integer,primary key(lat,lon))")
        db.executemany("insert into demand values (?,?)",sorted(pending))
    write(a.out/"summit-provenance.json",records)
    write(a.out/"report.json",{**g,"status":"hybrid-staged-not-certified","demandSha256":r["demandSha256"],"candidateSha256":NATIONAL_SHA,"ignSha256":sha(a.ign),"decisions":dict(counts),"pendingIGNCoordinates":len(pending),"pendingSha256":sha(a.out/"ign-pending.sqlite"),"publication":False})
    print("CW5_HYBRID_GROUP",g["id"],json.dumps(dict(counts)),len(pending),flush=True)
def aggregate(a):
    groups=batch_plan(a.root);counts=collections.Counter();pending=set()
    for g in groups:
        p=a.built/("CW5-hybrid-built-"+g["id"]);r=read(p/"report.json")
        assert all(r[k]==g[k] for k in g) and r["candidateSha256"]==NATIONAL_SHA
        assert sha(p/"ign-pending.sqlite")==r["pendingSha256"]
        with sqlite3.connect(p/"ign-pending.sqlite") as db:
            rows=set(db.execute("select lat,lon from demand"))
        assert len(rows)==r["pendingIGNCoordinates"];pending.update(rows);counts.update(r["decisions"])
    a.out.mkdir(parents=True,exist_ok=True)
    with sqlite3.connect(a.out/"ign-pending.sqlite") as db:
        db.execute("create table demand(lat integer,lon integer,primary key(lat,lon))")
        db.executemany("insert into demand values (?,?)",sorted(pending))
    report={"status":"hybrid-national-staged-not-certified","groups":len(groups),"decisions":dict(counts),"uniquePendingIGNCoordinates":len(pending),"pendingSha256":sha(a.out/"ign-pending.sqlite"),"publication":False,"frontierCertificationPending":True,"appQualificationPending":True}
    write(a.out/"hybrid-report.json",report)
    print("CW5_HYBRID_NATIONAL_STAGE",json.dumps(report),flush=True)
    # The existing strict gate still runs. Failure from unresolved altitude
    # is intentionally visible; artifacts retain all pending exact requests.
    qualify(a)
if __name__=="__main__":
    p=argparse.ArgumentParser();sub=p.add_subparsers(dest="command",required=True)
    for command,fields in [("prepare",("root","candidate","seed","terrain","demands","out")),("build",("root","catalogue","candidate","ign","demand","out")),("aggregate",("root","catalogue","built","out"))]:
        q=sub.add_parser(command)
        for f in fields:q.add_argument("--"+f,type=pathlib.Path,required=True)
        if command=="build":q.add_argument("--group",required=True)
    a=p.parse_args();globals()[a.command](a)
