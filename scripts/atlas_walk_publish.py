"""Publish the tested CW4 corridor format and conservative mapped pedestrian cell mask.
Pilot only; not navigation. All geometry and place attachments are public.
"""
import collections, gzip, json, math, pathlib, sys, os
import h3
from atlas_walk_components import metres
from atlas_walk_corridors import reduce_corridors, selftest
from atlas_walk_corridor_audit import CENTERS, varint, signed, adjacencies, dijkstra

def tile(p,factor):return (math.floor(p[0]*factor),math.floor(p[1]*factor))
def tiles(p,q,factor):
    a,b=tile(p,factor),tile(q,factor)
    return [(y,x) for y in range(min(a[0],b[0]),max(a[0],b[0])+1) for x in range(min(a[1],b[1]),max(a[1],b[1])+1)]
def area(center,radius,factor):
    lat,lon=center
    dy=radius/110540;dx=radius/(111000*math.cos(math.radians(lat)))
    return tiles((lat-dy,lon-dx),(lat+dy,lon+dx),factor)
def compress(data):return gzip.compress(data,compresslevel=9,mtime=0)
def pack_links(rows):
    # Sort by source; delta source, signed target relative to source, exact weight+direction.
    # No anchor coordinates or local lookup table on the transit graph.
    raw=bytearray(b"CW4");raw+=varint(len(rows));prev=0
    for a,b,d,w in sorted(rows):
        assert a<=b and d in (-1,0,1) and w>0
        raw+=varint(a-prev)+varint(b-a)+varint(3*w+d+1);prev=a
    return bytes(raw)
