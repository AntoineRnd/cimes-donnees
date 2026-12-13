"""CW5 staged local experiments: one extraction, one scan per city, global
rollback on new anomalies. Raw source tests only; no deployment or navigation."""
import argparse,collections,gc,gzip,hashlib,itertools,json,math,pathlib,pickle,tempfile
import atlas_walk_graph as graph
import atlas_walk_publish as cw4
from atlas_walk_components import metres
from atlas_walk_corridor_audit import adjacencies,dijkstra
from atlas_walk_cw5_kerb_audit import candidate as kerb_candidate, compare as legacy_compare
from atlas_walk_cw5_barrier_audit import box
from atlas_walk_cw5_exclusion_batch import merged_boxes,extract_one,write

STAGES=("baseline","kerb","sidewalk-lateral","pedestrian-contour","destination","attachment-ties","night-closures")
# Stable stage IDs are used in edge dependency masks. Change execution order, not IDs.
ORDER=(0,1,2,5,3,4,6)
HELD={"destination":"Requires endpoint-only access semantics; never unlock through-traffic globally.",
      "night-closures":"Requires time-dependent opening evidence; static albums cannot assume a park is open."}
def sidewalk(t):
    # Explicit separate/no/ambiguous sidewalk cannot create a road edge.
    if graph.allowed(t) or t.get("sidewalk") in ("separate","no","none"):return False
    if not any(t.get(k)=="yes" for k in ("sidewalk:left","sidewalk:right","sidewalk:both")):return False
    if t.get("sidewalk:both") in ("no","separate") and t.get("sidewalk:both")!="yes":return False
    if any(t.get("sidewalk:"+s)=="separate" for s in ("left","right")):return False
    return graph.allowed({**t,"sidewalk":"yes"})

def contour(t,closed):
    # Only public pedestrian closed areas; original OSM nodes and perimeter
    # edges, never an invented diagonal, no arbitrary spatial connections.
    return closed and t.get("highway")=="pedestrian" and t.get("area")=="yes" and not any(t.get(k) for k in ("opening_hours","fee","locked","barrier")) and graph.allowed({**t,"area":"no"})

def scan(source,bounds):
    import osmium
    w,s,e,n=bounds
    class Handler(osmium.SimpleHandler):
        def __init__(self):
            super().__init__();self.bad={};self.nodes={};self.edges={}
        def node(self,node):
            t=dict(node.tags)
            if graph.blocked(t):self.bad[node.id]=kerb_candidate(t)
        def way(self,way):
            t=dict(way.tags);d=graph.direction(t)
            if d is None:return
            stage=None if not graph.allowed(t) else 0
            if stage is None and sidewalk(t):stage=2
            if stage is None and contour(t,way.is_closed()):stage=3
            if stage is None:return
            for a,b in itertools.pairwise(way.nodes):
                if a.ref==b.ref or not a.location.valid() or not b.location.valid():continue
                if any(x in self.bad and not self.bad[x] for x in (a.ref,b.ref)):continue
                p=(round(a.location.lat,6),round(a.location.lon,6));q=(round(b.location.lat,6),round(b.location.lon,6))
                if not all(s<=v[0]<=n and w<=v[1]<=e for v in (p,q)) or not 0<graph.length(p,q)<=2000:continue
                u,v,dd=a.ref,b.ref,d
                self.nodes[u]=p;self.nodes[v]=q
                if u>v:u,v,dd=v,u,-dd
                # Dependencies stored as a bit mask, so rolling back kerb does
                # not silently retain later edges that rely on a kerb.
                mask=(1<<stage if stage else 0)|(2 if a.ref in self.bad or b.ref in self.bad else 0)
                k=(u,v,dd);weight=metres(p,q)
                previous=self.edges.get(k)
                if previous is None:self.edges[k]=(weight,{mask})
                else:
                    assert previous[0]==weight
                    previous[1].add(mask)
    h=Handler();h.apply_file(str(source),locations=True,idx="flex_mem")
    return h.nodes,h.edges

def select(edges,accepted):
    mask=sum(1<<i for i in accepted if i in (1,2,3))
    return {k:w for k,(w,requirements) in edges.items() if any(r&mask==r for r in requirements)}

def within_tolerance(meters,reference):
    return meters<=1.5*reference or meters-reference<=150

