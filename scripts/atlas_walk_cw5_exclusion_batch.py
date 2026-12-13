"""Batch local read-only CW5 diagnostics on a verified national snapshot.
No graph rebuilding, publishing, inferred paths or personal coordinates.
"""
import argparse, hashlib, json, math, pathlib, re, subprocess
from atlas_walk_cw5_exclusion_diagnostic import audit, MAX_BYTES

def write(path, obj):
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False)+"\n")

def merged_boxes(boxes):
    """Cover overlapping windows with disjoint rectangles; never drop coverage."""
    pending=[list(b) for b in boxes]
    result=[]
    while pending:
        b=pending.pop()
        for i,c in enumerate(pending):
            if b[0]<=c[2] and c[0]<=b[2] and b[1]<=c[3] and c[1]<=b[3]:
                pending.pop(i)
                pending.append([min(b[0],c[0]),min(b[1],c[1]),max(b[2],c[2]),max(b[3],c[3])])
                break
        else:
            result.append(b)
    return result

def extract_one(source, target, region_args):
    # One complete_ways extraction at a time: ID bitmap allocation scales with
    # the number of simultaneous extracts, not just the geographic area.
    print("Extracting",target.name,flush=True)
    subprocess.run(["/usr/bin/time","-v","osmium","extract","-s","complete_ways",
                    *region_args,"-o",str(target),"--overwrite",str(source)],check=True)
    print("Extract bytes",target.stat().st_size,flush=True)

def main(source, fixtures, output):
    spec=json.loads(fixtures.read_text())
    output.mkdir(parents=True, exist_ok=True)
    with source.open("rb") as f:
        sha=hashlib.file_digest(f,"sha256").hexdigest()
    if sha!=spec["source_sha256"]:
        raise ValueError("National snapshot SHA-256 mismatch; no substitute accepted")
    cases=spec["cases"]
    if not 1<=len(cases)<=20 or len({c["id"] for c in cases})!=len(cases):
        raise ValueError("Invalid benchmark count or duplicate labels")
    extracts=output/"extracts"
    extracts.mkdir(exist_ok=True)
    config={"directory":str(extracts.resolve()),"extracts":[]}
    for c in cases:
        name=c["id"]
        lat,lon=c["center"]
        if not re.fullmatch(r"[a-z0-9-]+",name) or not (41<=lat<=52 and -6<=lon<=10):
            raise ValueError("Unexpected public benchmark")
        # A 3 km halo around the 250 m diagnostic area reduces boundary artefacts.
        # Complete ways retain referenced nodes, but very long crossing ways without
        # any node in this halo are not guaranteed to be present.
        dy=3250/110540
        dx=3250/(111000*math.cos(math.radians(lat)))
        config["extracts"].append({"output":name+".osm.pbf","bbox":[lon-dx,lat-dy,lon+dx,lat+dy]})
    config_path=output/"extract-config.json"
    write(config_path,config)
    # First create one reference-complete regional superset of every probe.
    # A second extraction for each original bbox preserves the per-case
    # extraction semantics and original OSM IDs. No all-France graph is built.
    boxes=merged_boxes([item["bbox"] for item in config["extracts"]])
    polygons=[]
    for x1,y1,x2,y2 in boxes:
        polygons.append([[[x1,y1],[x2,y1],[x2,y2],[x1,y2],[x1,y1]]])
    union_polygon=output/"union.geojson"
    write(union_polygon,{"type":"Feature","properties":{},"geometry":{"type":"MultiPolygon","coordinates":polygons}})
    union=output.parent/"cw5-probe-union.osm.pbf"
    extract_one(source,union,["--polygon",str(union_polygon)])
    rows=[]
    for c,item in zip(cases,config["extracts"]):
        path=extracts/(c["id"]+".osm.pbf")
        extract_one(union,path,["--bbox",",".join(str(x) for x in item["bbox"])])
        with path.open("rb") as f:
            local_sha=hashlib.file_digest(f,"sha256").hexdigest()
        result=audit(path,local_sha,{c["id"]:c["center"]})
        windows=result["centers"][c["id"]]
        near=windows[100]["counts"].get("allowed",0)
        if result["missing_geometry_occurrences_unassigned"]:
            comparison="incomplete-geometry-review"
        elif c["previous"]=="no-segment-within-100m" and near:
            comparison="source-admitted-nearby-check-pack-and-snap"
        elif c["previous"]=="no-segment-within-100m":
            comparison="no-admitted-source-segment-in-local-window"
        else:
            comparison="requires-connectivity-or-album-evidence"
        rows.append({**c,"comparison":comparison,"diagnostic":result})
        print(c["id"],comparison,json.dumps(windows[100],ensure_ascii=False),flush=True)
        write(output/"checkpoint.json",{"status":"partial-diagnostic-not-certified","source_sha256":sha,"completed":len(rows),"expected":len(cases),"cases":rows})
    write(output/"report.json",{"status":"diagnostic-not-certified","source_snapshot":spec["source_snapshot"],"source_sha256":sha,"historical_audit_run":spec["audit_run"],"scope":"16 fixed public/synthetic probes; historical audit versus raw predicate, not packed graph parity; complete-way 3.25km halo","cases":rows})
    union.unlink()
    total=sum(p.stat().st_size for p in extracts.glob("*.osm.pbf"))
    print("Local extract total bytes:",total,flush=True)
    if total>256*1024*1024:
        # Keep report, avoid an unexpectedly large artifact.
        for path in extracts.glob("*.osm.pbf"):
            path.unlink()

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--source",type=pathlib.Path,required=True)
    p.add_argument("--fixtures",type=pathlib.Path,required=True)
    p.add_argument("--out",type=pathlib.Path,required=True)
    a=p.parse_args()
    main(a.source,a.fixtures,a.out)
