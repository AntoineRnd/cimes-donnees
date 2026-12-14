"""CW5 non-overlapping geographic packs — qualification, NOT live iPhone format.

A pack owns each raw segment, compressed link, place attachment and H3 cell once.
Global identity is the OSM node ID from a single source snapshot.
Local extraction halo is temporary only; nothing is published twice.
"""
import argparse, collections, gzip, hashlib, json, math, os, pathlib, struct, subprocess, tempfile
import h3
import atlas_walk_graph as graph
import atlas_walk_publish as cw4
from atlas_walk_partition_corridors import reduce_corridors
from atlas_walk_components import metres
from atlas_walk_corridor_audit import adjacencies, dijkstra, varint
from atlas_walk_national import BENCHMARKS, stage_catalogue

STEP=.25
RADIUS=12000
HALO=2300
SNAP_FACTOR=100
def key(p):
    return tuple(math.floor(v/STEP) for v in p)
def name(k):
    return f"s{k[0]}_{k[1]}"
def bounds(k):
    return [k[0]*STEP,k[1]*STEP,(k[0]+1)*STEP,(k[1]+1)*STEP]
def request_keys(center,radius):
    lat,lon=center
    dy=radius/110540;dx=radius/(111000*math.cos(math.radians(lat)))
    a,b=key((lat-dy,lon-dx)),key((lat+dy,lon+dx))
    return {(y,x) for y in range(a[0],b[0]+1) for x in range(a[1],b[1]+1)}
def edge_owner(p,q):
    return min(key(p),key(q))
def near_boundary(p,q):
    if key(p)!=key(q):return True
    s,w,n,e=bounds(key(p))
    # A place (60m) or camp (100m) in the adjacent cell may snap here.
    # Make both endpoints stable anchors if this segment's bbox approaches a border.
    dy=120/110540
    dx=120/(111000*math.cos(math.radians(max(abs(s),abs(n)))))
    return min(p[0],q[0])-s<=dy or n-max(p[0],q[0])<=dy or min(p[1],q[1])-w<=dx or e-max(p[1],q[1])<=dx
def partition(nodes,edges):
    intern=collections.defaultdict(dict);cross=collections.defaultdict(dict)
    grouped_nodes=collections.defaultdict(dict);forced=collections.defaultdict(set)
    raw=collections.defaultdict(list)
    for (a,b,d),w in sorted(edges.items()):
        p,q=nodes[a],nodes[b];u,v=key(p),key(q)
        grouped_nodes[u][a]=p;grouped_nodes[v][b]=q
        raw[min(u,v)].append((a,b,d,w))
        if near_boundary(p,q):forced[u].add(a);forced[v].add(b)
        if u==v:intern[u][a,b,d]=w
        else:cross[min(u,v)][a,b,d]=w
    owner={};inner={};packed={}
    for k,ns in grouped_nodes.items():
        anchors,links,ow,dist=reduce_corridors(ns,intern.get(k,{}),forced=forced[k])
        assert all(ow[a]==a and dist[a]==0 for a in forced[k])
        owner.update(ow);inner.update(dist)
        packed[k]={**links,**cross.get(k,{})}
        assert all(edge_owner(nodes[a],nodes[b])==k for a,b,d in packed[k])
    assert len(owner)==len(nodes)
    assert sum(map(len,raw.values()))==len(edges)
    return packed,raw,owner,inner
def gzip_json(v):
    return gzip.compress(json.dumps(v,separators=(",",":"),ensure_ascii=False).encode(),compresslevel=9,mtime=0)
def links_bytes(rows):
    # CW5 retains CW4 delta encoding but uses globally stable OSM IDs (safe JS integers).
    # Current CW4 client deliberately cannot decode CW5.
    r=sorted((a,b,d,w) for (a,b,d),w in rows.items())
    assert all(0<a<b<2**53 and d in (-1,0,1) and 0<w<=100000 for a,b,d,w in r)
    data=bytearray(b"CW5");data+=varint(len(r));prev=0
    for a,b,d,w in r:
        data+=varint(a-prev)+varint(b-a)+varint(3*w+d+1);prev=a
    assert cw4.unpack_links(b"CW4"+data[3:])==r
    return gzip.compress(data,compresslevel=9,mtime=0)