def unpack_links(raw):
    assert raw[:3]==b"CW4";i=3
    def read():
        nonlocal i
        n=shift=0
        while True:
            if i>=len(raw) or shift>56:raise ValueError("Invalid varint")
            b=raw[i];i+=1;n|=(b&127)<<shift
            if b<128:return n
            shift+=7
    n=read();rows=[];a=0
    for _ in range(n):
        a+=read();b=a+read();v=read()
        rows.append((a,b,v%3-1,v//3))
    assert i==len(raw)
    return rows

def project(p,center):
    return ((p[1]-center[1])*111320*math.cos(math.radians(center[0])),(p[0]-center[0])*111195)
def snap(p,rows,nodes,maximum):
    hits=[]
    for a,b,d,w in rows:
        x,y=project(nodes[a],p);u,v=project(nodes[b],p)
        dx,dy=u-x,v-y;norm=dx*dx+dy*dy
        if not norm:continue
        t=max(0,min(1,-(x*dx+y*dy)/norm))
        gap=math.hypot(x+t*dx,y+t*dy)
        if gap<=maximum:hits.append((gap,a,b,d,w,t))
    hits.sort()
    if not hits:return None,[]
    h=hits[0]
    ties=[x for x in hits[1:] if x[0]-h[0]<1 and not ({x[1],x[2]}&{h[1],h[2]})]
    return h,ties
def endpoints(h,start):
    gap,a,b,d,w,t=h;out=[]
    if (d<=0 if start else d>=0) or t==0:out.append((a,gap+t*w))
    if (d>=0 if start else d<=0) or t==1:out.append((b,gap+(1-t)*w))
    return out
def local_equivalent(a,b,adj):
    def reaches(x,y):
        # Exclude straight-line snap gaps from the network-only connection cost.
        start=[(n,c-x[0]) for n,c in endpoints(x,True)]
        end=[(n,c-y[0]) for n,c in endpoints(y,False)]
        best=dijkstra(adj,start,25)
        return any(best.get(n,math.inf)+c<=25 for n,c in end)
    return reaches(a,b) and reaches(b,a)
def attach(hit,start,owner,inner,dense):
    out={}
    for a,c in endpoints(hit,start):
        k=dense[owner[a]];cost=math.ceil(c+inner[a])
        out[k]=min(cost,out.get(k,cost))
    return sorted(out.items())

def main(root):
    selftest()
    src=root/"walk/v1";index=json.loads((src/"index.json").read_text())
    version=index["version"]+"-cw4-"+os.environ.get("GITHUB_RUN_ID","local")+"-"+os.environ.get("GITHUB_RUN_ATTEMPT","1")
    out=root/"walk/v4";folder=out/version
    folder.mkdir(parents=True,exist_ok=False)
    meta={"schema":4,"version":version,"source":index["version"],"bounds":index["bounds"],"factor":40,"snapFactor":200,"resolution":10,"tiles":{"transit":{},"places":{},"snap":{},"access":{}},"license":"ODbL 1.0; © OpenStreetMap contributors","note":"Mapped pedestrian access only; no guarantee of physical access. Pilot coverage only."}
    def save(kind,k,payload,count):
        name=f"{k[0]}_{k[1]}";directory=folder/kind;directory.mkdir(exist_ok=True)
        (directory/(name+".gz")).write_bytes(payload)
        meta["tiles"][kind][name]=[count,len(payload)]
    nodes={};edges={}
    for name in index["tiles"]:
        j=json.loads((src/index["version"]/(name+".json")).read_text())
        for a,b,lat,lon,lat2,lon2,d in j["edges"]:
            p,q=(lat,lon),(lat2,lon2);nodes[a]=p;nodes[b]=q
            if a>b:a,b=b,a;d=-d
            edges[a,b,d]=metres(p,q)
    anchors,links,owner,inner=reduce_corridors(nodes,edges)
    # Spatially ordered IDs make nearby links smaller. IDs are snapshot-scoped.
    dense={a:i for i,a in enumerate(sorted(anchors,key=lambda a:(tile(anchors[a],40),anchors[a],a)))}
    transit=collections.defaultdict(list)
    for (a,b,d),w in links.items():
        u,v=dense[a],dense[b]
        if u>v:u,v=v,u;d=-d
        for k in tiles(anchors[a],anchors[b],40):transit[k].append((u,v,d,w))
    sizes={}
    for k,rows in transit.items():
        raw=pack_links(rows);payload=compress(raw)
        assert unpack_links(gzip.decompress(payload))==sorted(rows)
        sizes[k]=len(payload)
        save('transit',k,payload,len(rows))
    print("Transit binary roundtrip passed for",len(sizes),"tiles",flush=True)
    del transit
    # Snap tiles cover every segment bounding box; raw segment topology and
    # exact weights preserved. Source only needs tiles within 100m, not all geometry.
    fine=collections.defaultdict(list);factor=200
    for (a,b,d),w in edges.items():
        for k in tiles(nodes[a],nodes[b],factor):fine[k].append((a,b,d,w))
    def local_rows(p,maximum):
        rows=set()
        for k in area(p,maximum,factor):rows.update(fine.get(k,()))
        return rows
    # Precompute exact public catalogue attachments. Coordinates pin mappings
    # to the matching place version; unresolved locations are omitted.
    s,w,n,e=index["bounds"];places={}
    for f in (root/"data/rhone-alpes/lieux").glob("*.json"):
        if f.name=="index.json":continue
        for p in json.loads(f.read_text()).get("elements",[]):
            if isinstance(p.get("lat"),(int,float)) and isinstance(p.get("lon"),(int,float)) and s<=p["lat"]<=n and w<=p["lon"]<=e:places[p["id"]]=p
    mappings=collections.defaultdict(list);unknown=0
    for p in places.values():
        pos=(p["lat"],p["lon"]);hit,ties=snap(pos,local_rows(pos,60),nodes,60)
        if not hit or ties:unknown+=1;continue
        mappings[tile(pos,40)].append([p["id"],round(pos[0]*1e6),round(pos[1]*1e6),attach(hit,False,owner,inner,dense)])
    place_bytes={}
    for k,rows in mappings.items():
        payload=compress(json.dumps(sorted(rows),separators=(",",":")).encode());place_bytes[k]=len(payload)
        save("places",k,payload,len(rows))
    snap_sizes={}
    for k,edges_in_tile in fine.items():
        rows=[]
        for a,b,d,w in sorted(set(edges_in_tile)):
            rows.append([a,b,*[round(v*1e6) for v in nodes[a]],*[round(v*1e6) for v in nodes[b]],d,w,dense[owner[a]],inner[a],dense[owner[b]],inner[b]])
        payload=compress(json.dumps(rows,separators=(",",":")).encode());snap_sizes[k]=len(payload)
        save("snap",k,payload,len(rows))
    # Fixed r10 exploration mask from the same conservative graph, independent of display size.
    # Sample actual retained segments; never count disconnected hex adjacency as a route.
    eligible=set()
    for a,b,d in edges:
        p,q=nodes[a],nodes[b];steps=max(1,math.ceil(edges[a,b,d]/12))
        for i in range(steps+1):
            t=i/steps;eligible.add(h3.latlng_to_cell(p[0]+(q[0]-p[0])*t,p[1]+(q[1]-p[1])*t,10))
    access=collections.defaultdict(list)
    for cell in eligible:access[tile(h3.cell_to_latlng(cell),40)].append(cell)
    for k,cells in access.items():
        payload=compress(json.dumps(sorted(cells),separators=(",",":")).encode());save("access",k,payload,len(cells))
    print("Fixed H3 access mask:",len(eligible),"cells",len(access),"tiles",flush=True)
    adj=adjacencies(edges)
    report={"schema":1,"note":"Measured gzip payload sizes, no published graph, network transport headers/index excluded. Exact source snapping retains local geometry. Public catalogue attachments precomputed conservatively.","dataset":index["version"],"centers":{}}
    def source_payload(center):
        return sum(snap_sizes.get(k,0) for k in area(center,100,factor))
    for name,center in CENTERS.items():
        ks=area(center,12150,40);hit,ties=snap(center,local_rows(center,100),nodes,100)
        resolved=bool(hit and all(local_equivalent(hit,x,adj) for x in ties))
        # Diagnostic only: a public benchmark center is not a user's actual camp.
        # Nearby alternatives show whether the ambiguity is localized; no automatic move.
        nearby=[]
        if not resolved:
            for dy,dx in [(20,0),(-20,0),(0,20),(0,-20),(40,0),(-40,0),(0,40),(0,-40)]:
                p=(center[0]+dy/111195,center[1]+dx/(111320*math.cos(math.radians(center[0]))))
                a,b=snap(p,local_rows(p,100),nodes,100)
                if a and all(local_equivalent(a,x,adj) for x in b):nearby.append([dy,dx])
        row={"transit_gzip":sum(sizes.get(k,0) for k in ks),"catalogue_attachments_gzip":sum(place_bytes.get(k,0) for k in ks),"camp_geometry_gzip":source_payload(center),"camp_status":"ok" if resolved else "ambiguous_or_missing","nearby_public_test_offsets_m":nearby,"ties":len(ties)}
        row["total_gzip"]=row["transit_gzip"]+row["catalogue_attachments_gzip"]+row["camp_geometry_gzip"]
        report["centers"][name]=row
        print(name,json.dumps(row),flush=True)
    report.update({"catalogue_total":len(places),"catalogue_without_attachment":unknown,"roundtrip_tiles":len(sizes)})
    meta["report"]=report
    meta["counts"]={k:len(v) for k,v in meta["tiles"].items()}
    meta["bytes"]=sum(row[1] for v in meta["tiles"].values() for row in v.values())
    assert meta["bytes"]<200_000_000 and len(eligible)>1000
    assert all(row[1]<=2_000_000 for v in meta["tiles"].values() for row in v.values())
    (out/"index.json").write_text(json.dumps(meta,separators=(",",":")))
    print("Published pilot bytes",meta["bytes"],"tile counts",meta["counts"],flush=True)
if __name__=="__main__":main(pathlib.Path(sys.argv[1] if len(sys.argv)>1 else "."))
