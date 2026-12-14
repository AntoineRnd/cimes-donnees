"""Resumable CW5 national staging, using qualified immutable pilot inputs.
All outputs are test artifacts, never a live index."""
import argparse,collections,hashlib,json,math,os,pathlib,sqlite3,subprocess,sys
from atlas_walk_cw5_terrain_cache import MODEL,TerrainCache,TerrainDemand,gate
from atlas_walk_cw5_terrain_r2 import sha,validate,restore,upload
PILOTS={"g90_11","g96_3","g97_4"}
SOURCE="bafdc4bc0c4fe7e33a9bc80ac8e55bdc075d84a3ae45624fbaae08da12ffd05a"
PLAN="d436b6609b8008006a704c52752f758958218782e7e202be28ce49890f1c9f28"
REGIONS="931aa0b6a7a6f350e9b0354a58b30eb7b4db889dd9ee793d3d7b94a80a9f2687"
CATALOGUE="c5fe684ba97e2607b8fba6da49b236f182834879"
SEED="4d160678966fbd09ac091fc43435cfb319e27e69658c3800a5a83d913bc5b34d"
def read(path):return json.loads(path.read_text())
def write(path,o):path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(o,sort_keys=True,separators=(",",":"))+"\n")
def inputs(root):
    p=root/"shard-plan.json";m=root/"regional-sources.json"
    assert sha(p)==PLAN and sha(m)==REGIONS
    plan,regions=read(p),read(m)
    assert plan["sourceSha256"]==SOURCE and regions["sourceSha256"]==SOURCE and regions["planSha256"]==PLAN
    assert len(plan["shards"])==428 and sum(map(len,plan["shards"].values()))==1594
    assert len(set(plan["empty"]))==136
    assert len(set(x for s in plan["shards"].values() for x in s))==1594
    assert sorted(s for v in regions["regions"].values() for s in v["shards"])==sorted(plan["shards"])
    return plan,regions