def write_pack(path,k,blocks):
    parts=[];index={};off=0
    for label,(payload,count) in sorted(blocks.items()):
        index[label]={"offset":off,"bytes":len(payload),"count":count,
                      "sha256":hashlib.sha256(payload).hexdigest()}
        parts.append(payload);off+=len(payload)
    head=json.dumps({"schema":5,"id":name(k),"bounds":bounds(k),"blocks":index},separators=(",",":")).encode()
    with path.open("wb") as f:
        f.write(b"CWP5"+struct.pack("<I",len(head))+head)
        for p in parts:f.write(p)
    assert path.stat().st_size==8+len(head)+off
    return {"file":path.name,"bounds":bounds(k),"bytes":path.stat().st_size,"header_bytes":8+len(head),"header_sha256":hashlib.sha256(b"CWP5"+struct.pack("<I",len(head))+head).hexdigest(),
            "sha256":hashlib.file_digest(path.open("rb"),"sha256").hexdigest(),"blocks":index}
def resolved_place_hit(pos,local,nodes,adj):
    """Match the reader's arrival anchor: choose nearest only after every
    non-shared tied segment has a reciprocal real connection within 25m.
    Do not merge anchor costs across ambiguous geometries."""
    hit,ties=cw4.snap(pos,local,nodes,60)
    if not hit:return None,"no-hit"
    if ties and not all(cw4.local_equivalent(hit,t,adj) for t in ties):
        return None,"unresolved-tie"
    return hit,"equivalent-tie" if ties else "direct"

def selected_graph(source,box):
    """Exactly the existing access filter; retain only verified edge endpoints."""
    from atlas_walk_cw5_staged_audit import scan,select
    from atlas_walk_cw5_endpoint_audit import ACCEPTED
    south,west,north,east=box
    nodes,staged=scan(source,[west,south,east,north])
    edges=select(staged,ACCEPTED)
    used={v for a,b,d in edges for v in (a,b)}
    assert used<=nodes.keys(),"Missing graph endpoints"
    return {a:p for a,p in nodes.items() if a in used},edges

def consolidated_raw(source,box,sparse_reference=None):
    """The benchmark density threshold is not a national geographic invariant.
    A sparse national extract must exactly match a direct bounded scan of its
    authenticated regional parent; an extraction discrepancy remains fatal."""
    nodes,edges=selected_graph(source,box)
    if len(edges)<100:
        if sparse_reference is None:raise AssertionError("Benchmark graph below minimum density")
        ref_nodes,ref_edges=selected_graph(sparse_reference,box)
        assert nodes==ref_nodes and edges==ref_edges,"Sparse extraction differs from authenticated regional source"
        print("CW5_SPARSE_GRAPH_VERIFIED",json.dumps({"box":box,"nodes":len(nodes),"edges":len(edges),"referenceEdges":len(ref_edges),"empty":not edges}),flush=True)
    return nodes,edges

