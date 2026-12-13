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

def graph_edges(places,nodes,edges):
    # Identical accepted graph, no second access or highway filter.
    bins=collections.defaultdict(set)
    for id,p in places.items():
        w,s,e,n=site_bounds(p)
        if graph.length((s,w),(n,e))>10000:continue
        for k in cw4.tiles((s,w),(n,e),200):bins[k].add(id)
    found=collections.defaultdict(set)
    for (a,b,d),weight in edges.items():
        for tile in cw4.tiles(nodes[a],nodes[b],200):
            for id in bins.get(tile,()):found[id].add((a,b,d))
    return found

def local_source_evidence(source,places,local):
    import osmium
    target=places.get("a55998952")
    gate_bounds=site_bounds(target) if target else None
    peak_edges={k for id,p in places.items() if (p.get("t") or p.get("c"))=="sommet" for k in local.get(id,())}
    peak_nodes={int(id[1:]):id for id,p in places.items() if id.startswith("n") and (p.get("t") or p.get("c"))=="sommet"}
    gates={};altitudes={};grade=set()
    class H(osmium.SimpleHandler):
        def node(self,n):
            t=dict(n.tags)
            if n.id in peak_nodes:
                try:
                    z=float(t.get("ele",""));assert math.isfinite(z)
                    altitudes[peak_nodes[n.id]]=z
                except (ValueError,AssertionError):pass
            if gate_bounds and n.location.valid() and t.get("barrier") in ("gate","lift_gate","swing_gate","turnstile","kissing_gate"):
                w,s,e,nn=gate_bounds
                if s<=n.location.lat<=nn and w<=n.location.lon<=e:
                    gates[n.id]={"tags":t,"blockedByCurrentGraph":graph.blocked(t),"incidentWays":[]}
        def way(self,w):
            t=dict(w.tags)
            for n in w.nodes:
                if n.ref in gates:
                    gates[n.ref]["incidentWays"].append({"tags":t,"allowedByBaseGraph":graph.allowed(t)})
            if t.get("bridge") in (None,"no") and t.get("tunnel") in (None,"no") and t.get("layer") in (None,"0"):return
            d=graph.direction(t)
            if d is None:return
            for a,b in itertools.pairwise(w.nodes):
                u,v,dd=a.ref,b.ref,d
                if u>v:u,v,dd=v,u,-dd
                if (u,v,dd) in peak_edges:grade.add((u,v))
    H().apply_file(str(source),locations=False)
    return list(gates.values()),altitudes,grade

def terrain(points):
    # Public summit benchmark only. No user coordinates. Independently validate
    # every batch; one failing batch must not erase already verified elevations.
    import time
    if len(points)>2500:return [None]*len(points),"terrain-budget-exceeded"
    values=[None]*len(points);errors=collections.Counter()
    def request(batch):
        params={"lon":"|".join(str(round(p[1],7)) for p in batch),"lat":"|".join(str(round(p[0],7)) for p in batch),"resource":"ign_rge_alti_wld","delimiter":"|","zonly":"false"}
        url="https://data.geopf.fr/altimetrie/1.0/calcul/alti/rest/elevation.json?"+urllib.parse.urlencode(params)
        req=urllib.request.Request(url,headers={"Accept":"application/json","User-Agent":"CIMES-CW5-benchmark/1.0"})
        with urllib.request.urlopen(req,timeout=25) as response:data=json.load(response)["elevations"]
        if len(data)!=len(batch):raise ValueError("terrain count")
        result=[]
        for p,d in zip(batch,data):
            if abs(d["lat"]-p[0])>1e-5 or abs(d["lon"]-p[1])>1e-5:raise ValueError("terrain coordinate")
            z=d["z"];result.append(z if isinstance(z,(int,float)) and math.isfinite(z) and z>-9999 else None)
        return result
    # Query the reference summit separately, so a failed path batch cannot
    # erase its altitude. Reuse coordinates locally and bound retries.
    positions=collections.defaultdict(list)
    for i,p in enumerate(points):positions[tuple(round(x,7) for x in p[:2])].append(i)
    keys=list(positions)
    batches=([keys[:1]]+[keys[i:i+15] for i in range(1,len(keys),15)]) if keys else []
    for batch in batches:
        for attempt in range(3):
            try:
                result=request(batch)
                for p,z in zip(batch,result):
                    for i in positions[p]:values[i]=z
                break
            except Exception as exc:
                errors[type(exc).__name__]+=1
                if attempt<2:time.sleep(attempt+1)
    source="IGN RGE ALTI (targeted benchmark sample)"
    if errors:source+="; errors="+json.dumps(dict(errors),sort_keys=True)
    if not values or values[0] is None:source+="; summit unavailable"
    return values,source

