"""Paired raw graph audit: only kerb changes, no published graph changes."""
import argparse,collections,hashlib,itertools,json,math,pathlib,tempfile,gc
import atlas_walk_graph as graph
import atlas_walk_publish as cw4
from atlas_walk_components import metres
from atlas_walk_corridor_audit import adjacencies,dijkstra
from atlas_walk_cw5_barrier_audit import kerb_only,box
from atlas_walk_cw5_exclusion_batch import merged_boxes,extract_one,write

def candidate(t):
    return kerb_only(t) and not any(t.get(k) for k in ("opening_hours","fee","oneway:foot:conditional"))

def build(source,bounds):
    import osmium
    w,s,e,n=bounds
    class Handler(osmium.SimpleHandler):
        def __init__(self):
            super().__init__();self.bad={};self.nodes={};self.before={};self.after={};self.restored=set()
        def node(self,node):
            t=dict(node.tags)
            if graph.blocked(t):self.bad[node.id]=candidate(t)
        def way(self,way):
            t=dict(way.tags);d=graph.direction(t)
            if not graph.allowed(t) or d is None:return
            for a,b in itertools.pairwise(way.nodes):
                if a.ref==b.ref or not a.location.valid() or not b.location.valid():continue
                p=(round(a.location.lat,6),round(a.location.lon,6));q=(round(b.location.lat,6),round(b.location.lon,6))
                if not all(s<=v[0]<=n and w<=v[1]<=e for v in (p,q)):continue
                if not 0<graph.length(p,q)<=2000:continue
                if any(x in self.bad and not self.bad[x] for x in (a.ref,b.ref)):continue
                u,v,dd=a.ref,b.ref,d
                self.nodes[u]=p;self.nodes[v]=q
                if u>v:u,v,dd=v,u,-dd
                k=(u,v,dd);weight=metres(p,q)
                self.after[k]=weight
                if a.ref not in self.bad and b.ref not in self.bad:self.before[k]=weight
                else:self.restored.update(x for x in (a.ref,b.ref) if self.bad.get(x))
    h=Handler();h.apply_file(str(source),locations=True,idx="flex_mem")
    assert h.before.items()<=h.after.items()
    return h.nodes,h.before,h.after,len(h.restored)

def compare(city,nodes,edges):
    adj=adjacencies(edges);fine=collections.defaultdict(list)
    for (a,b,d),w in edges.items():
        for k in cw4.tiles(nodes[a],nodes[b],200):fine[k].append((a,b,d,w))
    def snap(p,maximum,resolve):
        rows=set()
        for k in cw4.area(p,maximum,200):rows.update(fine.get(k,()))
        hit,ties=cw4.snap(p,rows,nodes,maximum)
        if not hit:return None,"no-hit"
        if ties and (not resolve or not all(cw4.local_equivalent(hit,t,adj) for t in ties)):return None,"ambiguous"
        return hit,"equivalent" if ties else "direct"
    origin,why=snap(city["center"],100,True)
    distances=dijkstra(adj,cw4.endpoints(origin,True),24000) if origin else {}
    rows=[]
    for r in city["rows"]:
        # Identical legacy strict place-tie rule in both versions.
        hit,attachment=snap(r["target"],60,False)
        meters=None
        if origin and hit:
            cost=min((distances.get(a,math.inf)+w for a,w in cw4.endpoints(hit,False)),default=math.inf)
            if math.isfinite(cost):meters=math.ceil(cost)
        ratio=meters/r["orsMeters"] if meters is not None and r["orsMeters"] else None
        flag="reference-unavailable" if r["orsMeters"] is None else "origin-unresolved" if not origin else "missing-attachment" if not hit else "unreachable-or-over-24km" if meters is None else "within-ratio-threshold" if ratio<=1.5 else "detour-review"
        rows.append({"id":r["id"],"name":r["name"],"origin":why,"attachment":attachment,"meters":meters,"ratio":ratio,"flag":flag})
    return rows