def selftest():
    graph.selftest()
    for c in [(48.8566,2.3522),(47.996,-4.102),(48.2713,1.6256)]:
        assert key(c) in request_keys(c,RADIUS+150)
    # A real shared node on a grid crossing, one directed continuation, and
    # a geometrically close but topologically disconnected path.
    ns={1:(48,1.249),2:(48,1.2499),3:(48,1.2501),4:(48,1.251),5:(48,1.252),
        6:(48.00001,1.2499),7:(48.00001,1.2501)}
    ed={(1,2,0):50,(2,3,0):14,(3,4,0):50,(4,5,1):50,(6,7,0):14}
    p,raw,own,inner=partition(ns,ed)
    merged={}
    for k,rows in p.items():
        assert not merged.keys()&rows.keys()
        merged.update(rows)
        links_bytes(rows)
    assert own[2]==2 and own[3]==3
    d=dijkstra(adjacencies(merged),[(own[1],inner[1])],12000)
    assert d[5]==164 and 6 not in d and 7 not in d
    assert 1 not in dijkstra(adjacencies(merged),[(5,0)],12000)
    assert len({x[:3] for rows in raw.values() for x in rows})==len(ed)
    # Two equal parallel paths, connected through a short real edge, then disconnected.
    ns={1:(45.00005,4.99995),2:(45.00005,5.00005),3:(44.99995,4.99995),4:(44.99995,5.00005)}
    ed={(1,2,0):8,(3,4,0):8,(1,3,0):12}
    rows=[(1,2,0,8),(3,4,0,8)]
    hit,reason=resolved_place_hit((45,5),rows,ns,adjacencies(ed))
    assert hit and reason=="equivalent-tie"
    del ed[1,3,0]
    assert resolved_place_hit((45,5),rows,ns,adjacencies(ed))==(None,"unresolved-tie")
    ed[1,3,1]=12
    assert resolved_place_hit((45,5),rows,ns,adjacencies(ed))==(None,"unresolved-tie")
    print("Non-overlap: unique segment ownership, global border anchors, direction, disconnected paths and CW5 roundtrip OK")