def evaluate(city,nodes,edges,ties,audit_edges=None):
    if not ties:
        rows=legacy_compare(city,nodes,edges)
        for r,ref in zip(rows,city["rows"]):
            if r["flag"]=="detour-review" and within_tolerance(r["meters"],ref["orsMeters"]):
                r["flag"]="within-ratio-threshold"
        return rows
    adj=adjacencies(edges);fine=collections.defaultdict(list)
    for (a,b,d),w in edges.items():
        for k in cw4.tiles(nodes[a],nodes[b],200):fine[k].append((a,b,d,w))
    def snap(p,maximum):
        rows=set()
        for k in cw4.area(p,maximum,200):rows.update(fine.get(k,()))
        hit,other=cw4.snap(p,rows,nodes,maximum)
        if not hit:return None,"no-hit"
        if other and not all(cw4.local_equivalent(hit,t,adj) for t in other):return None,"ambiguous"
        return hit,"equivalent" if other else "direct"
    origin,why=snap(city["center"],100)
    distances=dijkstra(adj,cw4.endpoints(origin,True),24000) if origin else {}
    rows=[]
    for r in city["rows"]:
        hit,attachment=snap(r["target"],60)
        diagnostic=None
        if r["id"]=="w55071957" and audit_edges is not None:
            local=set()
            for k in cw4.area(r["target"],60,200):local.update(fine.get(k,()))
            nearest,others=cw4.snap(r["target"],local,nodes,60)
            def describe(h):
                gap,a,b,d,w,t=h
                requirements=audit_edges[(a,b,d)][1]
                return {"gap_m":round(gap,4),"nodes":[a,b],"direction":d,
                        "weight_m":w,"stage_masks":sorted(requirements),
                        "requires_contour":all(mask&8 for mask in requirements),
                        "coordinates":[nodes[a],nodes[b]],"fraction":round(t,6)}
            def network_cost(x,y):
                seeds=[(a,c-x[0]) for a,c in cw4.endpoints(x,True)]
                ends=[(a,c-y[0]) for a,c in cw4.endpoints(y,False)]
                best=dijkstra(adj,seeds,25)
                value=min((best.get(a,math.inf)+c for a,c in ends),default=math.inf)
                return round(value,4) if math.isfinite(value) else None
            diagnostic={"legacy_strict_would_reject":bool(others),
                        "resolved_by_reciprocal_rule":bool(nearest and others and hit),
                        "nearest":describe(nearest) if nearest else None,
                        "ties":[{**describe(h),"gap_delta_m":round(h[0]-nearest[0],4),
                                 "equivalent":cw4.local_equivalent(nearest,h,adj),
                                 "nearest_to_tie_m_within_25":network_cost(nearest,h),
                                 "tie_to_nearest_m_within_25":network_cost(h,nearest)} for h in others]}
        meters=None
        if origin and hit:
            cost=min((distances.get(a,math.inf)+w for a,w in cw4.endpoints(hit,False)),default=math.inf)
            if math.isfinite(cost):meters=math.ceil(cost)
        ratio=meters/r["orsMeters"] if meters is not None and r["orsMeters"] else None
        flag="reference-unavailable" if r["orsMeters"] is None else "origin-unresolved" if not origin else "missing-attachment" if not hit else "unreachable-or-over-24km" if meters is None else "within-ratio-threshold" if within_tolerance(meters,r["orsMeters"]) else "detour-review"
        rows.append({"id":r["id"],"name":r["name"],"origin":why,"attachment":attachment,"meters":meters,"ratio":ratio,"flag":flag,"endpoint_gap_m":round(hit[0],2) if hit else None,**({"bartholdi_snap":diagnostic} if diagnostic is not None else {})})
    return rows

