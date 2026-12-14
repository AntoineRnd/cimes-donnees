"""Independent positive GLO30 holdout; no publication or national rebuild."""
import argparse,collections,gzip,hashlib,json,math,os,pathlib,subprocess
from types import SimpleNamespace
import atlas_walk_partition as pack
import atlas_walk_national as national
import atlas_walk_cw5_witness as wm
from atlas_walk_cw5_terrain_cache import TerrainCache,MODEL,key
from atlas_walk_cw5_terrain_r2 import sha,validate
from atlas_walk_cw5_national_candidate import verified_regional_source
from cw5_national_staged_batches import inputs,batch_plan,SOURCE,PLAN,REGIONS,CATALOGUE,PILOTS
from cw5_hybrid_national_stage import CANDIDATE,NATIONAL_SHA
SEED="CIMES-independent-positive-GLO30-2026-12-14-v1"
IGN_SHA="fd1df02d39b9f524efd24d5f963133f7ec366ac3c49a8192e679ed442f89b90d"
def read(p):return json.loads(p.read_text())
def write(p,v):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(v,sort_keys=True,separators=(",",":"))+"\n")
def digest(s):return hashlib.sha256((SEED+"|"+s).encode()).hexdigest()
def gitcheck(p):assert subprocess.check_output(["git","-C",str(p),"rev-parse","HEAD"],text=True).strip()==CATALOGUE
def band(z):return 0 if z<600 else 1 if z<1000 else 2 if z<2000 else 3
def freeze(a):
    plan,_=inputs(a.root);gitcheck(a.catalogue)
    assert sha(a.ign)==IGN_SHA and validate(a.ign)==101089 and sha(a.candidate)==NATIONAL_SHA
    status=read(a.inventory/"summit-status.json");inv=read(a.inventory/"pack-inventory.json")
    assert len(status)==25658 and sum(v=="qualified" for v in status.values())==10056
    groups={s:g for g in batch_plan(a.root) for s in g["shards"]}
    owners={o:s for s,os in plan["shards"].items() for o in os}
    assert set(inv)==set(owners)
    ign=TerrainCache(a.ign);candidate=TerrainCache(a.candidate,CANDIDATE);pool={}
    try:
        for f in sorted(a.catalogue.glob("data/*/lieux/*.json")):
            if f.name=="index.json":continue
            for p in read(f).get("elements",[]):
                ident=p.get("id")
                if status.get(ident)!="qualified" or (p.get("t") or p.get("c"))!="sommet":continue
                pos=[p["lat"],p["lon"]];owner="s%d_%d"%pack.key(pos);shard=owners[owner]
                if shard in PILOTS or ign.lookup([pos])[0] is not None:continue
                z=candidate.lookup([pos])[0]
                if z is None:continue
                row={"id":ident,"pos":pos,"height":z,"band":band(z),"owner":owner,"shard":shard,"group":groups[shard]["id"],"region":groups[shard]["region"],"packSha":inv[owner]["verifiedSha256"]}
                if ident in pool:assert pool[ident]==row
                pool[ident]=row
    finally:ign.close();candidate.close()
    cases=[];used=set();rc=collections.Counter()
    for b in range(4):
        by=collections.defaultdict(list)
        for r in pool.values():
            if r["band"]==b:by[r["shard"]].append(r)
        for _ in range(3):
            eligible=[(s,rs) for s,rs in by.items() if s not in used and len(rs)>=4]
            assert eligible,("insufficient fixed stratum",b)
            s,rs=min(eligible,key=lambda v:(rc[v[1][0]["region"]],digest(str(b)+v[0])))
            used.add(s);rc[rs[0]["region"]]+=1
            cases.append({"shard":s,"group":rs[0]["group"],"region":rs[0]["region"],"band":b,"rows":sorted(rs,key=lambda r:digest(r["id"]))[:4]})
    assert len(cases)==12 and len({r["id"] for c in cases for r in c["rows"]})==48
    report={"seed":SEED,"status":"frozen-before-new-ign-queries","eligibleSubset":len(pool),"subsetDefinition":"qualified outside pilots; summit centre absent in recovered IGN cache; GLO30 centre available","bandPopulation":dict(collections.Counter(r["band"] for r in pool.values())),"cases":cases,"publication":False}
    write(a.out/"sample.json",report)
    matrix={"include":[{k:c[k] for k in ("shard","group","region")} for c in cases]}
    print("CW5_INDEPENDENT_SAMPLE",json.dumps({"sha256":sha(a.out/"sample.json"),"summits":48,"sectors":12,"regions":len(rc),"eligibleSubset":len(pool),"bands":report["bandPopulation"]}),flush=True)
    with open(os.environ["GITHUB_OUTPUT"],"a") as f:f.write("matrix="+json.dumps(matrix,separators=(",",":"))+"\n")
