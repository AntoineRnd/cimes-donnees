"""Lot 24: test actual recorder geometry rules against public network samples.
No invented paths, changed access, packed files, or live GPS observations."""
import argparse,collections,gc,hashlib,itertools,json,math,pathlib,subprocess,urllib.parse,urllib.request
import atlas_walk_graph as graph
import atlas_walk_publish as cw4
from atlas_walk_corridor_audit import adjacencies,dijkstra
from atlas_walk_cw5_staged_audit import scan,select,evaluate,within_tolerance
from atlas_walk_cw5_endpoint_audit import ACCEPTED,public_way,origin_costs
from atlas_walk_cw5_barrier_audit import box
from atlas_walk_cw5_exclusion_batch import merged_boxes,extract_one,write

ROOT=pathlib.Path(__file__).parent
FOCUS={"a63464510","n14080384533","n13042163871","a8322810","w29179429","a10026728","a55998952"}
def catalogue(root,cities):
    wanted={r["id"]:r["target"] for c in cities for r in c["rows"]}
    found={}
    for f in sorted(root.glob("data/*/lieux/*.json")):
        if f.name=="index.json":continue
        for p in json.loads(f.read_text()).get("elements",[]):
            id=p.get("id")
            if id not in wanted:continue
            if graph.length((p["lat"],p["lon"]),wanted[id])>1:continue
            data={k:p[k] for k in ("id","lat","lon","c","t","poly","ele") if k in p}
            if id in found and found[id]!=data:raise ValueError("Conflicting pinned catalogue geometry "+id)
            found[id]=data
    return found

def site_bounds(p):
    pts=p.get("poly") or [[p["lat"],p["lon"]]]
    b=[box(q,65) for q in pts]
    return [min(x[0] for x in b),min(x[1] for x in b),max(x[2] for x in b),max(x[3] for x in b)]

def public_edges(source,places,nodes,edges):
    import osmium
    bins=collections.defaultdict(set)
    for id,p in places.items():
        w,s,e,n=site_bounds(p)
        if graph.length((s,w),(n,e))>10000:continue
        for k in cw4.tiles((s,w),(n,e),200):bins[k].add(id)
    found=collections.defaultdict(set)
    class H(osmium.SimpleHandler):
        def way(self,w):
            t=dict(w.tags)
            if not public_way(t) or graph.direction(t)!=0:return
            for a,b in itertools.pairwise(w.nodes):
                u,v=sorted((a.ref,b.ref));k=(u,v,0)
                if k not in edges:continue
                for tile in cw4.tiles(nodes[u],nodes[v],200):
                    for id in bins.get(tile,()):
                        if places[id].get("c",places[id].get("t"))=="sommet" and (t.get("bridge") not in (None,"no") or t.get("tunnel") not in (None,"no") or t.get("layer") not in (None,"0")):continue
                        found[id].add(k)
    H().apply_file(str(source),locations=False)
    return found

def terrain(points):
    # Only public benchmark coordinates; no users, no API key. Fail closed.
    if len(points)>2500:return [None]*len(points),"terrain-budget-exceeded"
    values=[]
    try:
        for i in range(0,len(points),50):
            batch=points[i:i+50]
            params={"lon":"|".join(str(round(p[1],7)) for p in batch),"lat":"|".join(str(round(p[0],7)) for p in batch),"resource":"ign_rge_alti_wld","delimiter":"|","zonly":"false"}
            url="https://data.geopf.fr/altimetrie/1.0/calcul/alti/rest/elevation.json?"+urllib.parse.urlencode(params)
            with urllib.request.urlopen(url,timeout=20) as r:data=json.load(r)["elevations"]
            if len(data)!=len(batch):raise ValueError("terrain count")
            for p,d in zip(batch,data):
                if abs(d["lat"]-p[0])>1e-5 or abs(d["lon"]-p[1])>1e-5:raise ValueError("terrain coordinate")
                z=d["z"];values.append(z if isinstance(z,(int,float)) and math.isfinite(z) and z>-9999 else None)
        return values,"IGN RGE ALTI (live sample; not an altitude guarantee)"
    except Exception as e:
        return [None]*len(points),"terrain-unavailable-"+type(e).__name__

