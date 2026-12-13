"""Consolidate the reviewed summit groups in a staging catalogue.
Preserve every legacy identifier through a canonical alias map; never deploy.
"""
import argparse,collections,json,pathlib
from rarete_atlas_staging import load,digest,write
from rarete_aplusplus_comparison import BASE,historical_scores,memorial_bonus
from rarete_territoriale_simulation import L
from rarete_summit_duplicate_inventory import pair
def main():
    a=argparse.ArgumentParser()
    for arg in ("source","inventory","identity","isolation","border","preview","out"):a.add_argument("--"+arg,type=pathlib.Path,required=True)
    a=a.parse_args();a.out.mkdir(parents=True,exist_ok=True)
    def read(p):return json.loads(p.read_text())
    source,_,_,conflicts=load(a.source);assert not conflicts
    base=read(a.source/"rarete/rarete-par-lieu-corrigee.json");assert digest(base)==BASE
    groups=read(a.inventory/"duplicate-groups.json")
    inventory=read(a.inventory/"report.json")
    assert len(groups)==inventory["groups"]==13 and inventory["entriesAffected"]==27 and not inventory["groupsNeedingReview"]
    rarity=read(a.preview/"rarity-v1-preview-not-live.json")
    manifest=read(a.preview/"rarity-v1-manifest.json")
    assert digest(rarity)==manifest["candidateSha256"] and set(rarity)==set(base)
    dominance=read(a.isolation/"dominance-cache.json")
    rejected={r["id"] for r in read(a.identity/"rejected.json")}
    adjusted={r["id"]:r["conservativeDominance"] for r in read(a.border/"border-impact.json")}
    scored,type_base,bonus,_=historical_scores(source,base)
    aliases={};canonical={};audit=[];unique=dict(rarity)
    for group in groups:
        ids=sorted(r["id"] for r in group["entries"])
        assert group["allPairsMeetRule"] and not group["conflictingQids"] and not group["requiresReview"]
        assert all(pair(source[k],source[j]) is not None for i,k in enumerate(ids) for j in ids[i+1:])
        assert all(k not in aliases and k not in canonical for k in ids)
        def notability(k):
            return 0 if k in rejected else int(source[k].get("sl") or 0)
        # Keep the identifier with the strongest valid identity, then prefer
        # the richest sitelink evidence. Never reassign an earned card's tier.
        keep=max(ids,key=lambda k:(notability(k),bool(source[k].get("wd") and k not in rejected),float(source[k].get("ele") or 0),k))
        p=dict(source[keep])
        if keep in rejected:p.update(sl=0,wd=None,wp=None,wikipedia=None)
        best=max(ids,key=lambda k:(float(source[k].get("ele") or 0),k))
        # Location and altitude follow the highest surveyed catalogue summit.
        # Use the merged name and valid identity of the canonical card.
        for f in ("lat","lon","ele"):p[f]=source[best][f]
        def reliefbonus(k):
            r=dominance[k]
            if r["status"]!="ok":return 0
            b=r["variants"]["iso10_2km_250m"]["bonus"]
            return min(b,adjusted.get(k,b))
        rb=max(map(reliefbonus,ids))
        mh=1.5 if p.get("mh")==2 else .75 if p.get("mh")==1 else .5 if p.get("mho") else 0
        score=round(type_base(p)+bonus(p)+memorial_bonus(p,type_base)+max(0,min(1.5,mh+rb)-mh),3)
        level=2 if score>=4.25 and not scored[keep]["gen"] else 1 if score>=2 else 0
        tier=L[max(level,max(L.index(rarity[k]) for k in ids))]
        canonical[keep]=p
        unique[keep]=tier
        for k in ids:
            if k!=keep:aliases[k]=keep;unique.pop(k)
        audit.append({"name":group["name"],"canonical":keep,"members":ids,"coordinateSource":best,"sitelinks":notability(keep),"bonus":rb,"score":score,"rarity":tier})
    assert len(aliases)==14 and len(canonical)==13
    assert set(unique)|set(aliases)==set(base) and not set(unique)&set(aliases)
    assert set(aliases.values())<=set(unique)
    cret=[g for g in audit if set(g["members"])=={"n12170574061","n26862743"}]
    assert len(cret)==1
    counts=collections.Counter(unique.values())
    report={"status":"staging-aliases-not-live","groups":len(canonical),"aliases":len(aliases),"uniqueCards":len(unique),"counts":dict(counts),"percentages":{k:round(100*v/len(unique),4) for k,v in counts.items()},"cret":cret[0],"inputRaritySha256":digest(rarity),"outputRaritySha256":digest(unique),"aliasSha256":digest(aliases),"requiresAppAliasSupport":True,"earnedRaritiesUnchanged":True}
    write(a.out/"summit-aliases.json",aliases);write(a.out/"canonical-summit-overrides.json",canonical)
    write(a.out/"rarity-consolidated-not-live.json",unique);write(a.out/"merge-audit.json",audit);write(a.out/"report.json",report)
    for row in audit:print("CIMES_SUMMIT_MERGE",json.dumps(row,ensure_ascii=False),flush=True)
    print("CIMES_SUMMIT_CONSOLIDATION",json.dumps(report,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
