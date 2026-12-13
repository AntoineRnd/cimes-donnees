"""National CW5 shard driver, staged only.
Three distinct phases: exact public terrain demand; acquisition; offline pack
generation. Each shard uses the SAME frozen owner selection and source.
No live index generation or upload. National inventory/border audit is separate.
"""
import argparse,hashlib,json,pathlib,re,subprocess
import atlas_walk_partition as pack
import atlas_walk_national as national
from atlas_walk_cw5_terrain_cache import TerrainCache,TerrainDemand,gate
from atlas_walk_cw5_terrain_r2 import sha,validate
def selftest():
    from types import SimpleNamespace
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        root=pathlib.Path(d);plan_path=root/"plan.json";source=root/"region.pbf";manifest=root/"manifest.json"
        source.write_bytes(b"fixture")
        national_sha="a"*64;regional_sha=sha(source)
        plan={"sourceSha256":national_sha,"shards":{"g90_11":["s180_22"]}}
        plan_path.write_text(json.dumps(plan))
        region={"shards":["g90_11"],"bbox":[5.0,44.5,6.0,46.0],"bytes":source.stat().st_size,"sha256":regional_sha,"key":f"sources/osm/cw5-regions/v1/{national_sha}/r22_2/{regional_sha}.osm.pbf"}
        m={"schema":1,"status":"regional-source-inputs-not-certified","planSha256":sha(plan_path),"sourceSha256":national_sha,"marginMeters":15000,"strategy":"complete_ways","regions":{"r22_2":region}}
        manifest.write_text(json.dumps(m))
        a=SimpleNamespace(regional_manifest=manifest,regional_manifest_sha=sha(manifest),plan=plan_path,source_sha=national_sha,shard="g90_11",source=source)
        assert verified_regional_source(a,plan,[(180,22)])["region"]=="r22_2"
        for field,value in (("bbox",[5.5,45,5.75,45.25]),("sha256","b"*64)):
            invalid={**region,field:value};manifest.write_text(json.dumps({**m,"regions":{"r22_2":invalid}}));a.regional_manifest_sha=sha(manifest)
            try:verified_regional_source(a,plan,[(180,22)])
            except AssertionError:pass
            else:raise AssertionError("Invalid regional input accepted: "+field)
    print("CW5 regional source validation: real-format identifier, hash and halo checks OK")