def sample(place,local,nodes,edges,outbound,inbound):
    pts=[];ix={};links=[];costs={}
    w,s,e,n=site_bounds(place)
    def add(key,p,arrive,depart):
        if key not in ix:
            ix[key]=len(pts);pts.append([*p,None])
        i=ix[key]
        old=costs.get(i,(math.inf,math.inf))
        costs[i]=(min(old[0],arrive),min(old[1],depart))
        return i
    for a,b,d in local:
        if not all(x in outbound and x in inbound for x in (a,b)):continue
        p,q=nodes[a],nodes[b];length=graph.length(p,q);weight=edges[a,b,d]
        parts=max(1,math.ceil(length/2))
        prev=None
        for j in range(parts+1):
            t=j/parts;v=(p[0]+t*(q[0]-p[0]),p[1]+t*(q[1]-p[1]))
            if not(s<=v[0]<=n and w<=v[1]<=e):
                prev=None;continue
            key=("node",a) if j==0 else ("node",b) if j==parts else (a,b,j)
            i=add(key,v,min(outbound[a]+t*weight,outbound[b]+(1-t)*weight),min(inbound[a]+t*weight,inbound[b]+(1-t)*weight))
            if prev is not None:links.append((prev,i,length/parts))
            prev=i
    return pts,links,costs

def proof(pts,links,costs,valid):
    adj=collections.defaultdict(list)
    for a,b,w in links:
        if valid[a] and valid[b]:
            adj[a].append((b,w));adj[b].append((a,w))
    # A shortest mapped walk of >=20m proves a continuous chain of
    # qualifying samples; no repeating a tiny spur to manufacture length.
    for a in sorted(adj,key=lambda i:costs[i][0]):
        ds=dijkstra(adj,[(a,0)],25)
        ends=[b for b,v in ds.items() if v>=20]
        if ends:
            b=min(ends,key=lambda i:ds[i]+costs[i][1])
            return {"continuousSampledMeters":round(ds[b],2),"arrivalMeters":math.ceil(costs[a][0]+ds[b]),"returnMeters":math.ceil(costs[b][1]),"sampledAccuracyMeters":5,"maxSampleSpacingMeters":2,"endpointAltitudes":[pts[a][2],pts[b][2]]}
    return None