def batch_plan(root):
    plan,regions=inputs(root);groups=[]
    for region,r in sorted(regions["regions"].items()):
        shards=sorted(set(r["shards"])-PILOTS)
        for i in range(0,len(shards),4):
            groups.append({"id":region+"-"+str(i//4),"region":region,"shards":shards[i:i+4]})
    assert len(groups)<=256 and sorted(s for g in groups for s in g["shards"])==sorted(set(plan["shards"])-PILOTS)
    return groups
def select(root,group):
    rows=[g for g in batch_plan(root) if g["id"]==group];assert len(rows)==1
    return rows[0]
def cmd(*args):
    subprocess.run([sys.executable,*map(str,args)],check=True)
def source(root,g,path):
    if not path.exists():
        cmd("scripts/cw5-regional-sources.py","restore","--manifest",root/"regional-sources.json","--manifest-sha",REGIONS,"--shard",g["shards"][0],"--target",path)
    return path
def generate(root,g,catalogue,sourcefile,shard,phase,db,out):
    args=["scripts/atlas_walk_cw5_national_candidate.py",phase,"--plan",root/"shard-plan.json","--source",sourcefile,"--source-sha",SOURCE,"--regional-manifest",root/"regional-sources.json","--regional-manifest-sha",REGIONS,"--catalogue",catalogue,"--catalogue-commit",CATALOGUE,"--shard",shard,"--db",db,"--out",out]
    if phase=="build":args+=["--terrain-sha",sha(db)]
    cmd(*args)
def validate_demand(root,g):
    r=read(root/"report.json");db=root/"demand.sqlite"
    assert all(r[k]==g[k] for k in g)
    assert r["status"]=="demand-only-not-certified" and sha(db)==r["demandSha256"]
    with sqlite3.connect(db.resolve().as_uri()+"?mode=ro",uri=True) as c:
        assert c.execute("pragma quick_check").fetchall()==[("ok",)]
        assert c.execute("select count(*) from demand").fetchone()[0]==r["coordinates"]
    seen=set()
    for shard in g["shards"]:
        st=read(root/shard/"summit-status.json")
        assert isinstance(st,dict) and set(st.values())<={"qualified","no-path","access-excluded","altitude-missing"}
        assert not seen.intersection(st)
        seen.update(st)
    return r
def demand(a):
    g=select(a.root,a.group);a.out.mkdir(parents=True,exist_ok=True)
    if a.previous and (a.previous/"report.json").is_file():
        try:report=validate_demand(a.previous,g)
        except (AssertionError,OSError,KeyError,ValueError,sqlite3.Error) as e:
            print("CW5_PREVIOUS_DEMAND_REJECTED",g["id"],repr(e),flush=True)
        else:
            import shutil
            shutil.copytree(a.previous,a.out,dirs_exist_ok=True)
            print("CW5_NATIONAL_DEMAND_REUSED",g["id"],report["coordinates"],flush=True)
            return
    src=source(a.root,g,a.out.parent/"region.osm.pbf")
    db=a.out/"demand.sqlite";TerrainDemand(db).close()
    for shard in g["shards"]:
        d=a.out/shard
        if not (d/"summit-status.json").exists():generate(a.root,g,a.catalogue,src,shard,"demand",db,d)
    with sqlite3.connect(db) as c:
        assert c.execute("pragma quick_check").fetchall()==[("ok",)]
        n=c.execute("select count(*) from demand").fetchone()[0]
    write(a.out/"report.json",{**g,"demandSha256":sha(db),"coordinates":n,"status":"demand-only-not-certified"})
    print("CW5_NATIONAL_DEMAND",g["id"],n,flush=True)
def acquire(a):
    from atlas_walk_cw5_discovery_audit import terrain
    g=select(a.root,a.group);r=read(a.demand/"report.json")
    assert all(r[k]==g[k] for k in g) and sha(a.demand/"demand.sqlite")==r["demandSha256"]
    a.out.mkdir(parents=True,exist_ok=True);db=a.out/"terrain.sqlite"
    if not db.exists():restore(SEED,db)
    d=TerrainDemand(a.demand/"demand.sqlite");c=TerrainCache(db);n=0
    try:
        for batch in d.batches():
            c.acquire(batch,terrain);n+=len(batch)
            if n%2000==0:print("CW5_NATIONAL_TERRAIN_PROGRESS",g["id"],n,flush=True)
    finally:d.close();c.close()
    with sqlite3.connect(a.demand/"demand.sqlite") as c:
        c.execute("attach database ? as cache",(str(db),))
        missing=c.execute("select count(*) from demand d left join cache.terrain t on t.lat=d.lat and t.lon=d.lon and t.model=? where t.z is null",(MODEL,)).fetchone()[0]
    assert n==r["coordinates"]
    write(a.out/"report.json",{**g,"demandSha256":r["demandSha256"],"coordinates":n,"missing":missing,"snapshot":upload(db),"status":"terrain-staged-not-certified"})
    print("CW5_NATIONAL_TERRAIN",g["id"],n,missing,flush=True)
def build(a):
    g=select(a.root,a.group);r=read(a.terrain/"report.json");d=read(a.demand/"report.json")
    db=a.terrain/"terrain.sqlite"
    assert all(r[k]==g[k] for k in g) and r["demandSha256"]==d["demandSha256"] and sha(db)==r["snapshot"]["sha256"]
    validate(db);a.out.mkdir(parents=True,exist_ok=True)
    src=source(a.root,g,a.out.parent/"region.osm.pbf")
    for shard in g["shards"]:
        out=a.out/shard
        generate(a.root,g,a.catalogue,src,shard,"build",db,out)
        actual=read(out/"summit-status.json");expected=read(a.demand/shard/"summit-status.json")
        assert set(actual)==set(expected),shard
    write(a.out/"report.json",{**g,"terrainSha256":sha(db),"status":"built-not-certified"})
    print("CW5_NATIONAL_BUILD",g["id"],flush=True)
def qualify(a):
    plan,_=inputs(a.root);statuses={};packs={};expected={}
    for f in sorted(a.catalogue.glob("data/*/lieux/*.json")):
        if f.name=="index.json":continue
        for p in read(f).get("elements",[]):
            if (p.get("t") or p.get("c"))!="sommet":continue
            y,x=p.get("lat"),p.get("lon")
            if not isinstance(y,(int,float)) or not isinstance(x,(int,float)):continue
            owner=f"s{math.floor(y*4)}_{math.floor(x*4)}"
            if p["id"] in expected:assert expected[p["id"]]==owner,p["id"]
            expected[p["id"]]=owner
    owners=set(o for s in plan["shards"].values() for o in s)
    outside={k:v for k,v in expected.items() if v not in owners}
    expected={k:v for k,v in expected.items() if v in owners}
    seen_shards=set()
    for shard,owner_ids in sorted(plan["shards"].items()):
        rows=list(a.built.rglob(shard+"/manifest.json"))+list(a.built.glob("CW5-pilot-built-"+shard+"-not-certified/manifest.json"))
        assert len(rows)==1,(shard,rows)
        path=rows[0];m=read(path);assert m["schema"]==5 and m["report"]["source_sha256"]==SOURCE
        assert set(m["packs"])==set(owner_ids)
        st=read(path.parent/"summit-status.json");assert not set(st)&set(statuses)
        assert set(st)=={k for k,v in expected.items() if v in owner_ids},shard
        statuses.update(st);seen_shards.add(shard)
        for owner,p in m["packs"].items():
            f=path.parent/(owner+".cwp");assert f.stat().st_size==p["bytes"]
            assert owner not in packs;packs[owner]={**p,"verifiedSha256":sha(f)}
    assert seen_shards==set(plan["shards"]) and set(packs)==owners and set(statuses)==set(expected)
    result=gate(statuses)
    report={**result,"shards":len(seen_shards),"packs":len(packs),"outsideFrozenOwners":outside,"sourceSha256":SOURCE,"catalogueCommit":CATALOGUE,"status":"national-build-inventory-checked-not-live","frontierCertificationPending":True,"appQualificationPending":True,"publication":False}
    write(a.out/"report.json",report);write(a.out/"pack-inventory.json",packs);write(a.out/"summit-status.json",statuses)
    print("CW5_NATIONAL_GATE",json.dumps(report),flush=True)
    assert result["passes"] and not outside,"Altitude or independent owner inventory gate failed"
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("phase",choices=["plan","demand","acquire","build","qualify"]);p.add_argument("--root",type=pathlib.Path,required=True);p.add_argument("--group");p.add_argument("--catalogue",type=pathlib.Path);p.add_argument("--demand",type=pathlib.Path);p.add_argument("--terrain",type=pathlib.Path);p.add_argument("--built",type=pathlib.Path);p.add_argument("--out",type=pathlib.Path);p.add_argument("--previous",type=pathlib.Path)
    a=p.parse_args()
    if a.phase=="plan":print(json.dumps({"include":batch_plan(a.root)},separators=(",",":")))
    else:globals()[a.phase](a)
