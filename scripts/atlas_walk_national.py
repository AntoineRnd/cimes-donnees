"""National CW4 shard staging. Reuse the validated pilot graph and publisher.
No user location, no deployment, no writes to the live Grenoble snapshot.
All coordinates below are public city centres or deterministic grid cells.
"""
import argparse, json, math, os, pathlib, shutil, subprocess, tempfile
import atlas_walk_graph as graph
import atlas_walk_publish as publish

ROOT = pathlib.Path(__file__).resolve().parents[1]
STEP = 0.125
MAX_RADIUS = 12000
# 12 km request + 150 m client margin + allowance for <=2 km graph segments
# and a complete coarse tile beyond the requested rectangle.
PAD = 17500
BENCHMARKS = {
    "paris": ("ile-de-france", (48.8566, 2.3522)),
    "lyon": ("rhone-alpes", (45.7640, 4.8357)),
    "grenoble": ("rhone-alpes", (45.1885, 5.7245)),
    "quimper": ("bretagne", (47.9960, -4.1020)),
    "arcachon": ("aquitaine", (44.6580, -1.1680)),
    "voves": ("centre", (48.2713, 1.6256)),
    "besayes": ("rhone-alpes", (44.9648, 5.0800)),
}
def key(center):
    return tuple(math.floor(x / STEP) for x in center)
def shard_id(k):
    return f"s{k[0]}_{k[1]}"
def bounds(k):
    s,w=(v*STEP for v in k);n,e=s+STEP,w+STEP
    dy=PAD/110540
    dx=PAD/(111000*math.cos(math.radians(max(abs(s-dy),abs(n+dy)))))
    # Snap the outer extent to the finest grid; never round inwards.
    return [math.floor((s-dy)*200)/200,math.floor((w-dx)*200)/200,
            math.ceil((n+dy)*200)/200,math.ceil((e+dx)*200)/200]
def covers(box, center, radius):
    s,w,n,e=box;lat,lon=center
    dy=(radius+150)/110540;dx=(radius+150)/(111000*math.cos(math.radians(lat)))
    return s<=lat-dy and lat+dy<=n and w<=lon-dx and lon+dx<=e
def selftest():
    graph.selftest();publish.selftest()
    for lat in [41,44,48,51,51.25]:
        for lon in [-5.25,-1,0,2.25,9.75]:
            k=key((lat,lon));s,w=(v*STEP for v in k);box=bounds(k)
            for y in [s,s+STEP-1e-10]:
                for x in [w,w+STEP-1e-10]:
                    assert key((y,x))==k
                    assert covers(box,(y,x),MAX_RADIUS)
    for _,center in BENCHMARKS.values():assert covers(bounds(key(center)),center,MAX_RADIUS)
    print("Shard coverage and deterministic border ownership passed")
def plan(index,kind,center,radius,factor,max_tiles):
    names=publish.area(center,radius,factor)
    d=index["tiles"][kind]
    rows=[d[f"{y}_{x}"] for y,x in names if f"{y}_{x}" in d]
    count=sum(x[0] for x in rows);size=sum(x[1] for x in rows)
    # Match the CURRENT iPhone limits; flag failures, never silently truncate.
    return {"requested_tiles":len(names),"present_tiles":len(rows),"rows":count,
            "gzip_bytes":size,"fits_client":len(names)<=max_tiles and count<=250000 and size<=3000000
            and all(0<x[1]<=2000000 for x in rows)}
def check(index,center):
    assert covers(index["bounds"],center,MAX_RADIUS)
    result={
      "transit_12km":plan(index,"transit",center,12150,40,300),
      "places_12km":plan(index,"places",center,12150,40,300),
      "snap_100m":plan(index,"snap",center,100,200,24),
      "access_5km":plan(index,"access",center,5150,40,300),
    }
    result["total_verification_gzip"]=sum(result[k]["gzip_bytes"] for k in ("transit_12km","places_12km","snap_100m"))
    return result
def stage_catalogue(work,box):
    # The validated publisher currently looks in data/rhone-alpes/lieux.
    # Stage a bounded catalogue in that directory, without changing its code
    # or the real catalogue. Merge all 22 old administrative regions.
    s,w,n,e=box;places={}
    for f in sorted(ROOT.glob("data/*/lieux/*.json")):
        if f.name=="index.json":continue
        for p in json.loads(f.read_text()).get("elements",[]):
            lat,lon=p.get("lat"),p.get("lon")
            if isinstance(lat,(int,float)) and isinstance(lon,(int,float)) and s<=lat<=n and w<=lon<=e:
                pid=p["id"]
                if pid in places and (places[pid]["lat"],places[pid]["lon"])!=(lat,lon):
                    raise ValueError(f"Conflicting catalogue coordinates: {pid}")
                places[pid]=p
    d=work/"data/rhone-alpes/lieux";d.mkdir(parents=True)
    (d/"all-regions.json").write_text(json.dumps({"elements":list(places.values())},separators=(",",":")))
    return len(places)
