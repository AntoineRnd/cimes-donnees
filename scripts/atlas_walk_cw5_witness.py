"""Experimental discovery attachments. A row is one directed 20m witness,
with paired entrance and exit costs on real graph edges; no centre snap.
Up to three spatially separated, independently paired witnesses. Not a live format."""
import collections,json,math,subprocess
import atlas_walk_graph as graph
from atlas_walk_corridor_audit import dijkstra
from atlas_walk_cw5_discovery_audit import ROOT,site_bounds

class ReciprocalComponents:
    """Camp-independent sufficient evidence of a shared exterior network.
    Only actual reciprocal compact links, no spatial or invented connection.
    Lazy component discovery; length and bounding box cached once per component."""
    def __init__(self,nodes,adj):
        self.nodes=nodes;self.adj=adj;self.ids={};self.stats={}
    def component(self,start):
        if start in self.ids:return self.ids[start]
        label=start;stack=[start];self.ids[start]=label
        lat,lon=self.nodes[start];south=north=lat;west=east=lon;length=0
        while stack:
            a=stack.pop();lat,lon=self.nodes[a]
            south=min(south,lat);north=max(north,lat);west=min(west,lon);east=max(east,lon)
            for b,w in self.adj.get(a,{}).items():
                if a==b or self.adj.get(b,{}).get(a)!=w:continue
                if a<b:length+=w
                if b not in self.ids:self.ids[b]=label;stack.append(b)
        self.stats[label]=(length,(west,south,east,north))
        return label
    def exterior(self,anchors,bounds):
        w,s,e,n=bounds;out={}
        for node,cost in anchors.items():
            label=self.component(node);length,(x,y,z,u)=self.stats[label]
            if length>=500 and (x<w or y<s or z>e or u>n):
                out.setdefault(label,{})[node]=cost
        return out

