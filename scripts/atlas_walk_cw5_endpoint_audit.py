"""Lot 23: evidence-only endpoint variants. No inferred area traversal,
no access changes, no published graph or inflated fixed-endpoint score."""
import argparse,collections,gc,hashlib,itertools,json,math,pathlib
import atlas_walk_graph as graph
import atlas_walk_publish as cw4
from atlas_walk_corridor_audit import adjacencies,dijkstra
from atlas_walk_cw5_staged_audit import scan,select,evaluate,within_tolerance
from atlas_walk_cw5_barrier_audit import box
from atlas_walk_cw5_exclusion_batch import merged_boxes,extract_one,write

ACCEPTED=(1,2,5,3)
RESTRICTED={"a10026728"}
def source_key(id):
    prefix=id[0];n=int(id[1:])
    if prefix=="a":return ("r" if n%2 else "w",n//2)
    return prefix,n

def unrestricted(t):
    # No assumption of opening hours, fee, permission or destination access.
    return (t.get("access") in (None,"yes","designated","permissive","official")
            and t.get("foot") in (None,"yes","designated","permissive","official")
            and not any(t.get(k) for k in ("access:conditional","foot:conditional","oneway:foot:conditional","opening_hours","fee","locked","barrier","construction","proposed"))
            and t.get("ford") in (None,"no"))

def surface(t):
    return unrestricted(t) and (t.get("leisure")=="park" or
           (t.get("highway")=="pedestrian" and t.get("area")=="yes"))

def public_way(t):
    return unrestricted(t) and (t.get("highway") in ("footway","pedestrian","path","steps","living_street")
            or t.get("foot") in ("yes","designated","official")) and graph.direction(t) is not None

def site_metadata(source,city):
    import osmium
    wanted={source_key(r["id"]):r["id"] for r in city["rows"]}
    result={}
    class H(osmium.SimpleHandler):
        def node(self,n):
            key=("n",n.id)
            if key in wanted:result[wanted[key]]={"kind":"node","osmId":n.id,"tags":dict(n.tags),"boundary":[]}
        def way(self,w):
            key=("w",w.id)
            if key in wanted:
                tags=dict(w.tags);closed=len(w.nodes)>3 and w.is_closed()
                refs=[a.ref for a in w.nodes] if closed else []
                result[wanted[key]]={"kind":"closed-way" if closed else "open-way","osmId":w.id,"tags":tags,"boundary":refs}
        def relation(self,r):
            key=("r",r.id)
            if key in wanted:result[wanted[key]]={"kind":"relation-not-assembled","osmId":r.id,"tags":dict(r.tags),"boundary":[]}
    H().apply_file(str(source),locations=False)
    return result

def endpoint_evidence(source,city,metadata,nodes,edges):
    import osmium
    targets={r["id"]:r["target"] for r in city["rows"]}
    boundary_ids=collections.defaultdict(set)
    for id,m in metadata.items():
        if surface(m["tags"]):
            for n in m["boundary"]:boundary_ids[n].add(id)
    fine=collections.defaultdict(set)
    for id,p in targets.items():
        for k in cw4.area(p,100,200):fine[k].add(id)
    nearby=collections.defaultdict(set);border=collections.defaultdict(set)
    class H(osmium.SimpleHandler):
        def way(self,w):
            t=dict(w.tags)
            if not public_way(t):return
            d=graph.direction(t)
            for a,b in itertools.pairwise(w.nodes):
                u,v,dd=a.ref,b.ref,d
                if u>v:u,v,dd=v,u,-dd
                k=(u,v,dd)
                if k not in edges:continue
                for n in (u,v):
                    for id in boundary_ids.get(n,()):border[id].add(n)
                for tile in cw4.tiles(nodes[u],nodes[v],200):
                    for id in fine.get(tile,()):nearby[id].add(k)
    H().apply_file(str(source),locations=False)
    return nearby,border

def origin_costs(city,nodes,edges,adj):
    set_of_tiles=set(cw4.area(city['center'],100,200))
    rows=[(a,b,d,w) for (a,b,d),w in edges.items()
          if any(k in set_of_tiles for k in cw4.tiles(nodes[a],nodes[b],200))]
    hit,ties=cw4.snap(city["center"],rows,nodes,100)
    if not hit or not all(cw4.local_equivalent(hit,t,adj) for t in ties):return {},{}
    reverse=collections.defaultdict(list)
    for a,items in adj.items():
        for b,w in items:reverse[b].append((a,w))
    return dijkstra(adj,cw4.endpoints(hit,True),24000),dijkstra(reverse,cw4.endpoints(hit,False),24000)

def approach_candidates(p,local,nodes,edges,outbound,inbound,radius):
    options=[]
    for a,b,d in local:
        hit,_=cw4.snap(p,[(a,b,d,edges[a,b,d])],nodes,radius)
        if not hit:continue
        gap=hit[0]
        # Only the mapped path to its projected point is measured. The gap
        # to a site is not a traversable edge and is never added to the graph.
        arrive=min((outbound.get(n,math.inf)+w-gap for n,w in cw4.endpoints(hit,False)),default=math.inf)
        depart=min((inbound.get(n,math.inf)+w-gap for n,w in cw4.endpoints(hit,True)),default=math.inf)
        if math.isfinite(arrive) and math.isfinite(depart):
            options.append({"gap_m":round(gap,3),"outbound_m":math.ceil(arrive),"return_m":math.ceil(depart)})
    return min(options,key=lambda x:(x["gap_m"],x["outbound_m"],x["return_m"])) if options else None

def boundary_candidate(p,ids,nodes,outbound,inbound):
    options=[]
    for n in ids:
        if n not in outbound or n not in inbound:continue
        gap=graph.length(p,nodes[n])
        options.append({"gap_m":round(gap,3),"outbound_m":math.ceil(outbound[n]),"return_m":math.ceil(inbound[n]),"within_center_60m":gap<=60})
    return min(options,key=lambda x:(not x["within_center_60m"],x["outbound_m"],x["gap_m"])) if options else None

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
    union=out.parent/"cw5-endpoints-union.osm.pbf";polygon=out/"union.geojson"
    write(polygon,{"type":"Feature","properties":{},"geometry":{"type":"MultiPolygon","coordinates":[[[[x,y],[z,y],[z,u],[x,u],[x,y]]] for x,y,z,u in merged_boxes(list(boxes.values()))]}})
    extract_one(source,union,["--polygon",str(polygon)])
    report={"status":"running-not-certified","source_sha256":actual,"referenceReportSha256":spec["referenceReportSha256"],"fixedEndpointRule":"ratio > 1.5 AND excess > 150 m","acceptedGraphStages":list(ACCEPTED),"limitations":["Alternative endpoints have distinct meaning and do not increase the fixed-endpoint ORS score.","Only actual mapped paths and reciprocal connectivity, no traversal of a polygon assumed.","Closed ways only; relations and point-to-area identity require further evidence.","Summit radius does not demonstrate physical summit access.","Restricted-site approaches do not imply permission to enter."],"cities":[]}
    for c in cities:
        p=out.parent/(c["id"]+"-endpoints.osm.pbf")
        extract_one(union,p,["--bbox",",".join(map(str,boxes[c["id"]]))])
        nodes,all_edges=scan(p,boxes[c["id"]]);edges=select(all_edges,ACCEPTED)
        baseline=evaluate(c,nodes,edges,True,all_edges)
        del all_edges;gc.collect()
        meta=site_metadata(p,c)
        near,border=endpoint_evidence(p,c,meta,nodes,edges)
        adj=adjacencies(edges)
        outbound,inbound=origin_costs(c,nodes,edges,adj)
        rows=[]
        for r,old in zip(c["rows"],baseline):
            id=r["id"];m=meta.get(id,{"kind":"not-found","tags":{},"boundary":[]})
            public60=approach_candidates(r["target"],near.get(id,()),nodes,edges,outbound,inbound,60)
            summit=approach_candidates(r["target"],near.get(id,()),nodes,edges,outbound,inbound,100) if m["tags"].get("natural")=="peak" else None
            b=boundary_candidate(r["target"],border.get(id,()),nodes,outbound,inbound)
            row={"id":id,"name":r["name"],"fixed":old,"siteKind":m["kind"],"siteTags":{k:v for k,v in m["tags"].items() if k in ("name","natural","leisure","highway","area","access","foot","opening_hours","fee","building","historic","tourism")},"boundaryNodeCount":len(m["boundary"]),"mappedPublicBorderNodeCount":len(border.get(id,())),"boundaryApproach":b,"summit100":summit,"public60":public60,"restrictedSitePublic60":public60 if id in RESTRICTED else None}
            rows.append(row)
            print("CW5_ENDPOINT_EVIDENCE",json.dumps({"city":c["id"],**row},ensure_ascii=False),flush=True)
        report["cities"].append({"id":c["id"],"rows":rows})
        write(out/"report.json",report)
        del nodes,edges,adj,outbound,inbound,near,border
        p.unlink();gc.collect()
    union.unlink()
    rows=[r for c in report["cities"] for r in c["rows"]]
    report["summary"]={"fixed":dict(collections.Counter(r["fixed"]["flag"] for r in rows)),"boundaryCandidates":sum(r["boundaryApproach"] is not None for r in rows),"summit100Candidates":sum(r["summit100"] is not None for r in rows),"restrictedSitePublic60Candidates":sum(r["restrictedSitePublic60"] is not None for r in rows)}
    report["status"]="endpoint-evidence-complete-not-certified"
    write(out/"report.json",report)
    print("CW5_ENDPOINT_SUMMARY",json.dumps(report["summary"]),flush=True)

def selftest():
    assert source_key("a100") == ("w",50) and source_key("a101")==("r",50)
    assert surface({"leisure":"park"}) and not surface({"leisure":"park","access":"private"})
    assert not public_way({"highway":"footway","access":"customers"})
    assert not public_way({"highway":"footway","access:conditional":"no @ (night)"})
    ns={1:(45,5),2:(45,5.0001)}
    e={(1,2,0):9}
    p=(45,5.00005)
    assert approach_candidates(p,e,ns,e,{1:0},{},60) is None
    assert approach_candidates(p,e,ns,e,{1:0},{1:0},60)["gap_m"]==0
    assert boundary_candidate(p,[1],ns,{1:10},{1:10})["within_center_60m"]
    assert within_tolerance(50,22.2) and not within_tolerance(963,621)
    print("Endpoint evidence, reciprocal mapped path, restricted access and score separation checks passed")
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--selftest",action="store_true");p.add_argument("--source",type=pathlib.Path);p.add_argument("--fixtures",type=pathlib.Path);p.add_argument("--out",type=pathlib.Path)
    a=p.parse_args()
    if a.selftest:selftest()
    else:main(a.source,a.fixtures,a.out)
