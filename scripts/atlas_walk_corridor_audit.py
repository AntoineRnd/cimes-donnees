"""Benchmark reduced H3 component distances vs full OSM graph on real public catalogue.
The benchmark deliberately uses the SAME exact graph attachments on both sides.
It tests compression and topology, not a deployable on-device snapping method.
No user location, activity or private data is used.
"""
import collections, gzip, heapq, json, math, pathlib, sys, time
from atlas_walk_components import metres, tile_keys
from atlas_walk_corridors import reduce_corridors, selftest

LIMIT=12000
CENTERS={"Grenoble":[45.1885,5.7245],"La Tronche":[45.2068,5.7373],
         "Vizille":[45.0777,5.7719],"Saint-Ismier":[45.248,5.828],
         "Saint-Nizier-du-Moucherotte":[45.170,5.630],
         "Le Sappey-en-Chartreuse":[45.262,5.777]}
def varint(x):
    assert isinstance(x,int) and x>=0
    b=bytearray()
    while x>=128:b.append((x&127)|128);x>>=7
    b.append(x);return b
def signed(x):return varint(2*x if x>=0 else -2*x-1)
def pack(points,edges,ids):
    # Global dense IDs preserve identity across tile borders; local indices
    # preserve topology and coordinate deltas preserve exact microdegrees.
    p=bytearray(b"CW3")
    p+=varint(len(points)//3)+varint(len(edges)//4)
    lastid=lastlat=lastlon=0
    for i in range(0,len(points),3):
        a,lat,lon=points[i:i+3];idx=ids[a]
        p+=signed(idx-lastid)+signed(lat-lastlat)+signed(lon-lastlon)
        lastid,lastlat,lastlon=idx,lat,lon
    a0=b0=0
    for a,b,d,w in sorted(tuple(edges[i:i+4]) for i in range(0,len(edges),4)):
        p+=signed(a-a0)+signed(b-b0)+varint(d)+varint(w)
        a0,b0=a,b
    return bytes(p)

def adjacencies(edges):
    out=collections.defaultdict(list)
    for (a,b,d),w in edges.items():
        if d>=0:out[a].append((b,w))
        if d<=0:out[b].append((a,w))
    return out

def dijkstra(adj,seeds,limit):
    best={};q=[]
    for a,w in seeds:
        if w<=limit and w<best.get(a,math.inf):
            best[a]=w;heapq.heappush(q,(w,a))
    while q:
        w,a=heapq.heappop(q)
        if best[a]!=w:continue
        for b,c in adj.get(a,()):
            v=w+c
            if v<=limit and v<best.get(b,math.inf):
                best[b]=v;heapq.heappush(q,(v,b))
    return best

def bench(center,nodes,edges,adj,reduced,owner,inner,places):
    lat,lon=center;cos=math.cos(math.radians(lat));scale=160
    def proj(p):return ((p[1]-lon)*111320*cos,(p[0]-lat)*111195)
    positions={a:proj(p) for a,p in nodes.items() if abs(p[0]-lat)<.14 and abs(p[1]-lon)<.21}
    bins=collections.defaultdict(list)
    for (a,b,d),w in edges.items():
        if a not in positions or b not in positions:continue
        p,q=positions[a],positions[b]
        if min(math.hypot(*p),math.hypot(*q))>LIMIT+2200:continue
        for y in range(math.floor(min(p[1],q[1])/scale),math.floor(max(p[1],q[1])/scale)+1):
            for x in range(math.floor(min(p[0],q[0])/scale),math.floor(max(p[0],q[0])/scale)+1):
                bins[x,y].append((a,b,d,w))
    def snap(p,maximum,resolve_local=False):
        rows=set()
        for x in range(math.floor((p[0]-maximum)/scale),math.floor((p[0]+maximum)/scale)+1):
            for y in range(math.floor((p[1]-maximum)/scale),math.floor((p[1]+maximum)/scale)+1):
                rows.update(bins.get((x,y),()))
        hits=[]
        for a,b,d,w in rows:
            x,y=positions[a];u,v=positions[b];dx,dy=u-x,v-y
            norm=dx*dx+dy*dy
            if not norm:continue
            t=max(0,min(1,((p[0]-x)*dx+(p[1]-y)*dy)/norm))
            gap=math.hypot(p[0]-x-t*dx,p[1]-y-t*dy)
            if gap<=maximum:hits.append((gap,a,b,d,w,t))
        hits.sort()
        if not hits:return None
        hit=hits[0]
        ambiguous=[h for h in hits[1:] if h[0]-hit[0]<1 and not ({h[1],h[2]}&{hit[1],hit[2]})]
        if ambiguous:
            if not resolve_local:return None
            # Only resolve ties with a short, actual bidirectional pedestrian path.
            # Never seed separate components simply because their geometry is close.
            def reachable(a,b):
                costs=dijkstra(adj,ends(a,True),25)
                return any(costs.get(v,math.inf)+w<=25 for v,w in ends(b,False))
            if not all(reachable(hit,h) and reachable(h,hit) for h in ambiguous):return None
        return hit
    def ends(hit,start):
        gap,a,b,d,w,t=hit
        out=[]
        if (d<=0 if start else d>=0) or t==0:out.append((a,gap+t*w))
        if (d>=0 if start else d<=0) or t==1:out.append((b,gap+(1-t)*w))
        return out
    source=snap((0,0),100,True)
    if not source:return {"status":"ambiguous_or_missing_camp_attachment","places":[]}
    begin=time.monotonic();exact=dijkstra(adj,ends(source,True),LIMIT);full_ms=round((time.monotonic()-begin)*1000)
    start=[(owner[a],w+inner[a]) for a,w in ends(source,True)]
    begin=time.monotonic();small=dijkstra(reduced,start,LIMIT);small_ms=round((time.monotonic()-begin)*1000)
    rows=[];over=under=0
    for p in places:
        pos=proj((p["lat"],p["lon"]))
        if math.hypot(*pos)>LIMIT:continue
        hit=snap(pos,60)
        d1=d2=math.inf
        if hit:
            for a,w in ends(hit,False):
                d1=min(d1,exact.get(a,math.inf)+w)
                d2=min(d2,small.get(owner[a],math.inf)+inner[a]+w)
            sg,sa,sb,sd,sw,st=source;g,a,b,d,w,t=hit
            if (sa,sb,sd)==(a,b,d) and ((d>=0 and t>=st) or (d<=0 and t<=st)):
                direct=sg+g+abs(t-st)*w;d1=min(d1,direct);d2=min(d2,direct)
        # Compare with identical rounded positive weights, not against real-world access.
        if d2<=LIMIT and (d1>LIMIT or d2+1e-6<d1):under+=1
        if d1<=LIMIT and d2>LIMIT:over+=1
        rows.append({"place":p,"full":math.ceil(d1) if d1<=LIMIT else None,"reduced":math.ceil(d2) if d2<=LIMIT else None})
    assert under==0, f"Reduced route is shorter than reference for {under} places"
    stats={"status":"ok","places":rows,"full_ms_linux":full_ms,"reduced_ms_linux":small_ms,"full_nodes":len(exact),"reduced_nodes":len(small),"false_positive":under,"missed":over,"full_eligible":sum(x["full"] is not None for x in rows),"reduced_eligible":sum(x["reduced"] is not None for x in rows)}
    return stats

def main(root):
    src=root/"walk/v1";index=json.loads((src/"index.json").read_text())
    selftest()
    nodes={};edges={}
    for name in index["tiles"]:
        j=json.loads((src/index["version"]/(name+".json")).read_text())
        for a,b,lat,lon,lat2,lon2,d in j["edges"]:
            p,q=(lat,lon),(lat2,lon2);nodes[a]=p;nodes[b]=q
            if a>b:a,b=b,a;d=-d
            edges[a,b,d]=metres(p,q)
    anchors,links,owner,inner=reduce_corridors(nodes,edges)
    print(f"Corridor graph: {len(anchors):,} anchors, {len(links):,} links",flush=True)
    dense={a:i for i,a in enumerate(sorted(anchors))}
    grid=collections.defaultdict(lambda:[set(),[]])
    for a,p in anchors.items():grid[next(tile_keys(p,p))][0].add(a)
    for (a,b,d),weight in links.items():
        for k in tile_keys(anchors[a],anchors[b]):
            ids,rows=grid[k];ids.update((a,b));rows.append((a,b,d,weight))
    s,w,n,e=index["bounds"];packed={}
    for k in tile_keys((s,w),(n,e)):
        ids,rows=grid.pop(k,(set(),[]));ids=sorted(ids);local={a:i for i,a in enumerate(ids)}
        points=[v for a in ids for v in (a,round(anchors[a][0]*1e6),round(anchors[a][1]*1e6))]
        flat=[v for a,b,d,weight in rows for v in (local[a],local[b],d,weight)]
        raw=json.dumps({"nodes":points,"edges":flat},separators=(",",":")).encode()
        binary=pack(points,flat,dense)
        packed[k]=(len(raw),len(gzip.compress(raw,mtime=0)),len(binary),len(gzip.compress(binary,mtime=0)))
    assert not grid
    del anchors,dense
    # Real catalogue matching the app's public region files on this branch.
    s,w,n,e=index["bounds"];places={}
    for f in (root/"data/rhone-alpes/lieux").glob("*.json"):
        if f.name=="index.json":continue
        for p in json.loads(f.read_text()).get("elements",[]):
            if isinstance(p.get("lat"),(int,float)) and isinstance(p.get("lon"),(int,float)) and s<=p["lat"]<=n and w<=p["lon"]<=e:
                places[p["id"]]={k:p[k] for k in ("id","n","c","t","lat","lon","unnamed","ret","private","access") if k in p}
    adj=adjacencies(edges);reduced=adjacencies(links)
    report={"schema":1,"note":"Shared exact OSM snapping, exact corridor weights, conservative nearest-anchor attachments. Camp ambiguity resolved only with <=25m mapped bidirectional connection. Not an iPhone benchmark or real-world access guarantee.","dataset":index["version"],"catalogue":json.loads((root/"data/rhone-alpes/lieux/index.json").read_text())["version"],"centers":{}}
    for name,center in CENTERS.items():
        lat,lon=center;dy=(LIMIT+150)/110540;dx=(LIMIT+150)/(111000*math.cos(math.radians(lat)))
        keys=list(tile_keys((lat-dy,lon-dx),(lat+dy,lon+dx)))
        if not all(k in packed for k in keys):
            print(name,"outside pilot");continue
        sizes=[sum(packed[k][i] for k in keys) for i in range(4)]
        result=bench(center,nodes,edges,adj,reduced,owner,inner,list(places.values()))
        result.update({"center":center,"bytes":{"json":sizes[0],"gzip_json":sizes[1],"binary":sizes[2],"gzip_binary":sizes[3]}})
        print(name,json.dumps({k:v for k,v in result.items() if k!="places"},ensure_ascii=False),flush=True)
        report["centers"][name]=result
    out=root/"walk/audit";out.mkdir(exist_ok=True)
    (out/"comparison-corridors.json").write_text(json.dumps(report,ensure_ascii=False,separators=(",",":")))
    assert any(v["status"]=="ok" for v in report["centers"].values())
if __name__=="__main__":main(pathlib.Path(sys.argv[1] if len(sys.argv)>1 else "."))