def sample(place,local,nodes,edges,outbound,inbound,grade_unknown=()):
    pts=[];ix={};links=[];costs={};uncertain=set()
    w,s,e,n=site_bounds(place)
    def add(key,p,arrive,depart):
        if key not in ix:
            ix[key]=len(pts);pts.append([*p,None])
        i=ix[key]
        old=costs.get(i,(math.inf,math.inf))
        costs[i]=(min(old[0],arrive),min(old[1],depart))
        return i
    for a,b,d in sorted(local):
        directions=[]
        if d>=0 and a in outbound and b in inbound:directions.append(1)
        if d<=0 and b in outbound and a in inbound:directions.append(-1)
        if not directions:continue
        p,q=nodes[a],nodes[b];length=graph.length(p,q);weight=edges[a,b,d]
        parts=max(1,math.ceil(length/2))
        prev=None
        for j in range(parts+1):
            t=j/parts;v=(p[0]+t*(q[0]-p[0]),p[1]+t*(q[1]-p[1]))
            if not(s<=v[0]<=n and w<=v[1]<=e):
                prev=None;continue
            key=("node",a) if j==0 else ("node",b) if j==parts else (a,b,j)
            arrive=min([outbound[a]+t*weight for z in directions if z==1]+[outbound[b]+(1-t)*weight for z in directions if z==-1])
            depart=min([inbound[b]+(1-t)*weight for z in directions if z==1]+[inbound[a]+t*weight for z in directions if z==-1])
            i=add(key,v,arrive,depart)
            if (a,b) in grade_unknown:uncertain.add(i)
            if prev is not None:
                for z in directions:links.append((prev,i,length/parts) if z==1 else (i,prev,length/parts))
            prev=i
    return pts,links,costs,uncertain

def coverage(links,valid):
    unique={}
    weak=collections.defaultdict(list)
    for a,b,w in links:
        if valid[a] and valid[b]:
            key=tuple(sorted((a,b)))
            unique[key]=max(unique.get(key,0),w)
    for (a,b),w in unique.items():
        weak[a].append(b);weak[b].append(a)
    seen=set();totals=[]
    for a in weak:
        if a in seen:continue
        stack=[a];seen.add(a);component=set()
        while stack:
            n=stack.pop();component.add(n)
            for b in weak[n]:
                if b not in seen:seen.add(b);stack.append(b)
        totals.append(sum(w for (a,b),w in unique.items() if a in component))
    return {"totalQualifyingSampledMeters":round(sum(unique.values()),2),
            "largestConnectedSampledMeters":round(max(totals,default=0),2),"components":len(totals)}

