"""CW5 lot 18: source OSM attribution for measured route gaps.
Read-only. Nearby source ways are evidence candidates, not proven route matches.
"""
import argparse, collections, hashlib, itertools, json, math, pathlib, tempfile
import atlas_walk_graph as graph
from atlas_walk_cw5_exclusion_diagnostic import way_reasons,node_reasons,segment_gap,MAX_BYTES
from atlas_walk_cw5_exclusion_batch import merged_boxes,extract_one,write

def box(p,radius):
    lat,lon=p
    dy=radius/110540;dx=radius/(111000*math.cos(math.radians(lat+dy)))
    return [lon-dx,lat-dy,lon+dx,lat+dy]

def audit(source,points):
    import osmium
    assert 0<source.stat().st_size<=MAX_BYTES
    # Public measured gap points only; spatial buckets avoid scanning all probes
    # against every segment of the regional extract.
    factor=200
    bins=collections.defaultdict(set)
    for i,p in enumerate(points):
        w,s,e,n=box(p["point"],50)
        for y in range(math.floor(s*factor),math.floor(n*factor)+1):
            for x in range(math.floor(w*factor),math.floor(e*factor)+1):
                bins[y,x].add(i)
    candidates=[{} for _ in points]
    keys=("highway","name","ref","foot","access","sidewalk","sidewalk:left","sidewalk:right","maxspeed","area","barrier","bridge","tunnel","layer","surface","oneway:foot","foot:conditional","access:conditional","ford")
    class Handler(osmium.SimpleHandler):
        def __init__(self):
            super().__init__();self.bad={};self.missing=0
        def node(self,n):
            tags=dict(n.tags);rs=node_reasons(tags)
            if rs:self.bad[n.id]=(rs,{k:tags[k] for k in keys if k in tags})
        def way(self,w):
            tags=dict(w.tags)
            if not tags.get("highway"):return
            rs=way_reasons(tags)
            for a,b in itertools.pairwise(w.nodes):
                if not a.location.valid() or not b.location.valid():
                    self.missing+=1;continue
                p=(round(a.location.lat,6),round(a.location.lon,6));q=(round(b.location.lat,6),round(b.location.lon,6))
                ids=set()
                for y in range(math.floor(min(p[0],q[0])*factor),math.floor(max(p[0],q[0])*factor)+1):
                    for x in range(math.floor(min(p[1],q[1])*factor),math.floor(max(p[1],q[1])*factor)+1):
                        ids.update(bins.get((y,x),()))
                if not ids:continue
                reasons=set(rs);blocked=[]
                for node in (a.ref,b.ref):
                    if node in self.bad:
                        rr,tt=self.bad[node];reasons.update(rr);blocked.append({"node_id":str(node),"tags":tt,"reasons":rr})
                if a.ref==b.ref:reasons.add("duplicate-node")
                if not 0<graph.length(p,q)<=2000:reasons.add("invalid-segment-length")
                for i in ids:
                    gap=segment_gap(points[i]["point"],p,q)
                    if gap>50:continue
                    key=(w.id,tuple(sorted(reasons)))
                    old=candidates[i].get(key)
                    if old is not None and old["distance_m"]<=gap:continue
                    candidates[i][key]={"way_id":str(w.id),"node_ids":[str(a.ref),str(b.ref)],"distance_m":gap,"tags":{k:tags[k] for k in keys if k in tags},"reasons":sorted(reasons),"blocked_nodes":blocked,"admitted":not reasons}
    h=Handler();h.apply_file(str(source),locations=True,idx="flex_mem")
    results=[]
    for p,items in zip(points,candidates):
        rows=sorted(items.values(),key=lambda x:(x["distance_m"],x["way_id"],x["reasons"]))
        admitted=[x for x in rows if x["admitted"]]
        excluded=[x for x in rows if not x["admitted"]]
        nearest_admitted=admitted[0]["distance_m"] if admitted else None
        nearest_excluded=excluded[0]["distance_m"] if excluded else None
        # A nearby admitted source segment may indicate packing/snapshot or geometry mismatch.
        if nearest_admitted is not None and nearest_admitted<=15: flag="admitted-source-nearby-review-pack"
        elif nearest_excluded is not None and nearest_excluded<=15:flag="excluded-source-nearby-review-tags"
        else:flag="no-source-segment-within-15m"
        for x in rows:x["distance_m"]=round(x["distance_m"],2)
        results.append({**p,"flag":flag,"nearest_admitted_m":round(nearest_admitted,2) if nearest_admitted is not None else None,"nearest_excluded_m":round(nearest_excluded,2) if nearest_excluded is not None else None,"nearby_ways":rows,"extract_missing_geometry":h.missing})
    return results