def build(source,output,k,centers,source_label):
    box=bounds(k);s,w,n,e=box;ident=shard_id(k)
    output=output.resolve();output.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="cimes-walk-") as tmp:
        work=pathlib.Path(tmp)
        # Input MUST cover the whole padded shard. Regional inputs are
        # benchmarking only; national production uses the metropolitan PBF.
        cut=work/"shard.osm.pbf"
        margin=.025
        subprocess.run(["osmium","extract","-b",f"{w-margin},{s-margin},{e+margin},{n+margin}",
                        "-s","complete_ways",str(source),"-o",str(cut),"--overwrite"],check=True)
        version=f"{ident}-{os.environ.get('GITHUB_RUN_ID','local')}-{os.environ.get('GITHUB_RUN_ATTEMPT','1')}"
        graph.build(cut,work/"walk/v1",box,version)
        cut.unlink()
        count=stage_catalogue(work,box)
        # Reuse the exact CW4 codec, local snapping, r10 mask and access rules.
        publish.CENTERS=centers
        publish.main(work)
        staged=work/"walk/v4"
        index=json.loads((staged/"index.json").read_text())
        index["note"]="Public mapped pedestrian connectivity, not a guarantee of access. Staging only; snapshot-scoped identifiers."
        index["shard"]=ident
        index["core_bounds"]=[k[0]*STEP,k[1]*STEP,(k[0]+1)*STEP,(k[1]+1)*STEP]
        index["source_scope"]=source_label
        index["catalogue_commit"]=subprocess.check_output(["git","-C",str(ROOT),"rev-parse","HEAD"],text=True).strip()
        (staged/"index.json").write_text(json.dumps(index,separators=(",",":")))
        manifest_bytes=(staged/"index.json").stat().st_size
        reports={name:check(index,center) for name,center in centers.items()}
        # Also check each edge of the ownership core, not only the city center.
        cs,cw,cn,ce=index["core_bounds"]
        for name,center in {"sw":(cs,cw),"se":(cs,ce-1e-10),"nw":(cn-1e-10,cw),"ne":(cn-1e-10,ce-1e-10)}.items():
            reports["core_"+name]=check(index,center)
        report={"shard":ident,"core_bounds":index["core_bounds"],"bounds":box,
                "source_scope":source_label,"catalogue_count":count,
                "unattached":index["report"]["catalogue_without_attachment"],
                "file_count":sum(index["counts"].values()),"bytes":index["bytes"],
                "manifest_bytes":manifest_bytes,"manifest_fits_client":manifest_bytes<=800000,
                "centers":reports,"camp_diagnostics":index["report"]["centers"]}
        report["fits_current_client"]=report["manifest_fits_client"] and all(
            all(v["fits_client"] for v in x.values() if isinstance(v,dict)) for x in reports.values())
        print(json.dumps(report,indent=2),flush=True)
        (output/"report.json").write_text(json.dumps(report,indent=2))
        # One compressed archive for CI, not thousands of Git files.
        shutil.make_archive(str(output/ident),"gztar",staged)
        return report
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--selftest",action="store_true")
    p.add_argument("--benchmark",choices=BENCHMARKS)
    p.add_argument("--shard",nargs=2,type=int,metavar=("Y","X"))
    p.add_argument("--source",type=pathlib.Path)
    p.add_argument("--source-scope",choices=["regional-benchmark","metropolitan"],default="regional-benchmark")
    p.add_argument("--out",type=pathlib.Path,default=pathlib.Path("national-staging"))
    a=p.parse_args()
    if a.selftest:selftest();return
    if not a.source or not a.source.is_file() or bool(a.benchmark)==bool(a.shard):p.error("Provide source and exactly one benchmark or shard")
    if a.benchmark:
        _,center=BENCHMARKS[a.benchmark];k=key(center);centers={a.benchmark:center}
    else:
        if a.source_scope!="metropolitan":p.error("Arbitrary shard requires metropolitan source")
        k=tuple(a.shard);centers={"core_center":((k[0]+.5)*STEP,(k[1]+.5)*STEP)}
    build(a.source,a.out,k,centers,a.source_scope)
if __name__=="__main__":main()