def proof(pts,links,costs,valid):
    adj=collections.defaultdict(list)
    for a,b,w in links:
        if valid[a] and valid[b]:adj[a].append((b,w))
    # Directed path; no repeated tiny spur to manufacture 20m.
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
    report={"status":"running-not-certified","source_sha256":actual,"referenceReportSha256":spec["referenceReportSha256"],"recorderCommit":"821289e5b2fc6dbcbaf4d73592d8c1ac4791809b","catalogueCommit":"c5fe684ba97e2607b8fba6da49b236f182834879","limitations":["Actual JS qualify predicate, simulated fixes with 5m accuracy, 2m sampling; not live GPS or native Swift parity.","Same accepted graph segments, directed paths with return connectivity; total sampled length counts unique physical segments, not a single walk. No new access rules.","Summit reference altitude from catalogue, pinned OSM ele or terrain sample; missing terrain or grade uncertainty is not a pass.","Fixed-endpoint ORS score separate from game-rule score; no production changes."],"cities":[]}
    for c in cities:
        p=out.parent/(c["id"]+"-discovery.osm.pbf")
        extract_one(union,p,["--bbox",",".join(map(str,boxes[c["id"]]))])
        nodes,all_edges=scan(p,boxes[c["id"]]);edges=select(all_edges,ACCEPTED)
        fixed=evaluate(c,nodes,edges,True,all_edges);del all_edges;gc.collect()
        places={r["id"]:cat[r["id"]] for r in c["rows"] if r["id"] in cat}
        local=graph_edges(places,nodes,edges);gates,source_altitudes,grade=local_source_evidence(p,places,local);adj=adjacencies(edges)
        if gates:print("CW5_GATE_DIAGNOSTIC",json.dumps({"city":c["id"],"gates":gates},ensure_ascii=False),flush=True)
        outbound,inbound=origin_costs(c,nodes,edges,adj)
        rows=[]
        for r,old in zip(c["rows"],fixed):
            id=r["id"];place=places.get(id);type_=None;result=None;dem="not-required";count=0;good=0;state="catalogue-missing";lengths=None;peak_reference=None;peak_source=None
            if place:
                type_=place.get("t") or place.get("c")
                pts,links,costs,uncertain=sample(place,local.get(id,()),nodes,edges,outbound,inbound,grade if type_=="sommet" else ())
                count=len(pts)
                if type_=="sommet":
                    place=dict(place)
                    relevant=[i for i,q in enumerate(pts) if graph.length(q[:2],r["target"])<=62 and i not in uncertain]
                    elevations,dem=terrain([r["target"]]+[pts[i] for i in relevant])
                    peak_reference=place.get("ele")
                    peak_source="catalogue"
                    if not isinstance(peak_reference,(int,float)):
                        peak_reference=source_altitudes.get(id)
                        peak_source="pinned-OSM-ele"
                    if peak_reference is None:
                        peak_reference=elevations[0];peak_source="IGN-model-at-summit"
                    place["ele"]=peak_reference
                    for i,z in zip(relevant,elevations[1:]):pts[i][2]=z
                raw=subprocess.check_output(["node",str(ROOT/"cw5-discovery-qualify.cjs")],input=json.dumps([{"id":id,"place":place,"points":pts}]),text=True)
                valid=json.loads(raw)[0]["qualified"]
                if type_=="sommet":
                    valid=[ok and q[2] is not None and isinstance(place.get("ele"),(int,float)) for ok,q in zip(valid,pts)]
                good=sum(valid);lengths=coverage(links,valid);result=proof(pts,links,costs,valid)
                state="qualified-sampled-approach" if result else "no-20m-reciprocal-proof"
            ref=r["orsMeters"]
            score="reference-unavailable" if ref is None else "game-rule-coherent" if result and within_tolerance(result["arrivalMeters"],ref) else "game-rule-detour" if result else state
            row={"id":id,"name":r["name"],"focus":id in FOCUS,"type":type_,"polygonVertices":len(place.get("poly") or []) if place else None,"catalogueAltitude":place.get("ele") if place else None,"terrain":dem,"peakReferenceAltitude":peak_reference,"peakReferenceSource":peak_source,"coverage":lengths,"sampleCount":count,"qualifyingSamples":good,"proof":result,"gameFlag":score,"fixed":old}
            rows.append(row);print("CW5_DISCOVERY_RULE",json.dumps({"city":c["id"],**row},ensure_ascii=False),flush=True)
        report["cities"].append({"id":c["id"],"rows":rows,"gateDiagnostics":gates});write(out/"report.json",report)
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
    assert coverage(links+[(b,a,w) for a,b,w in links],[True]*12)["totalQualifyingSampledMeters"]==22
    assert coverage(links,[True]*5+[False]+[True]*6)["components"]==2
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
