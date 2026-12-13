"""Read-only local CW5 source diagnostics. Never changes graph eligibility or packs.
Counts are raw segment occurrences, not unique published edges or certificates.
"""
import argparse, collections, hashlib, itertools, json, math, pathlib, tempfile
import atlas_walk_graph as graph

MAX_BYTES=512*1024*1024
ROAD_NEEDS_EVIDENCE={"cycleway","bridleway","primary","primary_link","secondary","secondary_link","road"}
def way_reasons(t):
    reasons=[]
    if t.get("highway") not in graph.WALK: reasons.append("highway-not-in-pedestrian-policy")
    if t.get("area")=="yes": reasons.append("area-not-linear")
    if any(t.get(k) for k in ("foot:conditional","access:conditional","oneway:foot:conditional")): reasons.append("conditional-access")
    if t.get("foot") and t.get("foot") not in graph.YES: reasons.append("foot-not-permitted")
    if t.get("access") and t.get("access") not in graph.YES and t.get("foot") not in graph.YES: reasons.append("access-not-permitted")
    if t.get("highway") in ROAD_NEEDS_EVIDENCE and t.get("foot") not in graph.YES and t.get("sidewalk") not in {"yes","both","left","right"}: reasons.append("road-without-pedestrian-evidence")
    if t.get("ford") not in (None,"no"): reasons.append("ford")
    if t.get("construction") or t.get("proposed"): reasons.append("construction-or-proposed")
    if bool(reasons)==bool(graph.allowed(t)): raise AssertionError("Way diagnostic diverges from production predicate")
    if graph.direction(t) is None: reasons.append("unsupported-foot-direction")
    return reasons

def node_reasons(t):
    reasons=[]
    if t.get("foot:conditional") or t.get("access:conditional"): reasons.append("node-conditional-access")
    if t.get("foot") and t.get("foot") not in graph.YES: reasons.append("node-foot-not-permitted")
    if t.get("access") and t.get("access") not in graph.YES and t.get("foot") not in graph.YES: reasons.append("node-access-not-permitted")
    if t.get("barrier") and t.get("barrier") not in {"no","bollard","cycle_barrier","entrance"} and t.get("foot") not in graph.YES: reasons.append("node-barrier")
    if t.get("ford") not in (None,"no"): reasons.append("node-ford")
    if bool(reasons)!=bool(graph.blocked(t)): raise AssertionError("Node diagnostic diverges from production predicate")
    return reasons

def segment_gap(center,p,q):
    lat,lon=center
    cos=math.cos(math.radians(lat))
    x,y=(p[1]-lon)*111320*cos,(p[0]-lat)*111195
    u,v=(q[1]-lon)*111320*cos,(q[0]-lat)*111195
    dx,dy=u-x,v-y
    den=dx*dx+dy*dy
    t=max(0,min(1,-(x*dx+y*dy)/den)) if den else 0
    return math.hypot(x+t*dx,y+t*dy)

def audit(source,expected,centers):
    import osmium
    source=pathlib.Path(source)
    if not 0<source.stat().st_size<=MAX_BYTES: raise ValueError("Use a bounded local extract, not the national PBF")
    with source.open("rb") as f: actual=hashlib.file_digest(f,"sha256").hexdigest()
    if actual!=expected: raise ValueError("Local source checksum mismatch")
    if not 1<=len(centers)<=20 or any(len(c)!=2 or not all(math.isfinite(x) for x in c) or abs(c[0])>=85 or abs(c[1])>180 for c in centers.values()): raise ValueError("Invalid public benchmark centers")
    radii=(100,250)
    buckets={name:{r:{"counts":collections.Counter(),"reasons":collections.Counter(),"tag_presence_allowed":collections.Counter(),"tag_presence_excluded":collections.Counter(),"nearest_allowed_m":None,"nearest_excluded_m":None} for r in radii} for name in centers}
    class Audit(osmium.SimpleHandler):
        def __init__(self):
            super().__init__()
            self.bad={}
            self.missing_geometry=0
        def node(self,n):
            reasons=node_reasons(dict(n.tags))
            if reasons: self.bad[n.id]=reasons
        def way(self,w):
            tags=dict(w.tags)
            if not tags.get("highway"): return
            reasons=way_reasons(tags)
            flags=[k for k in ("surface","smoothness","sac_scale","trail_visibility","bridge","tunnel","sidewalk","oneway:foot") if tags.get(k)]
            for a,b in itertools.pairwise(w.nodes):
                if not a.location.valid() or not b.location.valid():
                    self.missing_geometry+=1
                    continue
                p=(round(a.location.lat,6),round(a.location.lon,6))
                q=(round(b.location.lat,6),round(b.location.lon,6))
                rs=set(reasons)
                rs.update(self.bad.get(a.ref,()))
                rs.update(self.bad.get(b.ref,()))
                if a.ref==b.ref: rs.add("duplicate-node")
                if not 0<graph.length(p,q)<=2000: rs.add("invalid-segment-length")
                admitted=graph.allowed(tags) and graph.direction(tags) is not None and a.ref!=b.ref and a.ref not in self.bad and b.ref not in self.bad and 0<graph.length(p,q)<=2000
                if admitted==bool(rs): raise AssertionError("Segment diagnostic diverges from production predicate")
                for name,center in centers.items():
                    gap=segment_gap(center,p,q)
                    for radius in radii:
                        if gap>radius: continue
                        bucket=buckets[name][radius]
                        label="allowed" if admitted else "excluded"
                        bucket["counts"]["total"]+=1
                        bucket["counts"][label]+=1
                        bucket["reasons"].update(rs)
                        bucket["tag_presence_"+label].update(flags)
                        key="nearest_"+label+"_m"
                        old=bucket[key]
                        bucket[key]=gap if old is None else min(old,gap)
    handler=Audit()
    handler.apply_file(str(source),locations=True,idx="flex_mem")
    for result in buckets.values():
        for bucket in result.values():
            c=bucket["counts"]
            assert c["total"]==c["allowed"]+c["excluded"]
            for key in ("nearest_allowed_m","nearest_excluded_m"):
                if bucket[key] is not None: bucket[key]=round(bucket[key],2)
    return {"schema":1,"status":"diagnostic-not-certified","local_source_sha256":actual,"local_source_bytes":source.stat().st_size,"missing_geometry_occurrences_unassigned":handler.missing_geometry,"scope":"local extract only; raw segment occurrences; overlapping reason counts; no graph clipping or pack parity asserted","note":"Tag presence is descriptive, not an assessment of access or safety. No inferred connections or exclusions changed.","centers":buckets}

