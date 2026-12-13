"""Lot 14: explain missing CW5 attachments; read-only, exact snapshot, two cities.
Use the generator's snap and 25m equivalence functions without modifying them.
OSM proximity and tags do not establish pedestrian permission or safety.
"""
import argparse, collections, hashlib, itertools, json, math, pathlib, tempfile
import atlas_walk_graph as graph
import atlas_walk_publish as cw4
from atlas_walk_components import metres
from atlas_walk_corridor_audit import adjacencies
from atlas_walk_cw5_exclusion_diagnostic import way_reasons, node_reasons, segment_gap, MAX_BYTES
from atlas_walk_cw5_exclusion_batch import merged_boxes, extract_one, write

def box(center, radius):
    lat,lon=center
    dy=radius/110540;dx=radius/(111000*math.cos(math.radians(lat+dy)))
    return [lon-dx,lat-dy,lon+dx,lat+dy]

def audit(path,cases):
    import osmium
    if not 0<path.stat().st_size<=MAX_BYTES: raise ValueError("Local extract size")
    # Index query neighbourhoods, not the entire national graph.
    buckets=collections.defaultdict(set)
    for i,c in enumerate(cases):
        for k in cw4.area(c["center"],250,200): buckets[k].add(i)
    nodes=[{} for _ in cases]; edges=[{} for _ in cases]; excluded=[{} for _ in cases]
    geometry=[{"catalogue_id_prefix":c["id"][0],"source_geometry":"unknown"} for c in cases]
    wanted=collections.defaultdict(list)
    for i,c in enumerate(cases):
        prefix=c["id"][0]; num=int(c["id"][1:])
        if prefix in ("n","w"): wanted[prefix,num].append(i)
        elif prefix=="a":
            # Pyosmium area ID convention; confirm originating element, not a polygon reconstruction.
            wanted[("w" if num%2==0 else "r"),num//2].append(i)
    def record(kind,num,t,closed=None):
        for i in wanted.get((kind,num),()):
            geometry[i].update({"source_geometry": "node" if kind=="n" else "closed-way" if closed else "open-way" if kind=="w" else "relation",
                                "source_osm_id":str(num),"source_tags":{k:t[k] for k in ("area","type","building","leisure","historic","tourism","natural","access","foot") if k in t}})
    class Handler(osmium.SimpleHandler):
        def __init__(self):
            super().__init__();self.bad={};self.missing=0
        def node(self,n):
            t=dict(n.tags);record("n",n.id,t)
            rs=node_reasons(t)
            if rs:self.bad[n.id]=rs
        def relation(self,r):record("r",r.id,dict(r.tags))
        def way(self,w):
            t=dict(w.tags);record("w",w.id,t,len(w.nodes)>2 and w.nodes[0].ref==w.nodes[-1].ref)
            if not t.get("highway"):return
            rs=way_reasons(t);d=graph.direction(t)
            for a,b in itertools.pairwise(w.nodes):
                if not a.location.valid() or not b.location.valid():
                    self.missing+=1;continue
                p=(round(a.location.lat,6),round(a.location.lon,6));q=(round(b.location.lat,6),round(b.location.lon,6))
                # Match original predicate, rounded coordinates and weights.
                reasons=set(rs)|set(self.bad.get(a.ref,()))|set(self.bad.get(b.ref,()))
                if a.ref==b.ref:reasons.add("duplicate-node")
                if not 0<graph.length(p,q)<=2000:reasons.add("invalid-segment-length")
                relevant=set()
                for k in cw4.tiles(p,q,200):relevant.update(buckets.get(k,()))
                for i in relevant:
                    gap=segment_gap(cases[i]["center"],p,q)
                    if gap>250:continue
                    if not reasons:
                        aa,bb,dd=a.ref,b.ref,d
                        if aa>bb:aa,bb,dd=bb,aa,-dd
                        nodes[i][a.ref]=p;nodes[i][b.ref]=q
                        edges[i][aa,bb,dd]=metres(p,q)
                    elif gap<=60:
                        old=excluded[i].get(w.id)
                        if old is None:
                            old={"way_id":str(w.id),"name":t.get("name"),"highway":t.get("highway"),"ref":t.get("ref"),
                                 "tags":{k:t[k] for k in ("foot","access","sidewalk","area","barrier","bridge","tunnel","surface","oneway:foot") if k in t},
                                 "min_gap_m":gap,"reasons":set()}
                            excluded[i][w.id]=old
                        old["min_gap_m"]=min(old["min_gap_m"],gap);old["reasons"].update(reasons)
    handler=Handler();handler.apply_file(str(path),locations=True,idx="flex_mem")
    results=[]
    for i,c in enumerate(cases):
        rows=[(*k,v) for k,v in edges[i].items()]
        near,_=cw4.snap(c["center"],rows,nodes[i],250)
        hit,ties=cw4.snap(c["center"],rows,nodes[i],60)
        gap=near[0] if near else None
        bin=">250m-or-no-segment" if gap is None else "0-60m" if gap<=60 else "60-100m" if gap<=100 else "100-200m" if gap<=200 else "200-250m"
        eq=None
        if hit and ties:
            adj=adjacencies(edges[i]);eq=all(cw4.local_equivalent(hit,t,adj) for t in ties)
        ex=sorted(excluded[i].values(),key=lambda x:(x["min_gap_m"],x["way_id"]))
        for x in ex:x["min_gap_m"]=round(x["min_gap_m"],2);x["reasons"]=sorted(x["reasons"])
        result={**c,**geometry[i],"nearest_admitted_m":round(gap,2) if gap is not None else None,"distance_bin":bin,
                "tie_count_60m":len(ties),"ties_all_reciprocal_within_25m":eq,"generator_outcome":"no-hit" if not hit else "ambiguous-tie" if ties else "would-snap-review-pack",
                "excluded_ways_within_60m":ex,"excluded_way_count":len(ex),"missing_geometry_in_extract":handler.missing}
        results.append(result)
    return results

def main(source,fixtures,out):
    spec=json.loads(fixtures.read_text());cases=spec["cases"]
    assert len(cases)==60 and len({c["id"] for c in cases})==60
    with source.open("rb") as f:actual=hashlib.file_digest(f,"sha256").hexdigest()
    assert actual==spec["source_sha256"],"Wrong snapshot"
    out.mkdir(parents=True,exist_ok=True)
    groups=collections.defaultdict(list)
    for c in cases:groups[c["city"]].append(c)
    assert {k:len(v) for k,v in groups.items()}=={"quimper-centre":48,"voves-centre":12}
    boxes={}
    for city,items in groups.items():
        b=[box(c["center"],3250) for c in items]
        boxes[city]=[min(x[0] for x in b),min(x[1] for x in b),max(x[2] for x in b),max(x[3] for x in b)]
    union=out.parent/"cw5-missing-place-union.osm.pbf"
    polygon=out/"union.geojson"
    write(polygon,{"type":"Feature","properties":{},"geometry":{"type":"MultiPolygon","coordinates":[[[[x,y],[z,y],[z,u],[x,u],[x,y]]] for x,y,z,u in merged_boxes(list(boxes.values()))]}})
    extract_one(source,union,["--polygon",str(polygon)])
    report={"status":"running-not-certified","source_sha256":actual,"fixture_audit_run":spec["auditRun"],"catalogue_commit":spec["catalogueCommit"],"limitations":["Exact snap functions on local raw admitted segments, not a rebuilt pack","Distances above 250m are lower bounds only","OSM closed way or relation is not proof of a usable entrance or public access","Equivalence of ties is diagnostic only; no new place attachment","No inferred paths or changed permissions"],"cases":[]}
    for city,items in groups.items():
        p=out.parent/(city+"-missing-places.osm.pbf")
        extract_one(union,p,["--bbox",",".join(map(str,boxes[city]))])
        results=audit(p,items);report["cases"].extend(results)
        summary={"city":city,"distance_bins":dict(collections.Counter(x["distance_bin"] for x in results)),
                 "generator_outcomes":dict(collections.Counter(x["generator_outcome"] for x in results)),
                 "ties_equivalent":sum(x["ties_all_reciprocal_within_25m"] is True for x in results),
                 "excluded_nearby":sum(x["excluded_way_count"]>0 for x in results),
                 "geometry":dict(collections.Counter(x["source_geometry"] for x in results))}
        print("CW5_MISSING_SUMMARY",json.dumps(summary,ensure_ascii=False),flush=True)
        for x in results:print("CW5_MISSING_PLACE",json.dumps(x,ensure_ascii=False),flush=True)
        write(out/"report.json",report)
        p.unlink()
    union.unlink()
    assert len(report["cases"])==60
    report["status"]="missing-place-diagnostic-complete-not-certified";write(out/"report.json",report)

def selftest():
    with tempfile.TemporaryDirectory() as d:
        p=pathlib.Path(d)/"test.osm"
        p.write_text("""<osm version="0.6" generator="test">
<node id="1" lat="45.0002" lon="4.9998"/><node id="2" lat="45.0002" lon="5.0002"/>
<node id="3" lat="45.0004" lon="4.9998"/><node id="4" lat="45.0004" lon="5.0002"/>
<node id="5" lat="45" lon="5"/>
<way id="11"><nd ref="1"/><nd ref="2"/><tag k="highway" v="footway"/></way>
<way id="12"><nd ref="3"/><nd ref="4"/><tag k="highway" v="secondary"/></way>
</osm>""")
        result=audit(p,[{"id":"n5","center":[45,5]}])[0]
        assert result["generator_outcome"]=="would-snap-review-pack"
        assert result["distance_bin"]=="0-60m" and result["excluded_way_count"]==1
        assert result["source_geometry"]=="node"
        assert "road-without-pedestrian-evidence" in result["excluded_ways_within_60m"][0]["reasons"]
    print("CW5 missing-place diagnostic selftest OK")

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--selftest",action="store_true")
    p.add_argument("--source",type=pathlib.Path)
    p.add_argument("--fixtures",type=pathlib.Path)
    p.add_argument("--out",type=pathlib.Path)
    a=p.parse_args()
    if a.selftest:selftest()
    else:main(a.source,a.fixtures,a.out)