def main(source,fixtures,out):
    spec=json.loads(fixtures.read_text())
    assert len(spec["cases"])==15
    with source.open("rb") as f:actual=hashlib.file_digest(f,"sha256").hexdigest()
    assert actual==spec["sourceSnapshotSha256"],"Wrong OSM snapshot"
    groups=collections.defaultdict(list)
    for c in spec["cases"]:
        for span in c["missingSpans"]:
            for p in span["points"]:
                groups[c["city"]].append({"city":c["city"],"id":c["id"],"name":c["name"],"atMeters":p["at"],"point":[p["lat"],p["lon"]],"cw5GapMeters":p["gap"]})
    assert sum(map(len,groups.values()))==57
    out.mkdir(parents=True,exist_ok=True)
    boxes={}
    for city,items in groups.items():
        b=[box(x["point"],3250) for x in items]
        boxes[city]=[min(x[0] for x in b),min(x[1] for x in b),max(x[2] for x in b),max(x[3] for x in b)]
    union=out.parent/"cw5-route-gap-union.osm.pbf"
    polygon=out/"union.geojson"
    write(polygon,{"type":"Feature","properties":{},"geometry":{"type":"MultiPolygon","coordinates":[[[[x,y],[z,y],[z,u],[x,u],[x,y]]] for x,y,z,u in merged_boxes(list(boxes.values()))]}})
    extract_one(source,union,["--polygon",str(polygon)])
    report={"status":"running-not-certified","source_sha256":actual,"gap_audit_run":spec["sourceRun"],"limitations":["Nearby OSM ways are candidates only; not proof of ORS edge identity, legal access, or connectivity","15m threshold uses rounded public sample coordinates; gaps may be short or affected by sampling","Seven no-gap routes still require endpoint/topology/packing analysis","No changes to filters or graph"],"zero_gap_cases":[{"city":c["city"],"id":c["id"],"name":c["name"]} for c in spec["cases"] if c["missingSamples"]==0],"points":[]}
    for city,items in groups.items():
        p=out.parent/(city+"-route-gaps.osm.pbf")
        extract_one(union,p,["--bbox",",".join(map(str,boxes[city]))])
        rows=audit(p,items);report["points"].extend(rows)
        for r in rows:print("CW5_SOURCE_GAP",json.dumps(r,ensure_ascii=False),flush=True)
        write(out/"report.json",report);p.unlink()
    union.unlink()
    assert len(report["points"])==57
    report["status"]="source-attribution-complete-not-certified"
    summary={"points":57,"flags":dict(collections.Counter(x["flag"] for x in report["points"])),"zero_gap_cases":len(report["zero_gap_cases"])}
    report["summary"]=summary;write(out/"report.json",report)
    print("CW5_SOURCE_GAP_SUMMARY",json.dumps(summary),flush=True)

def selftest():
    with tempfile.TemporaryDirectory() as d:
        p=pathlib.Path(d)/"test.osm"
        p.write_text("""<osm version="0.6" generator="test"><node id="1" lat="45.00005" lon="4.9998"/><node id="2" lat="45.00005" lon="5.0002"/><node id="3" lat="45.0003" lon="4.9998"/><node id="4" lat="45.0003" lon="5.0002"/><way id="11"><nd ref="1"/><nd ref="2"/><tag k="highway" v="pedestrian"/><tag k="area" v="yes"/></way><way id="12"><nd ref="3"/><nd ref="4"/><tag k="highway" v="footway"/></way></osm>""")
        r=audit(p,[{"point":[45,5]}])[0]
        assert r["flag"]=="excluded-source-nearby-review-tags"
        assert r["nearby_ways"][0]["reasons"]==["area-not-linear"]
        assert r["nearest_admitted_m"]>15
    print("CW5 source gap attribution synthetic test OK")

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--selftest",action="store_true")
    p.add_argument("--source",type=pathlib.Path)
    p.add_argument("--fixtures",type=pathlib.Path)
    p.add_argument("--out",type=pathlib.Path)
    a=p.parse_args()
    if a.selftest:selftest()
    else:main(a.source,a.fixtures,a.out)
