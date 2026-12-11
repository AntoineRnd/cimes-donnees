# Variant of the validated corridor reducer; only change is explicit boundary anchors.\n"""Exact weighted corridor contraction. Preserve intersections and directed edges.
Only degree-two bidirectional chains are contracted, with a maximum target
anchor spacing of 250m. All weights are sums of original edge weights.
Used for offline benchmark, not navigation or a public dataset.
"""
import collections
def reduce_corridors(nodes,edges,max_spacing=250,forced=()):
    neighbors=collections.defaultdict(dict)
    mandatory=set(forced)&set(nodes)
    directed=[]
    for (a,b,d),w in edges.items():
        if d==0:
            neighbors[a][b]=min(w,neighbors[a].get(b,w))
            neighbors[b][a]=min(w,neighbors[b].get(a,w))
        else:
            mandatory.update((a,b));directed.append((a,b,d,w))
    mandatory.update(a for a in nodes if len(neighbors[a])!=2)
    anchors={a:nodes[a] for a in mandatory}
    owner={a:a for a in mandatory};inner={a:0 for a in mandatory}
    visited=set();links={}
    def add(a,b,d,w):
        if a==b:return
        if a>b:a,b=b,a;d=-d
        k=a,b,d
        links[k]=min(w,links.get(k,w))
    def mark(a,b):
        k=min(a,b),max(a,b)
        if k in visited:return False
        visited.add(k);return True
    def segment(start,end,chain,total):
        anchors[end]=nodes[end];owner[end]=end;inner[end]=0
        add(start,end,0,total)
        for a,w in chain:
            if w<=total-w:r,dist=start,w
            else:r,dist=end,total-w
            if a not in inner or dist<inner[a]:owner[a]=r;inner[a]=dist
    def walk(start,b):
        if not mark(start,b):return
        prev=start;cur=b;total=neighbors[start][b];chain=[]
        while True:
            if cur in anchors or total>=max_spacing:
                was_anchor=cur in anchors
                segment(start,cur,chain,total)
                if was_anchor:break
                start=cur;chain=[];total=0
            else:chain.append((cur,total))
            opts=[x for x in neighbors[cur] if x!=prev]
            assert len(opts)==1
            nxt=opts[0]
            assert mark(cur,nxt),"Unexpected repeated corridor edge"
            total+=neighbors[cur][nxt];prev,cur=cur,nxt
    # Pure cycles without intersections get one initial anchor.
    for a in sorted(mandatory):
        for b in neighbors[a]:walk(a,b)
    for a in sorted(nodes):
        for b in neighbors[a]:
            if (min(a,b),max(a,b)) not in visited:
                anchors[a]=nodes[a];owner[a]=a;inner[a]=0;walk(a,b)
    for a,b,d,w in directed:add(a,b,d,w)
    assert len(owner)==len(nodes) and all(a in anchors for a in owner.values())
    return anchors,links,owner,inner

def selftest():
    nodes={i:(45,5+i*.00001) for i in range(1,9)}
    edges={(1,2,0):5,(2,3,0):6,(3,4,0):7,(4,5,1):8,(6,7,0):9,(7,8,0):10,(6,8,0):11}
    a,e,o,w=reduce_corridors(nodes,edges,250)
    assert e[1,4,0]==18 and e[4,5,1]==8
    assert o[2]==1 and w[2]==5 and o[3]==4 and w[3]==7
    assert len(o)==8 and all(x in a for x in o.values())
    # No merging of one-way edges or disconnected components.
    assert not any(x<=5<y for x,y,d in e)
    print("Corridor tests passed: exact weighted links, direction and isolated cycles",flush=True)
