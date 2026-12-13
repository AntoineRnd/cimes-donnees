"""Read-only CW5 audit: blocked nodes near seven frozen ORS geometries.
Compare existing raw source connectivity with a kerb-only counterfactual.
No published graph changes, inferred crossings, or access relaxations.
"""
import argparse, collections, hashlib, heapq, itertools, json, math, pathlib, tempfile
import atlas_walk_graph as graph
from atlas_walk_cw5_exclusion_diagnostic import node_reasons, segment_gap, MAX_BYTES
from atlas_walk_cw5_exclusion_batch import merged_boxes,extract_one,write

def box(p,radius):
    lat,lon=p
    dy=radius/110540;dx=radius/(111000*math.cos(math.radians(lat+dy)))
    return [lon-dx,lat-dy,lon+dx,lat+dy]

def path_gap(p,geometry):
    return min(segment_gap(p,a,b) for a,b in itertools.pairwise(geometry))

def kerb_only(t):
    # Diagnostic counterfactual only. Preserve all explicit restrictions.
    return t.get("barrier")=="kerb" and node_reasons(t)==["node-barrier"] and t.get("access") not in {"no","private"} and t.get("foot") not in {"no","private"} and not t.get("locked") and not t.get("ford")

def audit(source,cases):
    import osmium
    assert 0<source.stat().st_size<=MAX_BYTES
    routes=[[tuple(reversed(p[:2])) for p in c["geometry"]] for c in cases]
    factor=200
    bins=collections.defaultdict(set)
    for i,route in enumerate(routes):
        for a,b in itertools.pairwise(route):
            ba,bb=box(a,20),box(b,20)
            w,s,e,n=min(ba[0],bb[0]),min(ba[1],bb[1]),max(ba[2],bb[2]),max(ba[3],bb[3])
            for y in range(math.floor(s*factor),math.floor(n*factor)+1):
                for x in range(math.floor(w*factor),math.floor(e*factor)+1):
                    bins[y,x].add(i)
    keys=("barrier","kerb","kerb:height","height","highway","crossing","foot","access","locked","opening_hours","fee","wheelchair","ford","foot:conditional","access:conditional")
    class Handler(osmium.SimpleHandler):
        def __init__(self):
            super().__init__();self.bad={};self.near={};self.incident=collections.defaultdict(dict);self.missing=0
        def node(self,n):
            t=dict(n.tags)
            if not graph.blocked(t):return
            self.bad[n.id]=kerb_only(t)
            if not n.location.valid():return
            p=(n.location.lat,n.location.lon)
            for i in bins.get((math.floor(p[0]*factor),math.floor(p[1]*factor)),()):
                gap=path_gap(p,routes[i])
                if gap<=20:
                    self.near.setdefault(n.id,{"node_id":str(n.id),"point":p,"tags":{k:t[k] for k in keys if k in t},"reasons":node_reasons(t),"kerb_only_counterfactual":kerb_only(t),"routes":{}})["routes"][i]=round(gap,2)
        def way(self,w):
            t=dict(w.tags)
            if not t.get("highway"):return
            allowed=graph.allowed(t) and graph.direction(t) is not None
            for a,b in itertools.pairwise(w.nodes):
                if a.ref not in self.near and b.ref not in self.near:continue
                if not a.location.valid() or not b.location.valid():
                    self.missing+=1;continue
                p=(round(a.location.lat,6),round(a.location.lon,6));q=(round(b.location.lat,6),round(b.location.lon,6))
                valid=allowed and a.ref!=b.ref and 0<graph.length(p,q)<=2000
                for n,other in ((a.ref,b.ref),(b.ref,a.ref)):
                    if n not in self.near:continue
                    self.incident[n][w.id,other]={"way_id":str(w.id),"neighbor_node_id":str(other),"neighbor_blocked":other in self.bad,"neighbor_kerb_only":self.bad.get(other,False),"way_allowed_and_valid":valid,"way_tags":{k:t[k] for k in ("highway","name","ref","foot","access","area","bridge","tunnel","layer","sidewalk","oneway:foot") if k in t}}
    h=Handler();h.apply_file(str(source),locations=True,idx="flex_mem")
    results=[]
    for i,c in enumerate(cases):
        nodes=[]
        for n,r in h.near.items():
            if i not in r["routes"]:continue
            edges=list(h.incident[n].values())
            eligible=[e for e in edges if e["way_allowed_and_valid"]]
            neighbors={e["neighbor_node_id"] for e in eligible}
            restored={e["neighbor_node_id"] for e in eligible if not e["neighbor_blocked"] or e["neighbor_kerb_only"]}
            nodes.append({k:v for k,v in r.items() if k!="routes"}|{"distance_to_ors_m":r["routes"][i],"incident_segments":edges,"otherwise_admitted_neighbors":len(neighbors),"kerb_counterfactual_neighbors":len(restored) if r["kerb_only_counterfactual"] else 0,"potential_cut":len(neighbors)>=2})
        nodes.sort(key=lambda x:(x["distance_to_ors_m"],x["node_id"]))
        results.append({"city":c["city"],"id":c["id"],"name":c["name"],"orsMeters":c["orsMeters"],"blocked_nodes":nodes,"count":len(nodes),"barrier_types":dict(collections.Counter(n["tags"].get("barrier","none") for n in nodes)),"potential_cut_nodes":sum(n["potential_cut"] for n in nodes),"kerb_potential_cuts":sum(n["kerb_counterfactual_neighbors"]>=2 for n in nodes),"missing_incident_geometry":h.missing})
    return results

