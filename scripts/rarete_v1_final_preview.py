"""Assemble the V1 preview from the accepted rules and audited inputs.
No deployment, no earned-card migration. A green calculation is not release approval.
"""
import argparse,collections,json,pathlib
from rarete_aplusplus_comparison import BASE,historical_scores,memorial_bonus,REVIEW_TYPES,FIXED
from rarete_atlas_staging import load,digest,write
from rarete_territoriale_simulation import L,distance,summit
def main():
    a=argparse.ArgumentParser()
    for arg in ("candidate","identity","isolation","border","out"):a.add_argument("--"+arg,type=pathlib.Path,required=True)
    a.add_argument("--source",type=pathlib.Path,default=pathlib.Path("enrichi"));a=a.parse_args();a.out.mkdir(parents=True,exist_ok=True)
    def read(path):return json.loads(path.read_text())
    source,_,_,conflicts=load(a.source);assert not conflicts
    base=read(a.source/"rarete/rarete-par-lieu-corrigee.json")
    before=read(a.candidate/"rarity-candidate-reviewed-not-live.json")
    clean=read(a.identity/"national-direct-candidate-not-live.json")
    audit=read(a.identity/"report.json")
    iso=read(a.isolation/"report.json")
    rows=read(a.isolation/"dominance-cache.json")
    border=read(a.border/"report.json")
    impact=read(a.border/"border-impact.json")
    targets=read(a.isolation/"target-identity-review.json")
    assert len(base)==len(before)==len(clean)==181741 and set(base)==set(before)==set(clean)
    assert digest(base)==BASE
    assert digest(before)==audit["candidateSha256"]=="0988367b065072ee8f50bab177e0279226aa259c883888160708020d4e858713"
    assert digest(clean)==audit["nationalCandidateSha256"]
    assert audit["status"]=="national-direct-type-replay-not-live"
    assert set(rows)=={k for k in before if summit(source[k])} and len(rows)==22782
    assert border["comparisonRadiusKm"]==10 and not border["failedBoxes"]
    assert border["massifMappingValid"] and len(impact)==border["affectedDominance"]
    revised={r["id"]:r["conservativeDominance"] for r in impact}
    assert len(revised)==len(impact) and set(revised)<=set(rows)
    reject={r["id"] for r in read(a.identity/"rejected.json")}
    scored,type_base,bonus,_=historical_scores(source,base)
    final=dict(clean);selection="iso10_2km_250m";border_changes=[]
    for k,row in rows.items():
        if row["status"]!="ok":continue
        p=dict(source[k])
        if k in REVIEW_TYPES:p["c"],p["t2"]=REVIEW_TYPES[k]
        if k in reject:p.update(sl=0,wd=None,wp=None,wikipedia=None)
        original=row["variants"][selection]["bonus"]
        rb=min(original,revised.get(k,original))
        assert 0<=rb<=original<=1.5
        raw=round(type_base(p)+bonus(p)+memorial_bonus(p,type_base),3)
        mh=1.5 if p.get("mh")==2 else .75 if p.get("mh")==1 else .5 if p.get("mho") else 0
        inc=max(0,min(1.5,mh+rb)-mh)
        score=round(raw+inc,3)
        level=2 if score>=4.25 and not scored[k]["gen"] else 1 if score>=2 else 0
        final[k]=L[max(L.index(clean[k]),level)] if rb else clean[k]
        if rb<original:border_changes.append({"id":k,"name":p["n"],"oldBonus":original,"newBonus":rb,"rarity":final[k]})
    assert set(final)==set(base) and set(final.values())<=set(L)
    counts=collections.Counter(final.values())
    pct=100*counts["exceptionnelle"]/len(final)
    witness_ids={"Chamechaude":"n433265195","Moucherotte":"n1508804918","Dent de Crolles":"n26862779","Grand Ballon":"n26862526","Mont Ventoux":"n411436529","Pic du Midi de Bigorre":"n26864245"}
    witness={name:final[k] for name,k in witness_ids.items()}
    xy=(44.702,6.868)
    local=[k for k,r in rows.items() if r["status"]=="ok" and abs(source[k]["lat"]-xy[0])<.13 and abs(source[k]["lon"]-xy[1])<.22 and distance(source[k],xy)<=12]
    assert len(local)==79
    st=[source[k]["n"] for k in local if final[k]=="exceptionnelle"]
    # Audit catalogue omissions and possible duplicates, never create or merge
    # cards during rarity release generation.
    target_checks={}
    for name in ("Crêt de la Neige","Puy de Dôme","Puy de Sancy"):
        found=[{"id":r["id"],"category":r["category"],"qid":r.get("qid"),"rarity":final.get(r["id"])} for r in targets if r["name"].casefold()==name.casefold()]
        target_checks[name]=found
    target_ok=all(len(v)==1 and v[0]["category"]=="sommet" and v[0]["qid"] and v[0]["rarity"]=="exceptionnelle" for v in target_checks.values())
    gates={"nationalUnder4":pct<4,"grenobleWitnesses":all(witness[n]=="exceptionnelle" for n in ("Chamechaude","Moucherotte","Dent de Crolles")),"saintVeranUnder10":len(st)<10,"grandBallon":witness["Grand Ballon"]=="exceptionnelle","massifData":border["massifMappingValid"],"targetCatalogueVerified":target_ok,"frontierCoverageCertified":bool(border.get("coverageCertified")),"directAuditMatchesReviewed":audit["differencesFromReviewed74"]==0}
    report={"status":"v1-preview-not-live","candidateSha256":digest(final),"baselineSha256":digest(base),"total":len(final),"counts":dict(counts),"percentages":{k:round(100*v/len(final),4) for k,v in counts.items()},"gates":gates,"releaseReady":all(gates.values()),"witnesses":witness,"saintVeran":{"summits":len(local),"exceptional":len(st),"names":st},"catalogueTargets":target_checks,"borderAdjustedBonuses":len(border_changes),"identity":audit,"rules":{"thresholds":[2,4.25],"localReliefMinimum":250,"localReliefRadiusKm":2,"isolationKm":[3,6,10],"isolationBonus":[.5,1,1.5],"combinedBonusCap":1.5,"naturalProtectionBonus":"not included V1","unknownWikidata":"retained, not guessed","earnedCards":"immutable"},"limitations":["Broad cached border boxes do not establish exhaustive 10 km border coverage.","Catalogue duplicate/missing summit corrections are separate from rarity calculation.","No production publication."]}
    write(a.out/"rarity-v1-preview-not-live.json",final);write(a.out/"rarity-v1-manifest.json",report);write(a.out/"border-adjustments.json",border_changes)
    print("CIMES_RARITY_V1_CLOSURE",json.dumps(report,ensure_ascii=False),flush=True)
    # This job evaluates a preview, not production release. The separate
    # release gate reads releaseReady and will refuse an unqualified preview.
    assert gates["nationalUnder4"] and gates["grenobleWitnesses"] and gates["saintVeranUnder10"],"Core product criteria failed"
if __name__=="__main__":main()