def main(source,fixtures,out):
    spec=json.loads(fixtures.read_text());cities=spec["cities"]
    assert sum(len(c["rows"]) for c in cities)==36
    with source.open("rb") as f:actual=hashlib.file_digest(f,"sha256").hexdigest()
    assert actual==spec["sourceSnapshotSha256"]
    out.mkdir(parents=True,exist_ok=True)
    boxes={}
    for c in cities:
        b=[box(c["center"],14300)]+[box(r["target"],2300) for r in c["rows"]]
        boxes[c["id"]]=[min(x[0] for x in b),min(x[1] for x in b),max(x[2] for x in b),max(x[3] for x in b)]
    union=out.parent/"cw5-kerb-union.osm.pbf";polygon=out/"union.geojson"
    write(polygon,{"type":"Feature","properties":{},"geometry":{"type":"MultiPolygon","coordinates":[[[[x,y],[z,y],[z,u],[x,u],[x,y]]] for x,y,z,u in merged_boxes(list(boxes.values()))]}})
    extract_one(source,union,["--polygon",str(polygon)])
    report={"status":"running-not-certified","source_sha256":actual,"referenceReportSha256":spec["referenceReportSha256"],"limitations":["Raw graph counterfactual, not packed CW5 score","Identical snap radii and legacy strict place tie rule","Kerb only; all other source predicates unchanged","Local window may omit longer routes"],"cities":[]}
    for c in cities:
        p=out.parent/(c["id"]+"-kerb.osm.pbf")
        extract_one(union,p,["--bbox",",".join(map(str,boxes[c["id"]]))])
        nodes,before,after,restored=build(p,boxes[c["id"]])
        a,b=compare(c,nodes,before),compare(c,nodes,after)
        rows=[{**r,"before":x,"after":y} for r,x,y in zip(c["rows"],a,b)]
        city={"id":c["id"],"beforeEdges":len(before),"afterEdges":len(after),"restoredKerbNodes":restored,"rows":rows}
        report["cities"].append(city)
        print("CW5_KERB_CITY",json.dumps({k:v for k,v in city.items() if k!="rows"}),flush=True)
        for r in rows:print("CW5_KERB_PAIR",json.dumps({"city":c["id"],**r},ensure_ascii=False),flush=True)
        write(out/"report.json",report);p.unlink()
        del nodes,before,after
        gc.collect()
    union.unlink()
    rows=[r for c in report["cities"] for r in c["rows"]]
    report["summary"]={v:dict(collections.Counter(r[v]["flag"] for r in rows)) for v in ("before","after")}
    report["status"]="raw-kerb-comparison-complete-not-certified"
    write(out/"report.json",report)
    print("CW5_KERB_SUMMARY",json.dumps(report["summary"]),flush=True)

def selftest():
    for k in ("raised","lowered","flush"):
        assert candidate({"barrier":"kerb","kerb":k})
    for tags in ({"access":"private"},{"foot":"no"},{"locked":"yes"},{"opening_hours":"unknown"},{"access:conditional":"no @ (night)"}):
        assert not candidate({"barrier":"kerb",**tags})
    assert not candidate({"barrier":"gate"})
    with tempfile.TemporaryDirectory() as d:
        p=pathlib.Path(d)/"test.osm"
        p.write_text("""<osm version="0.6" generator="test"><node id="1" lat="45" lon="4.9998"/><node id="2" lat="45" lon="5"><tag k="barrier" v="kerb"/><tag k="kerb" v="raised"/></node><node id="3" lat="45" lon="5.0002"/><node id="4" lat="45" lon="5.0004"><tag k="barrier" v="gate"/><tag k="access" v="private"/></node><node id="5" lat="45" lon="5.0006"/><way id="11"><nd ref="1"/><nd ref="2"/><nd ref="3"/><nd ref="4"/><nd ref="5"/><tag k="highway" v="footway"/></way></osm>""")
        _,before,after,restored=build(p,[4.99,44.99,5.01,45.01])
        assert len(before)==0 and len(after)==2 and restored==1
        assert 3 in dijkstra(adjacencies(after),[(1,0)],100) and 4 not in dijkstra(adjacencies(after),[(1,0)],100)
    print("Kerb-only isolation and restricted gate synthetic checks passed")
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--selftest",action="store_true");p.add_argument("--source",type=pathlib.Path);p.add_argument("--fixtures",type=pathlib.Path);p.add_argument("--out",type=pathlib.Path)
    a=p.parse_args()
    if a.selftest:selftest()
    else:main(a.source,a.fixtures,a.out)