def selftest():
    for highway,foot,access,sidewalk,conditional in itertools.product(sorted(graph.WALK|{"motorway","construction","unknown"}),[None,"yes","no","private"],[None,"yes","private"],[None,"both","separate"],[None,"no @ (sunset-sunrise)"]):
        t={k:v for k,v in zip(("highway","foot","access","sidewalk","foot:conditional"),(highway,foot,access,sidewalk,conditional)) if v is not None}
        assert bool(way_reasons(t))!=graph.allowed(t)
    for barrier,foot,access,ford in itertools.product([None,"gate","bollard","entrance"],[None,"yes","no"],[None,"private"],[None,"yes"]):
        t={k:v for k,v in zip(("barrier","foot","access","ford"),(barrier,foot,access,ford)) if v is not None}
        assert bool(node_reasons(t))==graph.blocked(t)
    assert way_reasons({"highway":"footway","oneway:foot":"reversible"})==["unsupported-foot-direction"]
    assert way_reasons({"highway":"footway","bridge":"yes","tunnel":"yes","surface":"gravel"})==[]
    with tempfile.TemporaryDirectory() as tmp:
        source=pathlib.Path(tmp)/"fixture.osm"
        source.write_text("""<osm version="0.6" generator="test">
<node id="1" lat="45.0002" lon="4.9998"/><node id="2" lat="45.0002" lon="5.0002"/>
<node id="3" lat="45.0004" lon="4.9998"/><node id="4" lat="45.0004" lon="5.0002"/>
<node id="5" lat="45.0006" lon="4.9998"><tag k="barrier" v="gate"/></node><node id="6" lat="45.0006" lon="5.0002"/>
<node id="7" lat="45.0015" lon="4.9998"/><node id="8" lat="45.0015" lon="5.0002"/>
<way id="11"><nd ref="1"/><nd ref="2"/><tag k="highway" v="footway"/></way>
<way id="12"><nd ref="3"/><nd ref="4"/><tag k="highway" v="footway"/><tag k="access" v="private"/></way>
<way id="13"><nd ref="5"/><nd ref="6"/><tag k="highway" v="footway"/></way>
<way id="14"><nd ref="7"/><nd ref="8"/><tag k="highway" v="path"/></way>
</osm>""")
        sha=hashlib.sha256(source.read_bytes()).hexdigest()
        report=audit(source,sha,{"fixture":(45,5)})
        a,b=(report["centers"]["fixture"][r] for r in (100,250))
        assert a["counts"]=={"total":3,"allowed":1,"excluded":2}
        assert b["counts"]=={"total":4,"allowed":2,"excluded":2}
        assert a["reasons"]=={"access-not-permitted":1,"node-barrier":1}
        assert a["nearest_allowed_m"]==22.24
        try: audit(source,"0"*64,{"fixture":(45,5)})
        except ValueError: pass
        else: raise AssertionError("Checksum mismatch accepted")
    print("CW5 exclusion diagnostic: predicate parity, real XML parsing, radius bins and checksum guard passed")

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--selftest",action="store_true")
    p.add_argument("--source",type=pathlib.Path)
    p.add_argument("--sha256")
    p.add_argument("--centers",type=pathlib.Path,help="JSON object of public benchmark labels to [lat,lon]")
    p.add_argument("--out",type=pathlib.Path)
    a=p.parse_args()
    if a.selftest: selftest()
    else:
        if not all((a.source,a.sha256,a.centers,a.out)): p.error("source, sha256, centers and out are required")
        report=audit(a.source,a.sha256,json.loads(a.centers.read_text()))
        a.out.parent.mkdir(parents=True,exist_ok=True)
        a.out.write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n")
