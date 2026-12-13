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

def selftest():
    import tempfile
    boxes=merged_boxes([[0,0,2,2],[1,1,3,3],[8,8,9,9]])
    assert sorted(boxes)==[[0,0,3,3],[8,8,9,9]]
    with tempfile.TemporaryDirectory() as directory:
        root=pathlib.Path(directory)
        xml=root/"tiny.osm"
        xml.write_text("""<osm version="0.6" generator="test">
<node id="1" lat="45.0002" lon="4.9998"/><node id="2" lat="45.0002" lon="5.0002"/>
<node id="3" lat="45.0004" lon="4.9998"/><node id="4" lat="45.0004" lon="5.0002"/>
<node id="5" lat="46.0002" lon="5.9998"/><node id="6" lat="46.0002" lon="6.0002"/>
<node id="7" lat="45.0002" lon="5.05"/>
<way id="11"><nd ref="1"/><nd ref="2"/><tag k="highway" v="footway"/></way>
<way id="12"><nd ref="3"/><nd ref="4"/><tag k="highway" v="footway"/><tag k="access" v="private"/></way>
<way id="13"><nd ref="5"/><nd ref="6"/><tag k="highway" v="path"/></way>
<way id="14"><nd ref="2"/><nd ref="7"/><tag k="highway" v="path"/></way>
</osm>""")
        source=root/"tiny.osm.pbf"
        subprocess.run(["osmium","cat",str(xml),"-o",str(source)],check=True)
        sha=hashlib.sha256(source.read_bytes()).hexdigest()
        cases=[{"id":"a","center":[45,5],"previous":"no-segment-within-100m"},
               {"id":"b","center":[46,6],"previous":"albums"},
               {"id":"c","center":[45.001,5],"previous":"albums"}]
        fixtures=root/"fixtures.json"
        write(fixtures,{"source_sha256":sha,"source_snapshot":"tiny.osm.pbf","audit_run":0,"cases":cases})
        out=root/"report"
        main(source,fixtures,out)
        report=json.loads((out/"report.json").read_text())
        config=json.loads((out/"extract-config.json").read_text())
        assert len(report["cases"])==len(cases)
        for case,item,row in zip(cases,config["extracts"],report["cases"]):
            direct=root/(case["id"]+"-direct.osm.pbf")
            extract_one(source,direct,["--bbox",",".join(str(x) for x in item["bbox"])])
            expected=audit(direct,hashlib.sha256(direct.read_bytes()).hexdigest(),{case["id"]:case["center"]})
            assert row["diagnostic"]["centers"]==json.loads(json.dumps(expected["centers"]))
            assert row["diagnostic"]["missing_geometry_occurrences_unassigned"]==expected["missing_geometry_occurrences_unassigned"]
        assert json.loads((out/"checkpoint.json").read_text())["completed"]==len(cases)
    print("CW5 two-stage extraction: overlap, complete ways and direct-extract audit parity passed",flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--selftest",action="store_true")
    p.add_argument("--source",type=pathlib.Path)
    p.add_argument("--fixtures",type=pathlib.Path)
    p.add_argument("--out",type=pathlib.Path)
    a=p.parse_args()
    if a.selftest: selftest()
    else:
        if not all((a.source,a.fixtures,a.out)): p.error("source, fixtures and out are required")
        main(a.source,a.fixtures,a.out)
