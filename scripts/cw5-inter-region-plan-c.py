"""Fixed inter-region source parity sample, separate from the independent app holdout.
Draw before reading any extract or graph. Compare same owner built from both
overlapping sources; no fallback or exclusion after observing results."""
import argparse,hashlib,json,math,pathlib,subprocess
import atlas_walk_partition as pack
import atlas_walk_national as national
from atlas_walk_cw5_terrain_r2 import client,sha
import os
SEED="CIMES-CW5-inter-region-border-v1-2026-12-13"
# Geographic boxes are deliberately approximate strata, not elevation/coast classifiers.
MOUNTAIN=[(42,0,43.5,3.2),(43.5,5,46.6,7.8),(45.5,2,46.5,4),(46,5.5,48,7.5),(47.5,6.5,49,8)]
COAST=[(47,-5.5,49.8,-1),(46,-3,47.5,-.5),(43,-2,46.5,-.7),(42,3,44,7.8),(49,-2,51.2,2.7),(41,8,43.2,10)]
def zone(y,x):
    lat,lon=(y+.5)/4,(x+.5)/4
    def inside(boxes):return any(s<=lat<=n and w<=lon<=e for s,w,n,e in boxes)
    return "mountain" if inside(MOUNTAIN) else "coastal" if inside(COAST) else "other"
def draw(plan,manifest):
    owner_region={o:r for r,row in manifest["regions"].items() for s in row["shards"] for o in plan["shards"][s]}
    assert len(owner_region)==1594
    candidates=[]
    for o,r in sorted(owner_region.items()):
        y,x=map(int,o[1:].split("_"))
        for dy,dx in [(0,1),(1,0)]:
            p=f"s{y+dy}_{x+dx}";rr=owner_region.get(p)
            if rr and rr!=r:
                candidates.append({"owner":o,"neighbor":p,"regions":[r,rr],"stratum":zone(y,x)})
    # A regional margin cannot cover the full neighboring quarter-degree owner.
    # Compare each actual owner from its own region against the same national source.
    # Do not require a foreign region to contain the entire neighboring owner.
    chosen=[];used=set()
    for category,count in [("mountain",7),("coastal",7),("other",6)]:
        rows=sorted((r for r in candidates if r["stratum"]==category),key=lambda r:hashlib.sha256((SEED+r["owner"]+r["neighbor"]).encode()).hexdigest())
        for r in rows:
            if r["owner"] in used:continue
            chosen.append(r);used.add(r["owner"])
            if sum(q["stratum"]==category for q in chosen)==count:break
        assert sum(q["stratum"]==category for q in chosen)==count,category
    return {"seed":SEED,"status":"frozen-before-graph","cases":chosen}

# The independent reference uses osmium's one-pass SIMPLE extraction, rather
# than a Python scan of the entire parent. Every edge eligible for scan()
# has both rounded endpoints inside the box. A padded simple extraction
# retains both endpoint nodes (including their tags) and every incident way,
# with original node references. Missing outside refs cannot be eligible.
# Do not change the main complete_ways extraction, graph policy or pack hashes.
import itertools, tempfile
import atlas_walk_cw5_staged_audit as staged
from atlas_walk_cw5_endpoint_audit import ACCEPTED

def bounded_graph(source, box):
    import osmium
    s,w,n,e=box
    class Handler(osmium.SimpleHandler):
        def __init__(self):
            super().__init__()
            self.positions={};self.bad={};self.nodes={};self.edges={}
        def node(self,node):
            if not node.location.valid():return
            p=(round(node.location.lat,6),round(node.location.lon,6))
            if not (s<=p[0]<=n and w<=p[1]<=e):return
            self.positions[node.id]=p
            t=dict(node.tags)
            if staged.graph.blocked(t):self.bad[node.id]=staged.kerb_candidate(t)
        def way(self,way):
            t=dict(way.tags);d=staged.graph.direction(t)
            if d is None:return
            stage=None if not staged.graph.allowed(t) else 0
            if stage is None and staged.sidewalk(t):stage=2
            if stage is None and staged.contour(t,way.is_closed()):stage=3
            if stage is None:return
            for a,b in itertools.pairwise(way.nodes):
                if a.ref==b.ref or a.ref not in self.positions or b.ref not in self.positions:continue
                if any(x in self.bad and not self.bad[x] for x in (a.ref,b.ref)):continue
                p,q=self.positions[a.ref],self.positions[b.ref]
                if not 0<staged.graph.length(p,q)<=2000:continue
                u,v,dd=a.ref,b.ref,d
                self.nodes[u]=p;self.nodes[v]=q
                if u>v:u,v,dd=v,u,-dd
                mask=(1<<stage if stage else 0)|(2 if a.ref in self.bad or b.ref in self.bad else 0)
                k=(u,v,dd);weight=staged.metres(p,q)
                previous=self.edges.get(k)
                if previous is None:self.edges[k]=(weight,{mask})
                else:
                    assert previous[0]==weight
                    previous[1].add(mask)
    h=Handler();h.apply_file(str(source),locations=False)
    edges=staged.select(h.edges,ACCEPTED)
    used={v for a,b,d in edges for v in (a,b)}
    assert used<=h.nodes.keys()
    return {a:p for a,p in h.nodes.items() if a in used},edges

