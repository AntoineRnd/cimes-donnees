"""Fixed inter-region source parity sample, separate from the independent app holdout.
Draw before reading any extract or graph. Compare same owner built from both
overlapping sources; no fallback or exclusion after observing results."""
import argparse,hashlib,json,math,pathlib,subprocess
import atlas_walk_partition as pack
import atlas_walk_national as national
from atlas_walk_cw5_terrain_r2 import client,sha
import os
SEED="CIMES-CW5-inter-region-border-v1-2026-12-13"
# Geographic boxes are deliberately approximate strata, not elevation/coast classifiers.
MOUNTAIN=[(42,0,43.5,3.2),(43.5,5,46.6,7.8),(45.5,2,46.5,4),(46,5.5,48,7.5),(47.5,6.5,49,8)]
COAST=[(47,-5.5,49.8,-1),(46,-3,47.5,-.5),(43,-2,46.5,-.7),(42,3,44,7.8),(49,-2,51.2,2.7),(41,8,43.2,10)]
def zone(y,x):
    lat,lon=(y+.5)/4,(x+.5)/4
    def inside(boxes):return any(s<=lat<=n and w<=lon<=e for s,w,n,e in boxes)
    return "mountain" if inside(MOUNTAIN) else "coastal" if inside(COAST) else "other"
def draw(plan,manifest):
    owner_region={o:r for r,row in manifest["regions"].items() for s in row["shards"] for o in plan["shards"][s]}
    assert len(owner_region)==1594
    candidates=[]
    for o,r in sorted(owner_region.items()):
        y,x=map(int,o[1:].split("_"))
        for dy,dx in [(0,1),(1,0)]:
            p=f"s{y+dy}_{x+dx}";rr=owner_region.get(p)
            if rr and rr!=r:
                candidates.append({"owner":o,"neighbor":p,"regions":[r,rr],"stratum":zone(y,x)})
    # A regional margin cannot cover the full neighboring quarter-degree owner.
    # Compare each actual owner from its own region against the same national source.
    # Do not require a foreign region to contain the entire neighboring owner.
    chosen=[];used=set()
    for category,count in [("mountain",7),("coastal",7),("other",6)]:
        rows=sorted((r for r in candidates if r["stratum"]==category),key=lambda r:hashlib.sha256((SEED+r["owner"]+r["neighbor"]).encode()).hexdigest())
        for r in rows:
            if r["owner"] in used:continue
            chosen.append(r);used.add(r["owner"])
            if sum(q["stratum"]==category for q in chosen)==count:break
        assert sum(q["stratum"]==category for q in chosen)==count,category
    return {"seed":SEED,"status":"frozen-before-graph","cases":chosen}
def compare(a):
    plan=json.loads(a.plan.read_text());manifest=json.loads(a.manifest.read_text())
    assert sha(a.plan)==manifest["planSha256"] and sha(a.manifest)==a.manifest_sha
    sample=json.loads(a.sample.read_text());assert sample==draw(plan,manifest)
    assert sha(a.source)==manifest["sourceSha256"]
    national.ROOT=a.catalogue.resolve();a.out.mkdir(parents=True,exist_ok=True)
    s3=client();bucket=os.environ["R2_BUCKET"];reports=[]
    assert 0<=a.batch<4
    assert 0<=a.group<5
    batch_cases=sample["cases"][a.batch*5:(a.batch+1)*5]
    batch_expected={(c["owner"],c["neighbor"],o,r) for c in batch_cases for o,r in zip([c["owner"],c["neighbor"]],c["regions"])}
    cases=batch_cases[a.group:a.group+1]
    expected={(c["owner"],c["neighbor"],o,r) for c in cases for o,r in zip([c["owner"],c["neighbor"]],c["regions"])}
    rowkey=lambda r:(r["owner"],r["neighbor"],r["testedOwner"],r["testedRegion"])
    if a.previous and a.previous.is_file():
        reports=json.loads(a.previous.read_text())
        assert len({rowkey(r) for r in reports})==len(reports) and all(rowkey(r) in batch_expected and r["blocks"]>0 and not r["changed"] for r in reports)
        reports=[r for r in reports if rowkey(r) in expected]
        (a.out/"report.json").write_text(json.dumps(reports,indent=2))
    seen={rowkey(r) for r in reports}
    for case in cases:
      for owner,region_id in zip([case["owner"],case["neighbor"]],case["regions"]):
        if (case["owner"],case["neighbor"],owner,region_id) in seen:continue
        k=tuple(map(int,owner[1:].split("_")));region=manifest["regions"][region_id]
        dest=a.out/"region.osm.pbf";s3.download_file(bucket,region["key"],str(dest))
        assert sha(dest)==region["sha256"] and dest.stat().st_size==region["bytes"]
        common=dict(keys_override=[k],source_scope="national staged shard; not live",source_sha256=manifest["sourceSha256"],consolidated=True,reference_ids=set())
        A=pack.build(a.source,a.out/"national",owner,**common)["packs"][owner]["blocks"]
        B=pack.build(dest,a.out/"regional",owner,**common)["packs"][owner]["blocks"]
        labels={x for x in set(A)|set(B) if x=="links" or x=="access" or x.startswith("snap_")}
        changed=sorted(x for x in labels if A.get(x,{}).get("sha256")!=B.get(x,{}).get("sha256"))
        assert {"links","access"}<=labels
        # Empty owned graphs are legitimate only when both independently verified
        # sources agree. Any absent or changed snap block still fails parity.
        if not any(x.startswith("snap_") for x in labels):
            assert all(B[x]["count"]==A[x]["count"]==0 for x in ("links","access")), "Missing snaps on nonempty graph"
        row={**case,"testedOwner":owner,"testedRegion":region_id,"blocks":len(labels),"changed":changed};reports.append(row)
        print("CW5_INTER_REGION_PARITY",json.dumps(row),flush=True)
        (a.out/"report.json").write_text(json.dumps(reports,indent=2))
        dest.unlink()
        import shutil
        shutil.rmtree(a.out/"national");shutil.rmtree(a.out/"regional")
    assert len(reports)==2 and {rowkey(r) for r in reports}==expected and all(not r["changed"] for r in reports),"inter-region parity failed"
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("command",choices=["freeze","compare"])
    for arg in ("plan","manifest","sample"):p.add_argument("--"+arg,type=pathlib.Path,required=True)
    p.add_argument("--previous",type=pathlib.Path);p.add_argument("--manifest-sha",required=True);p.add_argument("--batch",type=int,default=0);p.add_argument("--group",type=int,required=True)
    for arg in ("source","catalogue","out"):p.add_argument("--"+arg,type=pathlib.Path)
    a=p.parse_args()
    if a.command=="freeze":
        assert sha(a.manifest)==a.manifest_sha
        manifest=json.loads(a.manifest.read_text());assert sha(a.plan)==manifest["planSha256"]
        result=draw(json.loads(a.plan.read_text()),manifest)
        a.sample.write_text(json.dumps(result,indent=2)+"\n")
        print("CW5_INTER_REGION_SAMPLE",sha(a.sample),len(result["cases"]))
    else:compare(a)