def build(source,output,city,keys_override=None,source_scope="regional benchmark; regional border coverage not certified",source_sha256=None,consolidated=False,discovery_witness=False,max_approaches=1,reference_ids=None,terrain_cache=None,terrain_demand_only=False):
    if discovery_witness and not consolidated:raise ValueError("Witness requires consolidated graph")
    if keys_override is None:
        _,center=BENCHMARKS[city]
        keys=request_keys(center,RADIUS+150)
    else:
        keys=set(keys_override)
        if not keys:raise ValueError("Empty pack selection")
        center=(sum(k[0]+.5 for k in keys)*STEP/len(keys),sum(k[1]+.5 for k in keys)*STEP/len(keys))
    s=min(bounds(k)[0] for k in keys);w=min(bounds(k)[1] for k in keys)
    n=max(bounds(k)[2] for k in keys);e=max(bounds(k)[3] for k in keys)
    dy=HALO/110540;dx=HALO/(111000*math.cos(math.radians(n+dy)))
    box=[s-dy,w-dx,n+dy,e+dx]
    output.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="cimes-cw5-") as tmp:
        work=pathlib.Path(tmp);cut=work/"extract.pbf"
        subprocess.run(["osmium","extract","-b",f"{box[1]-.02},{box[0]-.02},{box[3]+.02},{box[2]+.02}","-s","complete_ways",str(source),"-o",str(cut),"--overwrite"],check=True)
        if consolidated:
            nodes,edges=consolidated_raw(cut,box,source if keys_override is not None and source_scope=="national staged shard; not live" else None)
            if terrain_cache is None:cut.unlink()
        else:
            graph.build(cut,work/"raw",box,"cw5-"+city);cut.unlink()
            index=json.loads((work/"raw/index.json").read_text())
            nodes={};edges={}
            for t in index["tiles"]:
                file=work/"raw"/index["version"]/(t+".json")
                for a,b,y,x,z,u,d in json.loads(file.read_text())["edges"]:
                    p,q=(y,x),(z,u)
                    assert nodes.setdefault(a,p)==p and nodes.setdefault(b,q)==q
                    if a>b:a,b=b,a;d=-d
                    edges[a,b,d]=metres(p,q)
                file.unlink()
        print("Unique raw graph:",len(nodes),"nodes",len(edges),"edges",flush=True)
        packed,raw,owner,inner=partition(nodes,edges)
        network=None
        if discovery_witness:
            from atlas_walk_cw5_witness import ReciprocalComponents
            compact_adj=collections.defaultdict(dict)
            for k,links in packed.items():
                if k not in keys:continue
                for (a,b,d),weight in links.items():
                    if d>=0:compact_adj[a][b]=min(compact_adj[a].get(b,math.inf),weight)
                    if d<=0:compact_adj[b][a]=min(compact_adj[b].get(a,math.inf),weight)
            network=ReciprocalComponents(nodes,compact_adj)
        # One owner per catalogue place. Temporary raw halo enables cross-border snaps.
        # All near-border raw endpoints are forced, even when the neighbour is partial.
        stage_catalogue(work,[s,w,n,e])
        catalogue=json.loads((work/"data/rhone-alpes/lieux/all-regions.json").read_text())["elements"]
        if reference_ids is not None:catalogue=[p for p in catalogue if p["id"] in reference_ids]
        fine=collections.defaultdict(list)
        for a,b,d in edges:
            for k in cw4.tiles(nodes[a],nodes[b],200):fine[k].append((a,b,d,edges[a,b,d]))
        place_rows=collections.defaultdict(list);unknown=0
        place_reasons=collections.Counter();local_adj=adjacencies(edges);summit_status={}
        grade=set()
        if terrain_cache is not None:
            from atlas_walk_cw5_discovery_audit import graph_edges,local_source_evidence
            peaks={p["id"]:p for p in catalogue if (p.get("t") or p.get("c"))=="sommet"}
            if peaks:
                _,_,grade=local_source_evidence(cut,peaks,graph_edges(peaks,nodes,edges))
            cut.unlink()
        for p in catalogue:
            pos=(p["lat"],p["lon"]);k=key(pos)
            if k not in keys:continue
            summit=(p.get("t") or p.get("c"))=="sommet"
            if terrain_demand_only and not summit:continue
            local=set()
            if discovery_witness:
                from atlas_walk_cw5_witness import witness
                from atlas_walk_cw5_discovery_audit import site_bounds
                x,y,z,u=site_bounds(p)
                if graph.length((y,x),(u,z))>10000:
                    unknown+=1;place_reasons["geometry-too-large"]+=1
                    if summit:summit_status[p["id"]]="no-path"
                    continue
                for f in cw4.tiles((y,x),(u,z),200):local.update(fine.get(f,()))
                row,reason=witness(p,{r[:3] for r in local},nodes,edges,owner,inner,k,key,max_approaches,terrain_cache,grade,network)
                place_reasons[reason]+=1
                if summit:summit_status[p["id"]]="qualified" if row else "altitude-missing" if reason.startswith("summit-") else "no-path"
                if row is None:unknown+=1
                else:place_rows[k].append(row)
                continue
            for f in cw4.area(pos,60,200):local.update(fine.get(f,()))
            hit,reason=resolved_place_hit(pos,local,nodes,local_adj)
            place_reasons[reason]+=1
            if not hit:unknown+=1;continue
            for node in hit[1:3]:
                if key(nodes[node])!=k:assert owner[node]==node and inner[node]==0
            attach={}
            for a,cost in cw4.endpoints(hit,False):
                anchor=owner[a];cost=math.ceil(cost+inner[a])
                attach[anchor]=min(cost,attach.get(anchor,cost))
            place_rows[k].append([p["id"],round(pos[0]*1e6),round(pos[1]*1e6),sorted(attach.items())])
        (output/"summit-status.json").write_text(json.dumps(summit_status,sort_keys=True))
        if terrain_demand_only:
            return {"status":"terrain-demand-only-not-publishable","summits":len(summit_status)}
        del fine,catalogue,local_adj,network
        if discovery_witness:del compact_adj
        masks=collections.defaultdict(set)
        for a,b,d in edges:
            p,q=nodes[a],nodes[b];steps=max(1,math.ceil(edges[a,b,d]/12))
            for i in range(steps+1):
                t=i/steps;cell=h3.latlng_to_cell(p[0]+(q[0]-p[0])*t,p[1]+(q[1]-p[1])*t,10)
                k=key(h3.cell_to_latlng(cell))
                if k in keys:masks[k].add(cell)
        manifests={};snap_query=set(cw4.area(center,1150,SNAP_FACTOR))
        for k in sorted(keys):
            blocks={"links":(links_bytes(packed.get(k,{})),len(packed.get(k,{}))),
                    "places":(gzip_json(sorted(place_rows[k])),len(place_rows[k])),
                    "access":(gzip_json(sorted(masks[k])),len(masks[k]))}
            snaps=collections.defaultdict(list)
            for a,b,d,weight in raw.get(k,()):
                p,q=nodes[a],nodes[b];mid=((p[0]+q[0])/2,(p[1]+q[1])/2)
                y,x=cw4.tile(mid,SNAP_FACTOR)
                snaps[f"snap_{y}_{x}"].append([a,b,*[round(v*1e6) for v in p],*[round(v*1e6) for v in q],d,weight,owner[a],inner[a],owner[b],inner[b]])
            for lab,rows in snaps.items():blocks[lab]=(gzip_json(sorted(rows)),len(rows))
            path=output/(name(k)+".cwp")
            manifests[name(k)]=write_pack(path,k,blocks)
        full=sum(x["bytes"] for x in manifests.values())
        headers=sum(x["header_bytes"] for x in manifests.values())
        verification=headers;links_count=0;snap_count=0
        for m in manifests.values():
            for lab,row in m["blocks"].items():
                if lab=="links":links_count+=row["count"]
                if lab in ("links","places") or (lab.startswith("snap_") and tuple(map(int,lab.split("_")[1:])) in snap_query):
                    verification+=row["bytes"]
                    if lab.startswith("snap_"):snap_count+=row["count"]
        access_names={name(k) for k in request_keys(center,5150)}
        mask_bytes=sum(m["header_bytes"]+m["blocks"]["access"]["bytes"] for k,m in manifests.items() if k in access_names)
        report={"schema":5,"city":city,"center":center,"radius_m":RADIUS,
                "ownership_grid_degrees":STEP,"pack_count":len(keys),"whole_pack_download_bytes":full,
                "selective_verification_bytes":verification,"selective_5km_mask_bytes":mask_bytes,
                "headers_bytes":headers,"links":links_count,"snap_rows_requested":snap_count,
                "unattached_places":unknown,"place_attachment_reasons":dict(place_reasons),"raw_segments_stored":sum(len(raw.get(k,())) for k in keys),
                "source_scope":source_scope,"source_sha256":source_sha256,
                "graph_policy":"lot25-selected-experimental" if consolidated else "legacy",
                "attachment_policy":("discovery-witness-v2-experimental" if max_approaches>1 else "discovery-witness-v1-experimental") if discovery_witness else "legacy-point-snap; discovery-zone consolidation pending",
                "reference_only":reference_ids is not None,
                "status":"qualification-only; not live client compatible"}
        (output/"report.json").write_text(json.dumps(report,indent=2))
        (output/"manifest.json").write_text(json.dumps({"schema":5,"report":report,"packs":manifests},separators=(",",":")))
        print(json.dumps(report,indent=2),flush=True)
        return {"schema":5,"report":report,"packs":manifests}
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--selftest",action="store_true");p.add_argument("--city",choices=sorted(BENCHMARKS))
    p.add_argument("--source",type=pathlib.Path);p.add_argument("--out",type=pathlib.Path)
    p.add_argument("--consolidated-graph",action="store_true",help="Experimental topology only; not production qualification")
    a=p.parse_args()
    if a.selftest:selftest();return
    if not a.city or not a.source or not a.out:p.error("city, source, out required")
    build(a.source,a.out,a.city,consolidated=a.consolidated_graph)
if __name__=="__main__":main()