def witness(place,local,nodes,edges,owner,inner,home,partition_key,max_approaches=1,terrain_cache=None,grade_unknown=(),network=None):
    # Summit certification needs a versioned terrain cache, not live API calls.
    summit=(place.get("t") or place.get("c"))=="sommet"
    if summit and terrain_cache is None:return None,"summit-terrain-pending"
    w,s,e,n=site_bounds(place)
    if graph.length((s,w),(n,e))>10000:return None,"geometry-too-large"
    pts=[];lookup={};arr=collections.defaultdict(dict);dep=collections.defaultdict(dict)
    links=collections.defaultdict(dict);uncertain=set()
    def add(key,p):
        if key not in lookup:lookup[key]=len(pts);pts.append([*p,None])
        return lookup[key]
    def endpoint(table,i,a,c):
        if a not in owner:return
        anchor=owner[a]
        # Cross-owner references must be stable boundary anchors.
        if partition_key(nodes[anchor])!=home and (anchor!=a or inner[a]!=0):return
        weight=math.ceil(c+inner[a])
        table[i][anchor]=min(table[i].get(anchor,math.inf),weight)
    for a,b,d in sorted(local):
        p,q=nodes[a],nodes[b];length=graph.length(p,q);weight=edges[a,b,d]
        if length<=0:continue
        parts=max(1,math.ceil(length/2));prev=None
        for j in range(parts+1):
            t=j/parts;v=(p[0]+t*(q[0]-p[0]),p[1]+t*(q[1]-p[1]))
            if not(s<=v[0]<=n and w<=v[1]<=e):prev=None;continue
            k=("node",a) if j==0 else ("node",b) if j==parts else (a,b,j)
            i=add(k,v)
            if summit and (a,b) in grade_unknown:uncertain.add(i)
            # Direction is preserved at every entry/exit. Exact endpoints may
            # be reached by other incident edges without traversing this edge.
            if d>=0:
                endpoint(arr,i,a,t*weight);endpoint(dep,i,b,(1-t)*weight)
            if d<=0:
                endpoint(arr,i,b,(1-t)*weight);endpoint(dep,i,a,t*weight)
            if j in (0,parts):
                endpoint(arr,i,a if j==0 else b,0);endpoint(dep,i,a if j==0 else b,0)
            if prev is not None:
                if d>=0:links[prev][i]=(length/parts,weight/parts)
                if d<=0:links[i][prev]=(length/parts,weight/parts)
            prev=i
    if len(pts)<2:return None,"no-samples"
    # Use the same real compact graph that will be read by CIMES. Reject
    # islands before ranking candidate sides; retain only a shared exterior component.
    if network is not None:
        entry_components={i:network.exterior(v,(w,s,e,n)) for i,v in arr.items()}
        exit_components={i:network.exterior(v,(w,s,e,n)) for i,v in dep.items()}
    else:
        entry_components={i:{0:v} for i,v in arr.items()}
        exit_components={i:{0:v} for i,v in dep.items()}
    if summit:
        from atlas_walk_cw5_discovery_audit import terrain
        # Benchmark-only targeted acquisition. Persist exact coordinates and
        # elevations; production generator must supply an immutable cache.
        relevant=[i for i,q in enumerate(pts) if i not in uncertain and graph.length(q[:2],(place["lat"],place["lon"]))<=62]
        queries=[[place["lat"],place["lon"]]]+[pts[i][:2] for i in relevant]
        cache_key=json.dumps(queries,separators=(",",":"))
        # Production mode: only query the pre-acquired local cache.
        # The old dictionary adapter remains confined to the reference replay.
        if hasattr(terrain_cache,"lookup"):
            values=terrain_cache.lookup(queries)
            source="versioned-offline-cache"
            if len(values)!=len(queries) or any(z is None for z in values):
                return None,"summit-terrain-unavailable"
        else:
            saved=terrain_cache.get(place["id"])
            if saved is None or not saved.get("elevations") or saved["elevations"][0] is None:
                values,source=terrain(queries)
                saved={"queries":queries,"elevations":values,"source":source}
                terrain_cache[place["id"]]=saved
            if json.dumps(saved["queries"],separators=(",",":"))!=cache_key:return None,"summit-cache-mismatch"
            values=saved["elevations"];source=saved["source"]
        print("CW5_SUMMIT_TERRAIN",json.dumps({"id":place["id"],"source":source,"queries":len(queries),"available":sum(z is not None for z in values),"summitAvailable":bool(values and values[0] is not None)}),flush=True)
        if len(values)!=len(queries) or values[0] is None:return None,"summit-terrain-unavailable"
        place=dict(place);place["ele"]=place.get("ele") if isinstance(place.get("ele"),(int,float)) else values[0]
        for i,z in zip(relevant,values[1:]):pts[i][2]=z
    raw=subprocess.check_output(["node",str(ROOT/"cw5-discovery-qualify.cjs")],input=json.dumps([{"id":place["id"],"place":place,"points":pts}]),text=True)
    valid=json.loads(raw)[0]["qualified"]
    if summit:valid=[ok and q[2] is not None and i not in uncertain for i,(ok,q) in enumerate(zip(valid,pts))]
    adj={a:[(b,v[0]) for b,v in row.items() if valid[b]] for a,row in links.items() if valid[a]}
    # Choose a single connected witness, independently of any player's camp.
    # A shortest path of at least 20m cannot be manufactured by repeating spurs.
    center=(place["lat"],place["lon"])
    starts=sorted((i for i in adj if entry_components.get(i)),key=lambda i:(graph.length(pts[i][:2],center),i))
    selected=[];selected_points=[]
    def bearing(i):
        p=pts[i];return math.atan2((p[1]-center[1])*math.cos(math.radians(center[0])),p[0]-center[0])
    def separated(i):
        # Distinct candidate sides, not a claim of distinct physical entrances.
        return all(graph.length(pts[i][:2],pts[j][:2])>=15 and abs((bearing(i)-bearing(j)+math.pi)%(2*math.pi)-math.pi)>=math.pi/3 for j in selected_points)
    for a in starts:
        if selected and not separated(a):continue
        ds=dijkstra(adj,[(a,0)],25)
        ends=[b for b,v in ds.items() if v>=20 and entry_components[a].keys() & exit_components.get(b,{}).keys()]
        if not ends:continue
        b=min(ends,key=lambda i:(graph.length(pts[i][:2],center),ds[i],i))
        # Recover an actual shortest directed chain, charging its graph weight
        # rather than its geometric length, and round only the final cost up.
        chain=[b];cur=b
        while cur!=a:
            predecessors=[u for u in ds if cur in links.get(u,{}) and valid[u] and abs(ds[u]+links[u][cur][0]-ds[cur])<1e-7 and ds[u]<ds[cur]]
            if not predecessors:raise AssertionError("witness predecessor missing")
            cur=min(predecessors);chain.append(cur)
        chain.reverse()
        travel=sum(links[u][v][1] for u,v in zip(chain,chain[1:]))
        common=entry_components[a].keys() & exit_components[b].keys()
        label=min(common,key=lambda c:(-network.stats[c][0] if network is not None else 0,min(entry_components[a][c].values())+min(exit_components[b][c].values()),c))
        arrival=sorted([node,math.ceil(cost+travel)] for node,cost in entry_components[a][label].items())
        departure=sorted([node,cost] for node,cost in exit_components[b][label].items())
        # Row coordinates remain the exact catalogue point for version checks;
        # witness is a distinct mapped entrance/exit, never a virtual connector.
        meta={"rule":"discovery-witness-v1","sampledMeters":round(ds[b],3),
              "entry":[round(x*1e6) for x in pts[a][:2]],"exit":[round(x*1e6) for x in pts[b][:2]],"sampleCount":len(chain)}
        selected.append([arrival,departure,meta]);selected_points.append(a)
        if len(selected)>=max_approaches:break
    if not selected:return None,"no-exterior-20m-witness" if network is not None else "no-20m-witness"
    row=[place["id"],round(center[0]*1e6),round(center[1]*1e6),*selected[0]]
    if max_approaches>1:row.append(selected[1:])
    return row,"witness"