def main(source,fixtures,catalogue_root,out):
    spec=json.loads(fixtures.read_text());cities=spec["cities"]
    assert sum(len(c["rows"]) for c in cities)==36
    with source.open("rb") as f:actual=hashlib.file_digest(f,"sha256").hexdigest()
    assert actual==spec["sourceSnapshotSha256"]
    assert subprocess.check_output(["git","-C",str(catalogue_root),"rev-parse","HEAD"],text=True).strip()=="c5fe684ba97e2607b8fba6da49b236f182834879"
    cat=catalogue(catalogue_root,cities)
    out.mkdir(parents=True,exist_ok=True)
    boxes={}
    for c in cities:
        b=[box(c["center"],14300)]+[box(r["target"],2300) for r in c["rows"]]
        boxes[c["id"]]=[min(x[0] for x in b),min(x[1] for x in b),max(x[2] for x in b),max(x[3] for x in b)]
    union=out.parent/"cw5-discovery-union.osm.pbf";polygon=out/"union.geojson"
    write(polygon,{"type":"Feature","properties":{},"geometry":{"type":"MultiPolygon","coordinates":[[[[x,y],[z,y],[z,u],[x,u],[x,y]]] for x,y,z,u in merged_boxes(list(boxes.values()))]}})
    extract_one(source,union,["--polygon",str(polygon)])
    report={"status":"running-not-certified","source_sha256":actual,"referenceReportSha256":spec["referenceReportSha256"],"recorderCommit":"821289e5b2fc6dbcbaf4d73592d8c1ac4791809b","catalogueCommit":"c5fe684ba97e2607b8fba6da49b236f182834879","limitations":["Actual JS qualify predicate, simulated fixes with 5m accuracy, 2m sampling; not live GPS or native Swift parity.","20m additional album rule tested on reciprocal public edges, not physical access guarantee.","Model terrain checked for summit samples; missing model or catalogue elevation is not a pass.","Fixed-endpoint ORS score separate from game-rule score; no production changes."],"cities":[]}
    for c in cities:
        p=out.parent/(c["id"]+"-discovery.osm.pbf")
        extract_one(union,p,["--bbox",",".join(map(str,boxes[c["id"]]))])
        nodes,all_edges=scan(p,boxes[c["id"]]);edges=select(all_edges,ACCEPTED)
        fixed=evaluate(c,nodes,edges,True,all_edges);del all_edges;gc.collect()
        places={r["id"]:cat[r["id"]] for r in c["rows"] if r["id"] in cat}
        local=public_edges(p,places,nodes,edges);adj=adjacencies(edges)
        outbound,inbound=origin_costs(c,nodes,edges,adj)
        rows=[]
        for r,old in zip(c["rows"],fixed):
            id=r["id"];place=places.get(id);type_=None;result=None;dem="not-required";count=0;good=0;state="catalogue-missing"
            if place:
                type_=place.get("t") or place.get("c")
                pts,links,costs=sample(place,local.get(id,()),nodes,edges,outbound,inbound)
                count=len(pts)
                if type_=="sommet":
                    if not isinstance(place.get("ele"),(int,float)):dem="catalogue-altitude-missing"
                    else:
                        relevant=[i for i,q in enumerate(pts) if graph.length(q[:2],r["target"])<=62]
                        elevations,dem=terrain([pts[i] for i in relevant])
                        for i,z in zip(relevant,elevations):pts[i][2]=z
                raw=subprocess.check_output(["node",str(ROOT/"cw5-discovery-qualify.cjs")],input=json.dumps([{"id":id,"place":place,"points":pts}]),text=True)
                valid=json.loads(raw)[0]["qualified"]
                if type_=="sommet":
                    valid=[ok and q[2] is not None and isinstance(place.get("ele"),(int,float)) for ok,q in zip(valid,pts)]
                good=sum(valid);result=proof(pts,links,costs,valid)
                state="qualified-sampled-approach" if result else "no-20m-reciprocal-proof"
            ref=r["orsMeters"]
            score="reference-unavailable" if ref is None else "game-rule-coherent" if result and within_tolerance(result["arrivalMeters"],ref) else "game-rule-detour" if result else state
            row={"id":id,"name":r["name"],"focus":id in FOCUS,"type":type_,"polygonVertices":len(place.get("poly") or []) if place else None,"catalogueAltitude":place.get("ele") if place else None,"terrain":dem,"sampleCount":count,"qualifyingSamples":good,"proof":result,"gameFlag":score,"fixed":old}
            rows.append(row);print("CW5_DISCOVERY_RULE",json.dumps({"city":c["id"],**row},ensure_ascii=False),flush=True)
        report["cities"].append({"id":c["id"],"rows":rows});write(out/"report.json",report)
        del nodes,edges,adj,outbound,inbound,local;p.unlink();gc.collect()
    union.unlink()
    rows=[r for c in report["cities"] for r in c["rows"]]
    report["summary"]={"fixed":dict(collections.Counter(r["fixed"]["flag"] for r in rows)),"game":dict(collections.Counter(r["gameFlag"] for r in rows))}
    report["status"]="discovery-rule-evidence-complete-not-certified";write(out/"report.json",report)
    print("CW5_DISCOVERY_SUMMARY",json.dumps(report["summary"]),flush=True)

def selftest():
    points=[[45,5,None]]*12
    costs={i:(100,100) for i in range(12)}
    links=[(i,i+1,2) for i in range(11)]
    assert proof(points,links,costs,[True]*12)["continuousSampledMeters"]>=20
    assert proof(points,links,costs,[True]*5+[False]+[True]*6) is None
    data=[{"id":"park","place":{"lat":45,"lon":5,"c":"parc","poly":[[45,5],[45,5.001],[45.001,5.001],[45.001,5],[45,5]]},"points":[[45.0005,5.0005,None],[44.9999,5.0005,None]]},{"id":"peak","place":{"lat":45,"lon":5,"c":"sommet","ele":500},"points":[[45,5,460],[45,5,400],[45,5,None]]}]
    got=json.loads(subprocess.check_output(["node",str(ROOT/"cw5-discovery-qualify.cjs")],input=json.dumps(data),text=True))
    assert got[0]["qualified"]==[True,False] and got[1]["qualified"]==[True,False,False]
    print("Exact discovery recorder parity and continuous 20m sampled chain checks passed")
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--selftest",action="store_true");p.add_argument("--source",type=pathlib.Path);p.add_argument("--fixtures",type=pathlib.Path);p.add_argument("--catalogue",type=pathlib.Path);p.add_argument("--out",type=pathlib.Path)
    a=p.parse_args()
    if a.selftest:selftest()
    else:main(a.source,a.fixtures,a.catalogue,a.out)