def main(source,fixtures,out):
    spec=json.loads(fixtures.read_text());cases=spec["cases"]
    assert len(cases)==7
    with source.open("rb") as f:actual=hashlib.file_digest(f,"sha256").hexdigest()
    assert actual==spec["sourceSnapshotSha256"],"Wrong source snapshot"
    groups=collections.defaultdict(list)
    for c in cases:groups[c["city"]].append(c)
    out.mkdir(parents=True,exist_ok=True)
    boxes={}
    for city,items in groups.items():
        b=[box(tuple(reversed(p[:2])),3250) for c in items for p in c["geometry"]]
        boxes[city]=[min(x[0] for x in b),min(x[1] for x in b),max(x[2] for x in b),max(x[3] for x in b)]
    union=out.parent/"cw5-barriers-union.osm.pbf";polygon=out/"union.geojson"
    write(polygon,{"type":"Feature","properties":{},"geometry":{"type":"MultiPolygon","coordinates":[[[[x,y],[z,y],[z,u],[x,u],[x,y]]] for x,y,z,u in merged_boxes(list(boxes.values()))]}})
    extract_one(source,union,["--polygon",str(polygon)])
    report={"status":"running-not-certified","source_sha256":actual,"referenceReportSha256":spec["referenceReportSha256"],"radius_m":20,"limitations":["Node proximity does not prove that ORS traverses that node","Two otherwise admissible incident neighbors identify a local potential cut, not proof of endpoint disconnection","Kerb-only counterfactual counts possible local restored edges; no global graph or permissions changed","Endpoint attachments and pack compression require separate parity checks"],"cases":[]}
    for city,items in groups.items():
        p=out.parent/(city+"-barriers.osm.pbf");extract_one(union,p,["--bbox",",".join(map(str,boxes[city]))])
        for r in audit(p,items):
            report["cases"].append(r)
            print("CW5_BARRIER_SUMMARY",json.dumps({k:v for k,v in r.items() if k!="blocked_nodes"},ensure_ascii=False),flush=True)
            for n in r["blocked_nodes"]:print("CW5_BARRIER_NODE",json.dumps({"city":r["city"],"id":r["id"],**n},ensure_ascii=False),flush=True)
        write(out/"report.json",report);p.unlink()
    union.unlink();assert len(report["cases"])==7
    report["status"]="barrier-audit-complete-not-certified";write(out/"report.json",report)

def selftest():
    assert kerb_only({"barrier":"kerb"})
    assert not kerb_only({"barrier":"kerb","access":"private"})
    assert not kerb_only({"barrier":"kerb","foot":"no"})
    assert not kerb_only({"barrier":"gate","access":"yes"})
    assert not kerb_only({"barrier":"kerb","access:conditional":"no @ (sunset-sunrise)"})
    with tempfile.TemporaryDirectory() as d:
        p=pathlib.Path(d)/"test.osm"
        p.write_text("""<osm version="0.6" generator="test"><node id="1" lat="45" lon="4.9998"/><node id="2" lat="45" lon="5"><tag k="barrier" v="kerb"/></node><node id="3" lat="45" lon="5.0002"/><node id="4" lat="45.0001" lon="5"><tag k="barrier" v="gate"/><tag k="access" v="private"/></node><way id="11"><nd ref="1"/><nd ref="2"/><nd ref="3"/><tag k="highway" v="footway"/></way></osm>""")
        r=audit(p,[{"city":"test","id":"test","name":"test","orsMeters":32,"geometry":[[4.9998,45],[5.0002,45]]}])[0]
        assert r["count"]==2 and r["potential_cut_nodes"]==1 and r["kerb_potential_cuts"]==1
    print("CW5 barrier audit synthetic checks passed")
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--selftest",action="store_true");p.add_argument("--source",type=pathlib.Path);p.add_argument("--fixtures",type=pathlib.Path);p.add_argument("--out",type=pathlib.Path)
    a=p.parse_args()
    if a.selftest:selftest()
    else:main(a.source,a.fixtures,a.out)