def selftest():
    from atlas_walk_partition import key
    p={"id":"test","lat":45.0002,"lon":5.0002,"c":"monument"}
    ns={1:(45.0002,5.0000),2:(45.0002,5.0004)}
    ed={(1,2,1):32}
    row,why=witness(p,ed,ns,ed,{1:1,2:2},{1:0,2:0},key((p["lat"],p["lon"])),key)
    assert why=="witness" and row[3][0][0]==1 and row[4][-1][0]==2
    assert row[5]["sampledMeters"]>=20 and row[3][0][1]>=20
    # A park requires actual interior passage, not a nearby street.
    park={**p,"c":"parc","poly":[[45.0003,5.0001],[45.0003,5.0003],[45.0005,5.0003],[45.0005,5.0001]]}
    assert witness(park,ed,ns,ed,{1:1,2:2},{1:0,2:0},key((p["lat"],p["lon"])),key)[0] is None
    assert witness({**p,"c":"sommet"},ed,ns,ed,{1:1,2:2},{1:0,2:0},key((p["lat"],p["lon"])),key)[0] is None
    # Two distinct parallel entrances on opposite sides, no invented connector.
    ns={1:(45.00045,5.0000),2:(45.00045,5.0004),3:(44.99995,5.0000),4:(44.99995,5.0004)}
    ed={(1,2,1):32,(3,4,1):32};ow={n:n for n in ns};inner={n:0 for n in ns}
    one,_=witness(p,ed,ns,ed,ow,inner,key((p["lat"],p["lon"])),key)
    multi,_=witness(p,ed,ns,ed,ow,inner,key((p["lat"],p["lon"])),key,3)
    assert multi[:6]==one and multi[6]
    for arr,dep,meta in [multi[3:6]]+multi[6]:
        assert (arr[0][0],dep[-1][0]) in ((1,2),(3,4))
    # A small central island cannot occupy the three slots instead of a
    # connected external network. The threshold is a conservative graph proof.
    network=ReciprocalComponents({1:(45,5),2:(45,5.0001),3:(45,5.001),4:(45,5.02)},
        {1:{2:8},2:{1:8},3:{4:1500},4:{3:1500}})
    assert network.exterior({1:0},(4.999,44.999,5.002,45.001))=={}
    assert network.exterior({3:0},(4.999,44.999,5.002,45.001))
    print("CW5 discovery witness: directed chain, paired anchors, park rejection, summit fail-closed, distinct sides and exterior network passed")
if __name__=="__main__":selftest()