def tablekey(anchors,bounds):return json.dumps([sorted(anchors.items()),list(bounds)],separators=(",",":"))
class CaptureNetwork:
    def __init__(self,n):self.n=n;self.stats=n.stats;self.calls={}
    def exterior(self,anchors,bounds):
        k=tablekey(anchors,bounds);v=self.n.exterior(anchors,bounds)
        out=[[label,sorted(vals.items())] for label,vals in sorted(v.items())]
        if k in self.calls:assert self.calls[k]==out
        self.calls[k]=out
        return v
class ReplayNetwork:
    def __init__(self,d):self.stats={int(k):(v[0],tuple(v[1])) for k,v in d["stats"].items()};self.calls=d["calls"]
    def exterior(self,anchors,bounds):return {label:dict(vals) for label,vals in self.calls[tablekey(anchors,bounds)]}
class CaptureTerrain:
    def __init__(self,c):self.c=c;self.queries=[];self.values=[]
    def lookup(self,points):
        assert not self.queries
        self.queries=[list(p[:2]) for p in points];self.values=self.c.lookup(points);return self.values
class ReplayTerrain:
    def __init__(self,q,v):self.q=q;self.v=v;self.called=False
    def lookup(self,points):
        assert not self.called and [list(p[:2]) for p in points]==self.q
        self.called=True;return self.v
def replay(r,v):
    d=r["context"];c=ReplayTerrain(r["queries"],v)
    row,why=wm.witness(d["place"],{tuple(v) for v in d["local"]},{int(k):tuple(v) for k,v in d["nodes"].items()},{tuple(v[:3]):v[3] for v in d["edges"]},{int(k):v for k,v in d["owner"].items()},{int(k):v for k,v in d["inner"].items()},tuple(d["home"]),pack.key,3,c,{tuple(v) for v in d["grade"]},ReplayNetwork(d["network"]))
    assert c.called
    return row,why
def frozen_witness(root,shard,row):
    folder=root/shard;p=read(folder/"manifest.json")["packs"][row["owner"]];f=folder/(row["owner"]+".cwp")
    assert sha(f)==p["sha256"]==row["packSha"] and f.stat().st_size==p["bytes"]
    q=p["blocks"]["places"]
    with f.open("rb") as h:
        h.seek(p["header_bytes"]+q["offset"]);data=h.read(q["bytes"])
    assert hashlib.sha256(data).hexdigest()==q["sha256"]
    found=[x for x in json.loads(gzip.decompress(data)) if x[0]==row["id"]]
    assert len(found)==1
    return found[0]
def capture(a):
    plan,_=inputs(a.root);gitcheck(a.catalogue);assert sha(a.candidate)==NATIONAL_SHA
    case=next(c for c in read(a.sample)["cases"] if c["shard"]==a.shard)
    selected={r["id"]:r for r in case["rows"]};assert len(selected)==4
    expected={i:frozen_witness(a.built,a.shard,r) for i,r in selected.items()}
    keys=[tuple(map(int,x[1:].split("_"))) for x in plan["shards"][a.shard]]
    verified_regional_source(SimpleNamespace(regional_manifest=a.root/"regional-sources.json",regional_manifest_sha=REGIONS,plan=a.root/"shard-plan.json",source_sha=SOURCE,shard=a.shard,source=a.source),plan,keys)
    national.ROOT=a.catalogue.resolve();new=TerrainCache(a.candidate,CANDIDATE);original=wm.witness;records={}
    def wrapped(place,local,nodes,edges,owner,inner,home,partition_key,max_approaches=1,terrain_cache=None,grade_unknown=(),network=None):
        ident=place["id"];assert ident in selected and ident not in records and max_approaches==3
        c=CaptureTerrain(new);net=CaptureNetwork(network)
        result,why=original(place,local,nodes,edges,owner,inner,home,partition_key,max_approaches,c,grade_unknown,net)
        assert result==expected[ident] and why=="witness",("candidate differs from final stored pack",ident)
        assert c.queries and all(v is not None for v in c.values)
        endpoints={v for a,b,d in local for v in (a,b)}
        ow={k:owner[k] for k in endpoints if k in owner};ns=endpoints|set(ow.values())
        labels={label for vals in net.calls.values() for label,_ in vals}
        context={"place":place,"local":sorted(local),"nodes":{k:nodes[k] for k in ns},"edges":[[*k,edges[k]] for k in sorted(local)],"owner":ow,"inner":{k:inner[k] for k in ow},"home":home,"grade":sorted(set(grade_unknown)&{(a,b) for a,b,d in local}),"network":{"calls":net.calls,"stats":{k:net.stats[k] for k in labels}}}
        records[ident]={"sample":selected[ident],"queries":c.queries,"candidate":c.values,"candidateWitness":result,"context":context}
        return result,why
    wm.witness=wrapped
    try:
        pack.build(a.source,a.out/"capture-build",a.shard,keys_override=keys,source_scope="national staged shard; not live",source_sha256=SOURCE,consolidated=True,discovery_witness=True,max_approaches=3,reference_ids=set(selected),terrain_cache=new,terrain_demand_only=True)
    finally:wm.witness=original;new.close()
    assert set(records)==set(selected)
    p=a.out/"contexts.json";write(p,{"sampleSha256":sha(a.sample),"shard":a.shard,"records":records})
    for i,r in read(p)["records"].items():
        result,why=replay(r,r["candidate"]);assert result==r["candidateWitness"] and why=="witness",i
    print("CW5_INDEPENDENT_CAPTURE",json.dumps({"shard":a.shard,"summits":len(records),"queries":sum(len(r["queries"]) for r in records.values()),"candidateMatchesFrozenPack":True}),flush=True)