def freeze_plan(index_path,out):
    index=json.loads(index_path.read_text())
    assert index["schema"]==5 and index["missing_inventory_count"]==0
    assert len(index["packs"])==1594 and len(set(index["empty"]))==136
    assert not set(index["packs"])&set(index["empty"])
    groups={}
    for owner in sorted(index["packs"]):
        assert re.fullmatch(r"s-?\d+_-?\d+",owner)
        y,x=map(int,owner[1:].split("_"))
        # Bounded 0.5° shards; actual cross-shard compatibility must be proved.
        g=(y//2,x//2);groups.setdefault(g,[]).append(owner)
    result={"schema":1,"status":"frozen-shard-plan-not-certified","baseIndexSha256":sha(index_path),"sourceSha256":index["source_sha256"],"empty":sorted(index["empty"]),"shards":{f"g{y}_{x}":ids for (y,x),ids in sorted(groups.items())}}
    assert sum(map(len,result["shards"].values()))==1594
    out.write_text(json.dumps(result,indent=2)+"\n")
    print("CW5_SHARD_PLAN",json.dumps({"shards":len(groups),"owners":1594,"empty":136,"sha256":sha(out)}))
def verified_regional_source(a,plan,keys):
    """Authenticate local regional bytes and their exact extraction envelope."""
    import math
    assert a.regional_manifest_sha and sha(a.regional_manifest)==a.regional_manifest_sha
    m=json.loads(a.regional_manifest.read_text())
    assert m["schema"]==1 and m["status"]=="regional-source-inputs-not-certified"
    assert m["planSha256"]==sha(a.plan) and m["sourceSha256"]==a.source_sha
    assert m["marginMeters"]>=15000 and m["strategy"]=="complete_ways"
    rows=[(ident,r) for ident,r in m["regions"].items() if a.shard in r["shards"]]
    assert len(rows)==1
    ident,r=rows[0]
    assert re.fullmatch(r"r-?\d+_-?\d+",ident) and re.fullmatch(r"[a-f0-9]{64}",r["sha256"])
    assert r["key"]==f"sources/osm/cw5-regions/v1/{a.source_sha}/{ident}/{r['sha256']}.osm.pbf"
    assert a.source.stat().st_size==r["bytes"] and sha(a.source)==r["sha256"]
    s=min(pack.bounds(k)[0] for k in keys);w=min(pack.bounds(k)[1] for k in keys)
    n=max(pack.bounds(k)[2] for k in keys);e=max(pack.bounds(k)[3] for k in keys)
    dy=pack.HALO/110540;dx=pack.HALO/(111000*math.cos(math.radians(n+dy)))
    rw,rs,reast,rn=r["bbox"]
    assert rw<=w-dx-.02 and rs<=s-dy-.02 and reast>=e+dx+.02 and rn>=n+dy+.02,"regional source does not cover requested extraction"
    return {"regionalSourceSha256":r["sha256"],"regionalManifestSha256":a.regional_manifest_sha,"region":ident}
def generate(a):
    plan=json.loads(a.plan.read_text())
    assert plan["status"]=="frozen-shard-plan-not-certified"
    assert plan["sourceSha256"]==a.source_sha
    rev=subprocess.check_output(["git","-C",str(a.catalogue),"rev-parse","HEAD"],text=True).strip()
    assert rev==a.catalogue_commit
    national.ROOT=a.catalogue.resolve()
    keys=[tuple(map(int,x[1:].split("_"))) for x in plan["shards"][a.shard]]
    provenance={}
    if a.regional_manifest:
        provenance=verified_regional_source(a,plan,keys)
    else:
        assert not a.regional_manifest_sha and sha(a.source)==a.source_sha
    if a.command=="demand":
        cache=TerrainDemand(a.db)
    else:
        assert a.terrain_sha and sha(a.db)==a.terrain_sha
        validate(a.db);cache=TerrainCache(a.db)
    try:
        result=pack.build(a.source,a.out,a.shard,keys_override=keys,source_scope="national staged shard; not live",source_sha256=a.source_sha,consolidated=True,discovery_witness=True,max_approaches=3,terrain_cache=cache,terrain_demand_only=a.command=="demand")
    finally:cache.close()
    if a.command=="build":
        assert set(result["packs"])==set(plan["shards"][a.shard])
        statuses=json.loads((a.out/"summit-status.json").read_text())
        print("CW5_SHARD_SUMMIT_STATUS",json.dumps({"shard":a.shard,"counts":dict(__import__("collections").Counter(statuses.values()))}))
        print("CW5_SHARD_PROVENANCE",json.dumps({"shard":a.shard,"planSha256":sha(a.plan),"catalogueCommit":rev,"sourceSha256":a.source_sha,"terrainSha256":a.terrain_sha,"notLive":True,**provenance}))
def acquire(a):
    from atlas_walk_cw5_discovery_audit import terrain
    demand=TerrainDemand(a.demand);cache=TerrainCache(a.db)
    count=0
    try:
        for batch in demand.batches():
            cache.acquire(batch,terrain);count+=len(batch)
            if count%2000==0:print("CW5_TERRAIN_DEMAND_PROCESSED",count,flush=True)
    finally:demand.close();cache.close()
    print("CW5_TERRAIN_ACQUISITION_COMPLETE",json.dumps({"requested":count,"snapshotSha256":sha(a.db),"validRows":validate(a.db)}))
def aggregate(a):
    plan=json.loads(a.plan.read_text());statuses={}
    for shard in plan["shards"]:
        f=a.out/shard/"summit-status.json"
        if not f.exists():raise ValueError("Missing summit inventory for "+shard)
        rows=json.loads(f.read_text())
        if set(rows)&set(statuses):raise ValueError("Duplicate summit owner")
        statuses.update(rows)
    expected=set(json.loads(a.inventory.read_text()))
    if set(statuses)!=expected:raise ValueError("Summit inventory mismatch")
    result=gate(statuses);print("CW5_NATIONAL_ALTITUDE_GATE",json.dumps(result))
    if not result["passes"]:raise SystemExit("Altitude gate failed; retry missing only")
if __name__=="__main__":
    p=argparse.ArgumentParser();sub=p.add_subparsers(dest="command",required=True)
    sub.add_parser("selftest")
    f=sub.add_parser("plan");f.add_argument("--index",type=pathlib.Path,required=True);f.add_argument("--out",type=pathlib.Path,required=True)
    for command in ("demand","build"):
        f=sub.add_parser(command)
        for arg in ("plan","source","catalogue","db","out"):f.add_argument("--"+arg,type=pathlib.Path,required=True)
        for arg in ("shard","source-sha","catalogue-commit"):f.add_argument("--"+arg,required=True)
        f.add_argument("--terrain-sha")
        f.add_argument("--regional-manifest",type=pathlib.Path)
        f.add_argument("--regional-manifest-sha")
    f=sub.add_parser("acquire");f.add_argument("--db",type=pathlib.Path,required=True);f.add_argument("--demand",type=pathlib.Path,required=True)
    f=sub.add_parser("gate")
    for arg in ("plan","out","inventory"):f.add_argument("--"+arg,type=pathlib.Path,required=True)
    a=p.parse_args()
    if a.command=="selftest":selftest()
    elif a.command=="plan":freeze_plan(a.index,a.out)
    elif a.command=="acquire":acquire(a)
    elif a.command=="gate":aggregate(a)
    else:generate(a)