def padded_bbox(box):
    s,w,n,e=box
    return [w-.001,s-.001,e+.001,n+.001]

def simple_extract(source,box,target):
    print("CW5_SIMPLE_EXTRACT_START",str(source.name),box,flush=True)
    subprocess.run(["osmium","extract","-s","simple","-b",",".join(map(str,padded_bbox(box))),str(source),"-o",str(target),"--overwrite"],check=True,timeout=1200)
    print("CW5_SIMPLE_EXTRACT_DONE",target.stat().st_size,flush=True)

def owner_box(owner):
    k=tuple(map(int,owner[1:].split("_")))
    s,w,n,e=pack.bounds(k)
    dy=pack.HALO/110540;dx=pack.HALO/(111000*math.cos(math.radians(n+dy)))
    return (s-dy,w-dx,n+dy,e+dx)

def selftest_bounded():
    # An outside endpoint, a blocked node, a one-way segment, and an endpoint
    # rounding onto the inclusive boundary; compare with the original direct
    # scan on the full small source, not another instance of bounded_graph.
    xml='''<osm version="0.6" generator="cimes-test">
<node id="1" lat="45.0000" lon="5.0000"/>
<node id="2" lat="45.0010" lon="5.0010"/>
<node id="3" lat="45.0200" lon="5.0200"/>
<node id="4" lat="45.0020" lon="5.0020"><tag k="access" v="private"/></node>
<node id="5" lat="45.0030" lon="5.0030"/>
<node id="6" lat="44.9999998" lon="5.0005"/>
<way id="10"><nd ref="1"/><nd ref="2"/><nd ref="3"/><tag k="highway" v="footway"/></way>
<way id="11"><nd ref="2"/><nd ref="4"/><nd ref="5"/><tag k="highway" v="footway"/></way>
<way id="12"><nd ref="5"/><nd ref="2"/><tag k="highway" v="footway"/><tag k="oneway:foot" v="yes"/></way>
<way id="13"><nd ref="6"/><nd ref="1"/><tag k="highway" v="footway"/></way>
</osm>'''
    with tempfile.TemporaryDirectory() as tmp:
        root=pathlib.Path(tmp);src=root/"test.osm";full=root/"full.osm.pbf";cut=root/"simple.osm.pbf"
        src.write_text(xml)
        subprocess.run(["osmium","cat",str(src),"-o",str(full)],check=True)
        box=(45.0,5.0,45.01,5.01)
        simple_extract(full,box,cut)
        expected=pack.selected_graph(full,box)
        assert expected[1] and any(6 in k[:2] for k in expected[1])
        assert bounded_graph(cut,box)==expected,"Independent bounded scan changed graph semantics"
    print("CW5_BOUNDED_SCAN_SELFTEST_OK",flush=True)

def install_bounded_reference(a,cases):
    selftest_bounded()
    root=a.out/"simple-reference";root.mkdir(exist_ok=True)
    boxes={owner_box(o):root/(o+".osm.pbf") for c in cases for o in (c["owner"],c["neighbor"])}
    cfg=root/"extracts.json"
    cfg.write_text(json.dumps({"directory":str(root.resolve()),"extracts":[{"output":p.name,"bbox":padded_bbox(b)} for b,p in boxes.items()]}))
    print("CW5_NATIONAL_SIMPLE_BATCH_START",len(boxes),flush=True)
    subprocess.run(["osmium","extract","-s","simple","-c",str(cfg),str(a.source),"--overwrite"],check=True,timeout=1200)
    print("CW5_NATIONAL_SIMPLE_BATCH_DONE",flush=True)
    original=pack.consolidated_raw
    def fast_raw(source,box,sparse_reference=None):
        nodes,edges=pack.selected_graph(source,box)
        if len(edges)>=100:return nodes,edges
        if sparse_reference is None:raise AssertionError("Benchmark graph below minimum density")
        print("CW5_SPARSE_REFERENCE_START",str(sparse_reference.name),box,len(edges),flush=True)
        if sparse_reference.resolve()==a.source.resolve():
            assert tuple(box) in boxes
            ref_nodes,ref_edges=bounded_graph(boxes[tuple(box)],box)
        else:
            with tempfile.TemporaryDirectory() as tmp:
                cut=pathlib.Path(tmp)/"simple.osm.pbf"
                simple_extract(sparse_reference,box,cut)
                ref_nodes,ref_edges=bounded_graph(cut,box)
        assert nodes==ref_nodes and edges==ref_edges,"Sparse extraction differs from independent bounded parent scan"
        print("CW5_SPARSE_GRAPH_VERIFIED",json.dumps({"box":box,"nodes":len(nodes),"edges":len(edges),"referenceEdges":len(ref_edges),"method":"simple-extract-bounded-scan","empty":not edges}),flush=True)
        return nodes,edges
    pack.consolidated_raw=fast_raw