def compare(a):
    from cw5_ign_post_benchmark import IGN
    expected={r["id"] for c in read(a.sample)["cases"] for r in c["rows"]};records={}
    for p in sorted(a.contexts.glob("*/contexts.json")):
        d=read(p);assert d["sampleSha256"]==sha(a.sample) and not set(records)&set(d["records"]);records.update(d["records"])
    assert len(expected)==48 and set(records)==expected and sha(a.ign)==IGN_SHA
    old=TerrainCache(a.ign);api=IGN();a.out.mkdir(parents=True,exist_ok=True)
    positions={key(p):p for r in records.values() for p in r["queries"]}
    values=dict(zip(positions,old.lookup(list(positions.values()))));missing=sorted(k for k,v in values.items() if v is None)
    assert len(missing)<=12000,("bounded IGN budget exceeded",len(missing))
    report={"status":"running-not-certified","sampleSha256":sha(a.sample),"summits":48,"coordinateCount":len(positions),"newIGNCoordinates":len(missing),"processed":0,"publication":False}
    def checkpoint():
        report["calls"]=api.calls;report["errors"]=dict(api.errors)
        write(a.out/"report.json",report);write(a.out/"ign-values.json",[[*k,v] for k,v in sorted(values.items()) if v is not None])
    try:
        refs=old.db.execute("select lat,lon,z from terrain where model=? order by lat,lon",(MODEL,)).fetchall()
        checks=[refs[i*(len(refs)-1)//14] for i in range(15)]
        assert api.request([(y/1e7,x/1e7) for y,x,z in checks],"GET")==[z for y,x,z in checks]
        for i in range(0,len(missing),15):
            batch=missing[i:i+15];zs=api.request([(y/1e7,x/1e7) for y,x in batch],"GET")
            for k,v in zip(batch,zs):values[k]=v
            report["processed"]+=len(batch)
            if report["processed"]%300==0 or i+15>=len(missing):
                checkpoint();print("CW5_INDEPENDENT_IGN_PROGRESS",report["processed"],"/",len(missing),flush=True)
            if api.errors.get("429") or sum(api.errors.values())>=3:raise RuntimeError("IGN degraded; preserve checkpoint")
        rows=[]
        for ident,r in sorted(records.items()):
            v=[values[key(p)] for p in r["queries"]]
            candidate,cr=replay(r,r["candidate"]);assert candidate==r["candidateWitness"] and cr=="witness"
            result,why=replay(r,v)
            rows.append({"id":ident,"shard":r["sample"]["shard"],"heightBand":r["sample"]["band"],"queryCount":len(v),"missing":sum(z is None for z in v),"ignQualified":result is not None,"ignReason":why,"sameWitness":result==candidate,"maxAltitudeDelta":max((abs(x-y) for x,y in zip(v,r["candidate"]) if x is not None),default=None),"candidateWitness":candidate,"ignWitness":result})
        report.update({"status":"independent-positive-holdout-measured-not-live","lostQualified":[r["id"] for r in rows if not r["ignQualified"]],"changedWitnesses":[r["id"] for r in rows if r["ignQualified"] and not r["sameWitness"]],"unresolved":[r["id"] for r in rows if r["missing"]],"matched":sum(r["sameWitness"] for r in rows),"sampleOnly":True})
        write(a.out/"comparisons.json",rows)
    finally:old.close();checkpoint()
    print("CW5_INDEPENDENT_GLO30",json.dumps(report),flush=True)
    assert not report["lostQualified"] and not report["changedWitnesses"] and not report["unresolved"],"Independent sample differs; targeted review required, no automatic publication"
if __name__=="__main__":
    p=argparse.ArgumentParser();sub=p.add_subparsers(dest="phase",required=True)
    for phase,fields in [("freeze",("root","catalogue","inventory","ign","candidate","out")),("capture",("root","catalogue","sample","candidate","source","built","out")),("compare",("sample","contexts","ign","out"))]:
        q=sub.add_parser(phase)
        for f in fields:q.add_argument("--"+f,type=pathlib.Path,required=True)
        if phase=="capture":q.add_argument("--shard",required=True)
    a=p.parse_args();globals()[a.phase](a)
