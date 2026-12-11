"""Public OSM pedestrian graph for album eligibility, not turn-by-turn navigation.
Edges meet only at shared OSM node IDs, never at geometric crossings or adjacent H3 cells.
"""
import argparse, collections, json, math, pathlib, re
WALK = {"footway","path","track","pedestrian","living_street","residential","service","unclassified","tertiary","tertiary_link","secondary","secondary_link","primary","primary_link","steps","cycleway","bridleway","road"}
YES = {"yes","designated","permissive","official"}
def allowed(t):
    if t.get("highway") not in WALK or t.get("area") == "yes": return False
    if any(t.get(k) for k in ("foot:conditional","access:conditional","oneway:foot:conditional")): return False
    if t.get("foot") and t.get("foot") not in YES: return False
    if t.get("access") and t.get("access") not in YES and t.get("foot") not in YES: return False
    if t.get("highway") in {"cycleway","bridleway","primary","primary_link","secondary","secondary_link","road"} and t.get("foot") not in YES and t.get("sidewalk") not in {"yes","both","left","right"}: return False
    return t.get("ford") in (None,"no") and not t.get("construction") and not t.get("proposed")
def blocked(t):
    if t.get("foot:conditional") or t.get("access:conditional"): return True
    if t.get("foot") and t.get("foot") not in YES: return True
    if t.get("access") and t.get("access") not in YES and t.get("foot") not in YES: return True
    return bool(t.get("barrier") and t.get("barrier") not in {"no","bollard","cycle_barrier","entrance"} and t.get("foot") not in YES) or t.get("ford") not in (None,"no")
def direction(t):
    v=t.get("oneway:foot")
    return 1 if v in {"yes","1","true"} else -1 if v=="-1" else 0 if v in {None,"no","0","false"} else None
def length(a,b):
    return math.hypot((a[1]-b[1])*111320*math.cos(math.radians((a[0]+b[0])/2)),(a[0]-b[0])*111195)
def tiles(a,b):
    return [(y,x) for y in range(math.floor(min(a[0],b[0])*10),math.floor(max(a[0],b[0])*10)+1) for x in range(math.floor(min(a[1],b[1])*10),math.floor(max(a[1],b[1])*10)+1)]
def build(source,out,bounds,version):
    import osmium
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,60}",version): raise ValueError("Invalid version")
    south,west,north,east=bounds
    root=pathlib.Path(out);folder=root/version;folder.mkdir(parents=True,exist_ok=False)
    grid=collections.defaultdict(list)
    class Graph(osmium.SimpleHandler):
        def __init__(self): super().__init__();self.bad=set();self.count=0
        def node(self,n):
            if blocked(dict(n.tags)): self.bad.add(n.id)
        def way(self,w):
            t=dict(w.tags);d=direction(t)
            if not allowed(t) or d is None: return
            it=iter(w.nodes);prev=next(it,None)
            for b in it:
                a=prev;prev=b
                if a.ref==b.ref or a.ref in self.bad or b.ref in self.bad: continue
                if not a.location.valid() or not b.location.valid(): continue
                p=(round(a.location.lat,6),round(a.location.lon,6));q=(round(b.location.lat,6),round(b.location.lon,6))
                if not all(south<=v[0]<=north and west<=v[1]<=east for v in (p,q)): continue
                dist=length(p,q)
                if not 0<dist<=2000: continue
                row=[a.ref,b.ref,*p,*q,d]
                for tile in tiles(p,q): grid[tile].append(row)
                self.count+=1
    handler=Graph();handler.apply_file(str(source),locations=True,idx="flex_mem")
    if handler.count<100: raise ValueError("Insufficient network")
    names=[]
    # Explicit empty tiles distinguish no paths from missing downloads.
    for y in range(math.floor(south*10),math.floor(north*10)+1):
        for x in range(math.floor(west*10),math.floor(east*10)+1):
            name=f"{y}_{x}";names.append(name)
            with (folder/(name+".json")).open("w") as f:json.dump({"version":version,"tile":name,"edges":grid.get((y,x),[])},f,separators=(",",":"))
    index={"schema":1,"version":version,"bounds":bounds,"tiles":names,"edges":handler.count,"license":"ODbL 1.0; © OpenStreetMap contributors","note":"Mapped pedestrian connectivity; not a guarantee of access."}
    with (root/"index.json").open("w") as f:json.dump(index,f,separators=(",",":"))
    print(f"{handler.count} edges, {len(names)} tiles")
def selftest():
    assert allowed({"highway":"footway"})
    assert not allowed({"highway":"footway","access":"private"})
    assert not allowed({"highway":"footway","foot:conditional":"no @ (sunset-sunrise)"})
    assert not allowed({"highway":"primary"})
    assert blocked({"barrier":"gate"}) and not blocked({"barrier":"gate","foot":"yes"})
    assert direction({"oneway:foot":"-1"})==-1
    assert len(tiles((45.09,5.09),(45.11,5.11)))==4
    print("Access filtering, barrier and tile tests passed")
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--selftest",action="store_true");p.add_argument("--source");p.add_argument("--out");p.add_argument("--bounds",nargs=4,type=float);p.add_argument("--version")
    a=p.parse_args()
    if a.selftest:selftest()
    else:build(a.source,a.out,a.bounds,a.version)