def compare(a):
    plan=json.loads(a.plan.read_text());manifest=json.loads(a.manifest.read_text())
    assert sha(a.plan)==manifest["planSha256"] and sha(a.manifest)==a.manifest_sha
    sample=json.loads(a.sample.read_text());assert sample==draw(plan,manifest)
    assert sha(a.source)==manifest["sourceSha256"]
    national.ROOT=a.catalogue.resolve();a.out.mkdir(parents=True,exist_ok=True)
    s3=client();bucket=os.environ["R2_BUCKET"];reports=[]
    assert 0<=a.batch<4
    assert 0<=a.group<5
    batch_cases=sample["cases"][a.batch*5:(a.batch+1)*5]
    batch_expected={(c["owner"],c["neighbor"],o,r) for c in batch_cases for o,r in zip([c["owner"],c["neighbor"]],c["regions"])}
    cases=batch_cases[a.group:a.group+1]
    expected={(c["owner"],c["neighbor"],o,r) for c in cases for o,r in zip([c["owner"],c["neighbor"]],c["regions"])}
    rowkey=lambda r:(r["owner"],r["neighbor"],r["testedOwner"],r["testedRegion"])
    if a.previous and a.previous.is_file():
        reports=json.loads(a.previous.read_text())
        assert len({rowkey(r) for r in reports})==len(reports) and all(rowkey(r) in batch_expected and r["blocks"]>0 and not r["changed"] for r in reports)
        reports=[r for r in reports if rowkey(r) in expected]
        (a.out/"report.json").write_text(json.dumps(reports,indent=2))
    seen={rowkey(r) for r in reports}
    if seen!=expected:install_bounded_reference(a,cases)
    for case in cases:
      for owner,region_id in zip([case["owner"],case["neighbor"]],case["regions"]):
        if (case["owner"],case["neighbor"],owner,region_id) in seen:continue
        k=tuple(map(int,owner[1:].split("_")));region=manifest["regions"][region_id]
        dest=a.out/"region.osm.pbf";s3.download_file(bucket,region["key"],str(dest))
        assert sha(dest)==region["sha256"] and dest.stat().st_size==region["bytes"]
        common=dict(keys_override=[k],source_scope="national staged shard; not live",source_sha256=manifest["sourceSha256"],consolidated=True,reference_ids=set())
        print("CW5_COMPARE_OWNER_START",owner,region_id,flush=True)
        A=pack.build(a.source,a.out/"national",owner,**common)["packs"][owner]["blocks"]
        B=pack.build(dest,a.out/"regional",owner,**common)["packs"][owner]["blocks"]
        labels={x for x in set(A)|set(B) if x=="links" or x=="access" or x.startswith("snap_")}
        changed=sorted(x for x in labels if A.get(x,{}).get("sha256")!=B.get(x,{}).get("sha256"))
        assert {"links","access"}<=labels
        # Empty owned graphs are legitimate only when both independently verified
        # sources agree. Any absent or changed snap block still fails parity.
        if not any(x.startswith("snap_") for x in labels):
            assert all(B[x]["count"]==A[x]["count"]==0 for x in ("links","access")), "Missing snaps on nonempty graph"
        row={**case,"testedOwner":owner,"testedRegion":region_id,"blocks":len(labels),"changed":changed};reports.append(row)
        print("CW5_INTER_REGION_PARITY",json.dumps(row),flush=True)
        (a.out/"report.json").write_text(json.dumps(reports,indent=2))
        dest.unlink()
        import shutil
        shutil.rmtree(a.out/"national");shutil.rmtree(a.out/"regional")
    assert len(reports)==2 and {rowkey(r) for r in reports}==expected and all(not r["changed"] for r in reports),"inter-region parity failed"
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("command",choices=["freeze","compare"])
    for arg in ("plan","manifest","sample"):p.add_argument("--"+arg,type=pathlib.Path,required=True)
    p.add_argument("--previous",type=pathlib.Path);p.add_argument("--manifest-sha",required=True);p.add_argument("--batch",type=int,default=0);p.add_argument("--group",type=int,required=True)
    for arg in ("source","catalogue","out"):p.add_argument("--"+arg,type=pathlib.Path)
    a=p.parse_args()
    if a.command=="freeze":
        assert sha(a.manifest)==a.manifest_sha
        manifest=json.loads(a.manifest.read_text());assert sha(a.plan)==manifest["planSha256"]
        result=draw(json.loads(a.plan.read_text()),manifest)
        a.sample.write_text(json.dumps(result,indent=2)+"\n")
        print("CW5_INTER_REGION_SAMPLE",sha(a.sample),len(result["cases"]))
    else:compare(a)
