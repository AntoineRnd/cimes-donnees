"""Atlas: conservative weighted H3 component graph, from public OSM pilot.
Each vertex is a real OSM node. Merge only bidirectional paths inside one H3 cell.
Different disconnected components in the same cell stay distinct. Inter-component
edges use actual paths through representative nodes; weights are upper bounds
for that mapped route. Not for navigation. Requires h3>=4,<5.
"""
import collections, heapq, json, math, pathlib, sys
import h3
RES=10
FACTOR=40

def metres(p,q):
    lat,lon=p;lat2,lon2=q
    # Round up and add margin for the local geographic approximation.
    return max(1,math.ceil(1.015*math.hypot((lat2-lat)*111195,(lon2-lon)*111320*math.cos(math.radians((lat+lat2)/2)))))
def tile_keys(p,q):
    for y in range(math.floor(min(p[0],q[0])*FACTOR),math.floor(max(p[0],q[0])*FACTOR)+1):
        for x in range(math.floor(min(p[1],q[1])*FACTOR),math.floor(max(p[1],q[1])*FACTOR)+1):
            yield f"{y}_{x}"
def reduce_graph(nodes,edges):
    cells={a:h3.latlng_to_cell(*p,RES) for a,p in nodes.items()}
    parent={a:a for a in nodes}
    def find(a):
        while parent[a]!=a:
            parent[a]=parent[parent[a]];a=parent[a]
        return a
    internal=collections.defaultdict(list)
    for (a,b,d),w in edges.items():
        if d==0 and cells[a]==cells[b]:
            u,v=find(a),find(b)
            if u!=v:parent[max(u,v)]=min(u,v)
            internal[a].append((b,w));internal[b].append((a,w))
    groups=collections.defaultdict(list)
    for a in nodes:groups[find(a)].append(a)
    anchors={};owner={};dist={}
    for group in groups.values():
        center=h3.cell_to_latlng(cells[group[0]])
        rep=min(group,key=lambda a:(metres(nodes[a],center),a))
        anchors[rep]=nodes[rep]
        for a in group:owner[a]=rep
        dist[rep]=0;q=[(0,rep)]
        while q:
            w,a=heapq.heappop(q)
            if dist[a]!=w:continue
            for b,d in internal[a]:
                nw=w+d
                if nw<dist.get(b,math.inf):
                    dist[b]=nw;heapq.heappush(q,(nw,b))
        assert all(a in dist for a in group)
    del internal,parent,groups,cells
    links={}
    def add(a,b,w):
        k=(a,b)
        if w<links.get(k,math.inf):links[k]=w
    for (a,b,d),w in edges.items():
        u,v=owner[a],owner[b]
        if u==v:continue
        cost=dist[a]+w+dist[b]
        if d>=0:add(u,v,cost)
        if d<=0:add(v,u,cost)
    # Combine equal reciprocal weights into one bidirectional edge.
    out={}
    for (a,b),w in links.items():
        if links.get((b,a))==w:
            if a<b:out[(a,b,0)]=w
        else:out[(a,b,1)]=w
    return anchors,out,owner,dist

def selftest():
    # Four distinct nodes in one hexagon; only one pair connected.
    c=h3.latlng_to_cell(45.18,5.72,RES);lat,lon=h3.cell_to_latlng(c)
    nodes={1:(lat,lon),2:(lat+.00001,lon),3:(lat,lon+.00001),4:(lat-.00001,lon)}
    edges={(1,2,0):3,(2,4,1):4}
    anchors,links,owner,dist=reduce_graph(nodes,edges)
    assert owner[1]==owner[2] and owner[1]!=owner[3] and owner[1]!=owner[4]
    assert len(anchors)==3 and len(links)==1
    assert (owner[1],owner[4],1) in links and links[(owner[1],owner[4],1)]>=4
    print("Disconnected components and one-way pedestrian edges preserved")

def main(src,dst):
    index=json.loads((src/"index.json").read_text())
    version=index["version"]+"-h3c"
    nodes={};edges={}
    for name in index["tiles"]:
        j=json.loads((src/index["version"]/(name+".json")).read_text())
        assert j["version"]==index["version"] and j["tile"]==name
        for a,b,lat,lon,lat2,lon2,d in j["edges"]:
            p,q=(lat,lon),(lat2,lon2)
            for k,v in ((a,p),(b,q)):
                assert nodes.setdefault(k,v)==v,"Inconsistent OSM node"
            if a>b:a,b=b,a;d=-d
            key=(a,b,d)
            edges[key]=metres(p,q)
    print(f"Input {len(nodes):,} nodes and {len(edges):,} unique edges")
    anchors,links,owner,dist=reduce_graph(nodes,edges)
    print(f"Reduced {len(anchors):,} components and {len(links):,} weighted links")
    del nodes,edges,owner,dist
    grid=collections.defaultdict(lambda:[set(),[]])
    for a,p in anchors.items():grid[next(tile_keys(p,p))][0].add(a)
    for (a,b,d),w in links.items():
        for k in tile_keys(anchors[a],anchors[b]):
            ids,rows=grid[k];ids.update((a,b));rows.append((a,b,d,w))
    folder=dst/version;folder.mkdir(parents=True,exist_ok=False)
    s,w,n,e=index["bounds"];meta={}
    for y in range(math.floor(s*FACTOR),math.floor(n*FACTOR)+1):
        for x in range(math.floor(w*FACTOR),math.floor(e*FACTOR)+1):
            k=f"{y}_{x}";ids,rows=grid.pop(k,(set(),[]))
            # Tile-local integer indices avoid repeated OSM node IDs per edge.
            ids=sorted(ids);local={a:i for i,a in enumerate(ids)}
            points=[v for a in ids for v in (a,round(anchors[a][0]*1e6),round(anchors[a][1]*1e6))]
            flat=[v for a,b,d,w in rows for v in (local[a],local[b],d,w)]
            p=folder/(k+".json")
            p.write_text(json.dumps({"version":version,"tile":k,"nodes":points,"edges":flat},separators=(",",":")))
            meta[k]=[len(ids),len(rows),p.stat().st_size]
    assert not grid
    out={**index,"schema":3,"version":version,"factor":FACTOR,"resolution":RES,"tiles":meta,"note":"Real-node H3 components, conservative weighted mapped distances; not navigation."}
    (dst/"index.json").write_text(json.dumps(out,separators=(",",":")))
    print(f"{len(meta)} tiles, {sum(v[2] for v in meta.values())/1048576:.2f} MiB total, largest {max(v[2] for v in meta.values())/1024:.1f} KiB")
    for name,lat,lon in [("Grenoble",45.1885,5.7245),("La Tronche",45.2068,5.7373)]:
        for limit in (3000,5000,8000,12000):
            dy=(limit+150)/110540;dx=(limit+150)/(111000*math.cos(math.radians(lat)))
            keys=list(tile_keys((lat-dy,lon-dx),(lat+dy,lon+dx)))
            if all(k in meta for k in keys):
                print(name,limit,len(keys),"tiles",sum(meta[k][0] for k in keys),"nodes",sum(meta[k][1] for k in keys),"links",round(sum(meta[k][2] for k in keys)/1048576,2),"MiB raw")
if __name__=="__main__":
    selftest()
    if len(sys.argv)==3:main(pathlib.Path(sys.argv[1]),pathlib.Path(sys.argv[2]))
