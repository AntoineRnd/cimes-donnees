"""CW5 national staging, never an automatic production publication.

All packs in a release must share the same source SHA-256 and catalogue commit.
The first gate compares adjacent packs built independently and together.
A geographic inventory is not evidence that a national graph is complete.
"""
import argparse, hashlib, json, math, pathlib, re, subprocess, time
from shapely.geometry import shape, box
from shapely.ops import unary_union
import atlas_walk_partition as cw5
import atlas_walk_national as catalogue
import atlas_walk_cw5_batch_plan as batch_plan

METRO=(-6.0,41.0,10.0,52.0)
PAIR=((180,22),(180,23)) # Grenoble / La Morte, public geography only.
def digest(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def save(p,v):
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(v,ensure_ascii=False,separators=(",",":"))+"\n")
def geometry(path):
    j=json.loads(path.read_text())
    if j["type"]=="FeatureCollection":g=unary_union([shape(f["geometry"]) for f in j["features"] if f.get("geometry")])
    elif j["type"]=="Feature":g=shape(j["geometry"])
    else:g=shape(j)
    g=g.intersection(box(*METRO))
    if g.is_empty or not g.is_valid:raise ValueError("Invalid metropolitan extraction boundary")
    return g
def inventory(path):
    g=geometry(path);w,s,e,n=g.bounds
    result={}
    for y in range(math.floor(s*4),math.floor(n*4)+1):
        for x in range(math.floor(w*4),math.floor(e*4)+1):
            b=box(x/4,y/4,(x+1)/4,(y+1)/4)
            if g.intersects(b):result[cw5.name((y,x))]={"bounds":cw5.bounds((y,x)),"extract_boundary":not g.covers(b)}
    assert len(result)>100 and cw5.name(cw5.key((42.15,9.0))) in result # Corsica
    return {"schema":5,"status":"inventory-only","scope":"metropolitan extract (including Corsica)","boundary_sha256":digest(path),"pack_count":len(result),"packs":result}
def parse_id(v):
    if not re.fullmatch(r"s-?\d{1,4}_-?\d{1,4}",v):raise ValueError("Invalid pack ID")
    y,x=map(int,v[1:].split("_"))
    return y,x
def stage(source,sha,keys,output,inv,cat_commit):
    keys=sorted(set(keys))
    if not keys or len(keys)>16:raise ValueError("Batch must contain 1–16 packs")
    if max(k[0] for k in keys)-min(k[0] for k in keys)>3 or max(k[1] for k in keys)-min(k[1] for k in keys)>3:raise ValueError("Packs must fit one 1-degree batch")
    if any(cw5.name(k) not in inv["packs"] for k in keys):raise ValueError("Pack not in extract inventory")
    started=time.monotonic()
    report=cw5.build(source,output,"metropole-stage",keys_override=keys,source_scope="single metropolitan source; staged, not certified for production",source_sha256=sha)
    for k,row in report["packs"].items():
        file=output/row["file"]
        assert file.stat().st_size==row["bytes"] and digest(file)==row["sha256"]
        assert k in inv["packs"]
    report["source_sha256"]=sha
    report["catalogue_commit"]=cat_commit
    report["boundary_sha256"]=inv["boundary_sha256"]
    report["status"]="staged-not-live"
    report["report"]["elapsed_seconds"]=round(time.monotonic()-started,2)
    save(output/"manifest.json",report)
    return report
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--boundary",required=True,type=pathlib.Path)
    p.add_argument("--out",required=True,type=pathlib.Path)
    p.add_argument("--source",type=pathlib.Path)
    p.add_argument("--source-sha256")
    p.add_argument("--catalogue",type=pathlib.Path)
    p.add_argument("--catalogue-commit")
    p.add_argument("--mode",choices=["inventory","preflight","batch"],default="inventory")
    p.add_argument("--packs",nargs="*",default=[])
    p.add_argument("--lot",help="Canonical lot identifier from the national inventory")
    a=p.parse_args()
    inv=inventory(a.boundary)
    save(a.out/"inventory.json",inv)
    print("Inventory:",inv["pack_count"],"packs; scope:",inv["scope"],flush=True)
    if a.mode=="inventory":return
    if not a.source or not a.source.is_file() or not re.fullmatch(r"[a-f0-9]{64}",a.source_sha256 or "") or not a.catalogue or not re.fullmatch(r"[a-f0-9]{40}",a.catalogue_commit or ""):
        p.error("A source, pinned source digest and catalogue commit are required")
    catalogue.ROOT=a.catalogue.resolve()
    actual=subprocess.check_output(["git","-C",str(catalogue.ROOT),"rev-parse","HEAD"],text=True).strip()
    if actual!=a.catalogue_commit:raise ValueError("Catalogue checkout mismatch")
    if a.mode=="batch":
        if a.lot:
            if a.packs:p.error("Use either --lot or --packs, not both")
            matches=[l for l in batch_plan.plan(inv)["lots"] if l["id"]==a.lot]
            if len(matches)!=1:p.error("Unknown lot identifier")
            # Produce one owner at a time; all use the same local immutable source.
            # This bounds the graph-building memory, including large urban lots.
            manifests=[]
            for ident in matches[0]["packs"]:
                target=a.out/"owners"/ident
                stage(a.source,a.source_sha256,[parse_id(ident)],target,inv,actual)
                manifests.append(str(target/"manifest.json"))
            save(a.out/"lot.json",{"status":"staged-not-live","id":a.lot,"manifests":manifests,"pack_count":len(manifests)})
        else:
            stage(a.source,a.source_sha256,[parse_id(x) for x in a.packs],a.out/"batch",inv,actual)
        return
    cw5.selftest()
    combined=stage(a.source,a.source_sha256,PAIR,a.out/"together",inv,actual)
    comparisons={}
    for k in PAIR:
        ident=cw5.name(k)
        isolated=stage(a.source,a.source_sha256,[k],a.out/"isolated"/ident,inv,actual)
        c=combined["packs"][ident];i=isolated["packs"][ident]
        comparisons[ident]={"same_pack":c["sha256"]==i["sha256"],"combined_bytes":c["bytes"],"isolated_bytes":i["bytes"],
            "different_blocks":sorted(k for k in set(c["blocks"])|set(i["blocks"]) if c["blocks"].get(k,{}).get("sha256")!=i["blocks"].get(k,{}).get("sha256"))}
    ok=all(row["same_pack"] for row in comparisons.values())
    result={"schema":5,"status":"pass" if ok else "fail","source_sha256":a.source_sha256,"catalogue_commit":actual,
            "inventory_pack_count":inv["pack_count"],"comparisons":comparisons,
            "total_pack_bytes":sum(row["bytes"] for row in combined["packs"].values()),
            "combined_elapsed_seconds":combined["report"]["elapsed_seconds"],
            "note":"Two-pack canonical ownership qualification only; national production remains disabled."}
    save(a.out/"preflight.json",result);print(json.dumps(result,indent=2),flush=True)
    if not ok:raise SystemExit("CW5 independent pack reproducibility failed")
if __name__=="__main__":main()
