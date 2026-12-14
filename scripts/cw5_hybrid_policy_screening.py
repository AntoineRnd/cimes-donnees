"""Offline hybrid-policy screening on immutable paired CW5 witnesses.
No external terrain request. Costs count requested coordinates (upper bound
on unique IGN cache misses). Thresholds are experimental, not certification."""
import argparse,collections,json,math,pathlib,re,sqlite3
from atlas_walk_cw5_terrain_r2 import sha
from atlas_walk_cw5_terrain_cache import key
CANDIDATE="Copernicus:WorldDEM30:EGM2008:bilinear-with-nearest-edge-v1"
def read(p):return json.loads(p.read_text())
def main(a):
    rows={};status_rows={};counts=collections.Counter()
    for shard in ("g90_11","g96_3","g97_4"):
        p=a.replays/("CW5-GLO30-witness-replay-"+shard+"-not-certified")
        r=read(p/"report.json");w=read(p/"witness-comparisons.json")
        assert r["shard"]==shard and not set(w)&set(rows)
        rows.update({k:{**v,"shard":shard} for k,v in w.items()})
        counts.update(r["ignCounts"])
        status_rows[shard]=r
    assert sum(counts.values())==305 and counts["qualified"]==188
    queries={}
    for p in sorted(a.logs.glob("*.log")):
        for line in p.read_text(errors="replace").splitlines():
            if "CW5_SUMMIT_TERRAIN {" not in line:continue
            raw=line.split("CW5_SUMMIT_TERRAIN ",1)[1]
            r,_=json.JSONDecoder().raw_decode(raw)
            ident=r["id"]
            assert ident in rows
            assert r["queries"]>0
            if ident in queries:assert queries[ident]==r["queries"]
            queries[ident]=r["queries"]
    assert queries and sum(queries.values())>=18261
    # Candidate data has no missing samples in this pilot; absent queries mean
    # terrain was not consulted, so an IGN lookup cannot change that decision.
    assert all(ident in queries for ident,r in rows.items() if r["ignQualified"] or r["candidateQualified"])
    places={}
    for p in a.catalogue.glob("data/*/lieux/*.json"):
        if p.name=="index.json":continue
        for r in read(p).get("elements",[]):
            if r["id"] in queries:
                if r["id"] in places:
                    assert key([r["lat"],r["lon"]])==key([places[r["id"]]["lat"],places[r["id"]]["lon"]])
                places[r["id"]]=r
    assert set(places)==set(queries)
    meta=read(a.candidate.parent/"report.json")
    assert meta["model"]==CANDIDATE and sha(a.candidate)==meta["sha256"]
    db=sqlite3.connect(a.candidate.resolve().as_uri()+"?mode=ro",uri=True)
    heights={}
    for ident,p in places.items():
        z=db.execute("select z from terrain where model=? and lat=? and lon=?",(CANDIDATE,*key([p["lat"],p["lon"]]))).fetchone()
        assert z and math.isfinite(z[0])
        heights[ident]=float(z[0])
    db.close()
    # No use of IGN status to select a policy per summit. It is the comparison
    # reference only. If a selected IGN lookup has missing altitude, leave it
    # unresolved rather than silently mixing the two models.
    policies={
        "copernicus-only":lambda r,z:False,
        "reject-only":lambda r,z:not r["candidateQualified"],
        "reject-or-1500m":lambda r,z:not r["candidateQualified"] or z>=1500,
        "reject-or-1000m":lambda r,z:not r["candidateQualified"] or z>=1000,
        "reject-or-600m":lambda r,z:not r["candidateQualified"] or z>=600,
        "ign-all":lambda r,z:True,
    }
    all_queries=sum(queries.values());reports=[]
    for name,predicate in policies.items():
        selected={k for k in queries if predicate(rows[k],heights[k])}
        lost=[];new=[];unresolved=[];changed=[];qualified=0
        by_shard=collections.defaultdict(collections.Counter)
        for k,r in rows.items():
            use_ign=k in selected
            passed=r["ignQualified"] if use_ign else r["candidateQualified"]
            qualified+=passed
            by_shard[r["shard"]]["selectedIGN"]+=use_ign
            by_shard[r["shard"]]["qualified"]+=passed
            if use_ign and r["ignReason"].startswith("summit-"):unresolved.append(k)
            if r["ignQualified"] and not passed:lost.append(k)
            if not r["ignQualified"] and passed:new.append(k)
            if r["ignQualified"] and passed and not use_ign and not r["sameWitness"]:changed.append(k)
        n=sum(queries[k] for k in selected)
        report={"policy":name,"qualified":qualified,"ignSummits":len(selected),"ignCoordinateRequestsUpperBound":n,"allCoordinateRequestsUpperBound":all_queries,"requestReductionFraction":1-n/all_queries,"lostQualified":lost,"newComparedWithIGN":new,"changedWitnesses":changed,"unresolvedSelectedIGN":unresolved,"byShard":{k:dict(v) for k,v in by_shard.items()}}
        reports.append(report)
        print("CW5_HYBRID_POLICY",json.dumps({**report,"lostQualifiedCount":len(lost),"newCount":len(new),"changedWitnessCount":len(changed)},sort_keys=True),flush=True)
    a.out.mkdir(parents=True,exist_ok=True)
    report={"status":"screening-only-not-certified","pilotSummits":305,"referenceQualified":188,"terrainConsultedSummits":len(queries),"uniquePilotDemand":18261,"totalCoordinateRequestsUpperBound":all_queries,"policies":reports,"limitations":["Costs are summed per summit and not exact unique live cache misses.","Three pilot shards are not representative of national terrain.","IGN is reference, not ground truth. New or changed witnesses require independent review.","No mix of coordinate models within one summit; no production activation."],"nationalSwitchAuthorized":False}
    (a.out/"report.json").write_text(json.dumps(report,indent=2))
    print("CW5_HYBRID_SCREENING",json.dumps({k:v for k,v in report.items() if k!="policies"}),flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser()
    for n in ("replays","logs","catalogue","candidate","out"):p.add_argument("--"+n,type=pathlib.Path,required=True)
    main(p.parse_args())