def guard(previous,current,refs):
    issues=[]
    for old,new,r in zip(previous,current,refs):
        # Flag substantially shorter routes for manual review; ORS is not
        # shortest-path truth. Require both a relative and absolute difference.
        if old["flag"]=="within-ratio-threshold" and new["flag"]!="within-ratio-threshold":
            issues.append({"id":r["id"],"reason":"previous-coherent-route-regressed"})
        m=new["meters"];ref=r["orsMeters"];o=old["meters"]
        if m is not None and ref is not None and m<.7*ref and ref-m>50 and (o is None or o-m>50):
            issues.append({"id":r["id"],"reason":"new-short-route-review","meters":m,"orsMeters":ref})
    return issues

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
    union=out.parent/"cw5-stages-union.osm.pbf";polygon=out/"union.geojson"
    write(polygon,{"type":"Feature","properties":{},"geometry":{"type":"MultiPolygon","coordinates":[[[[x,y],[z,y],[z,u],[x,u],[x,y]]] for x,y,z,u in merged_boxes(list(boxes.values()))]}})
    extract_one(source,union,["--polygon",str(polygon)])
    cache=out.parent/"cw5-stage-cache";cache.mkdir(exist_ok=True)
    # Private runner-generated cache, not untrusted pickle input.
    for c in cities:
        p=cache/(c["id"]+".osm.pbf")
        extract_one(union,p,["--bbox",",".join(map(str,boxes[c["id"]]))])
        nodes,edges=scan(p,boxes[c["id"]])
        with gzip.open(cache/(c["id"]+".pkl.gz"),"wb",compresslevel=1) as f:pickle.dump((nodes,edges),f)
        print("CW5_STAGE_EXTRACT",c["id"],len(nodes),len(edges),flush=True)
        del nodes,edges;gc.collect()
    union.unlink()
    report={"status":"running-not-certified","source_sha256":actual,"referenceReportSha256":spec["referenceReportSha256"],"detourRule":"ratio > 1.5 AND excess > 150 m","limitations":["Raw graph simulation; not packed CW5 qualification","No ORS calls, no national graph generation, no publishing","Tie resolution (stable stage ID 5) now precedes pedestrian contours (stable ID 3); geometry boundaries and expanded summit radius need catalogue evidence; restricted-site public approach needs explicit eligibility review","Stage 4 and 6 held rather than relax access restrictions"],"stages":[]}
    accepted=[];previous=None;refs=[r for c in cities for r in c["rows"]]
    for i in ORDER:
        name=STAGES[i]
        if name in HELD:
            record={"stage":name,"status":"held","reason":HELD[name],"accepted":list(accepted),"score":report["stages"][-1]["effectiveScore"]}
            record["effectiveScore"]=record["score"]
        else:
            proposed=accepted+([i] if i else [])
            rows=[]
            for c in cities:
                with gzip.open(cache/(c["id"]+".pkl.gz"),"rb") as f:nodes,all_edges=pickle.load(f)
                edges=select(all_edges,proposed)
                rows.extend({"city":c["id"],**r} for r in evaluate(c,nodes,edges,5 in proposed,all_edges))
                del nodes,all_edges,edges;gc.collect()
            counts=dict(collections.Counter(r["flag"] for r in rows))
            issues=guard(previous,rows,refs) if previous is not None else []
            if not issues:
                accepted=proposed;previous=rows
            effective=dict(collections.Counter(r["flag"] for r in previous))
            record={"stage":name,"status":"rolled-back-review" if issues else "accepted-in-simulation","accepted":list(accepted),"score":counts,"effectiveScore":effective,"issues":issues,"rows":rows}
        report["stages"].append(record)
        write(out/"report.json",report)
        print("CW5_STAGE_SUMMARY",json.dumps({k:v for k,v in record.items() if k!="rows"}),flush=True)
        for r in record.get("rows",[]):print("CW5_STAGE_ROUTE",json.dumps({"stage":name,**r},ensure_ascii=False),flush=True)
    report["status"]="staged-local-comparison-complete-not-certified";write(out/"report.json",report)

def selftest():
    assert sidewalk({"highway":"secondary","sidewalk:right":"yes"})
    assert not sidewalk({"highway":"secondary","sidewalk:right":"yes","sidewalk:left":"separate"})
    assert not sidewalk({"highway":"secondary","sidewalk:right":"yes","foot":"no"})
    assert contour({"highway":"pedestrian","area":"yes"},True)
    assert not contour({"highway":"pedestrian","area":"yes","access":"private"},True)
    assert not contour({"highway":"pedestrian","area":"yes"},False)
    ed={(1,2,0):(10,{0}),(2,3,0):(10,{2}),(3,4,0):(10,{6})}
    assert len(select(ed,[2]))==1 and len(select(ed,[1,2]))==3
    assert within_tolerance(50,22.2) and not within_tolerance(963,621)
    assert within_tolerance(1500,1000) and within_tolerance(250,100) and not within_tolerance(251,100)
    assert ORDER.index(5)<ORDER.index(3) and set(ORDER)==set(range(len(STAGES)))
    assert guard([{"flag":"within-ratio-threshold","meters":100}],[{"flag":"within-ratio-threshold","meters":10}],[{"id":"x","orsMeters":100}])
    print("Staged local policy isolation, access guards and rollback checks passed")
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--selftest",action="store_true");p.add_argument("--source",type=pathlib.Path);p.add_argument("--fixtures",type=pathlib.Path);p.add_argument("--out",type=pathlib.Path)
    a=p.parse_args()
    if a.selftest:selftest()
    else:main(a.source,a.fixtures,a.out)
