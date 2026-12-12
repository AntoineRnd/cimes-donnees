"""Isolated sparse CW5 graph adapter. No changes to the legacy pilot publisher.
The only algorithmic difference is removal of the density floor; eligibility,
barriers, directions, clipping and node identity remain the original code.
"""
import collections, json, math, pathlib, re
from atlas_walk_graph import allowed, blocked, direction, length, tiles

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
    names=[]
    # Explicit empty tiles distinguish no paths from missing downloads.
    for y in range(math.floor(south*10),math.floor(north*10)+1):
        for x in range(math.floor(west*10),math.floor(east*10)+1):
            name=f"{y}_{x}";names.append(name)
            with (folder/(name+".json")).open("w") as f:json.dump({"version":version,"tile":name,"edges":grid.get((y,x),[])},f,separators=(",",":"))
    index={"schema":1,"version":version,"bounds":bounds,"tiles":names,"edges":handler.count,"license":"ODbL 1.0; © OpenStreetMap contributors","note":"Mapped pedestrian connectivity; not a guarantee of access."}
    with (root/"index.json").open("w") as f:json.dump(index,f,separators=(",",":"))
    print(f"{handler.count} edges, {len(names)} tiles")
