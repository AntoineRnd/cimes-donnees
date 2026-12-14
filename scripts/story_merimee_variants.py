"""Second pass over the already qualified Mérimée source. Add candidates,
never replace baseline links. Explicit aliases and dedicated church vocables,
not edit-distance or arbitrary word overlap. All matches retain category,
distance, and ambiguity gates. No publication.
"""
import argparse,collections,json,pathlib,re
from photo_priority_audit import read,load_registry,catalogue,canonicalize
import story_merimee_enrichment as base
REGISTRY=base.REGISTRY
PIN="5e698e943d3b0ba96e86edbfd7929dac12093803b982c429ac0e9aa2da0fe9a2"
RELIGIOUS={"eglise","chapelle","cathedrale","basilique","abbatiale","abbaye","prieure"}
def key(s):
    n=base.norm(s)
    n=re.sub(r"\bst\b","saint",n)
    n=re.sub(r"\bste\b","sainte",n)
    return n
def variants(r):
    out={}
    def add(s,why):
        if base.distinct(s):out.setdefault(key(s),why)
    for field in ("title","other"):
        text=r.get(field,"")
        add(text,field)
        # Parentheses only: retain exact main title and explicit alternative,
        # not arbitrary fragments split out of historical prose.
        m=re.fullmatch(r"(.+?)\s*\(([^()]+)\)\s*",text)
        if m:
            add(m[1],field+"_main")
            add(m[2],field+"_parenthetical")
        if field=="other":
            for part in re.split(r"\s*;\s*|\s*\|\s*",text):add(part,"explicit_alias")
    # The vocable is a dedicated source field, not a guessed saint name.
    deno=base.norm(r.get("deno",""))
    if deno in RELIGIOUS:
        voc=r.get("vocable","")
        if voc and len(voc)<100 and not re.search(r"[;|/]",voc):
            v=key(voc)
            if re.match(r"^(saint|sainte|notre dame|sacre coeur|saints)\b",v):
                add(deno+" "+v,"religious_vocable")
    return out
def explicit_date(value):
    value=str(value or "").strip()
    if not re.fullmatch(r"(?:1[0-9]{3}|20[0-2][0-9])",value):return None
    return int(value)
def read_extended(path):
    import pyarrow.parquet as pq
    pf=pq.ParquetFile(path)
    names=pf.schema_arrow.names
    m=base.fields(names)
    for field,column in (("vocable","Vocable___pour_les_edifices_cultuels"),("date","Datation_de_l_edifice")):
        if column not in names:raise ValueError("Missing qualified source field "+column)
        m[field]=column
    for batch in pf.iter_batches(batch_size=2048,columns=sorted({v for v in m.values() if v})):
        for row in batch.to_pylist():
            yield {k:base.structured_value(row.get(v)) if v else "" for k,v in m.items()}
def expand(places,targets,records,baseline):
    # All catalogue identities, not just missing-text targets, participate.
    idx=collections.defaultdict(list);counts=collections.Counter()
    for i,p in places.items():
        n=p.get("n")
        if base.distinct(n) and base.point(p.get("lat"),p.get("lon")):idx[key(n)].append((i,p))
    owners={r["reference"]:r["id"] for r in baseline}
    proposed=collections.defaultdict(dict)
    for r in records:
        counts["rows"]+=1
        ref=r["ref"]
        if not re.fullmatch(r"PA[0-9A-Z]{8}",ref) or ref in owners:continue
        pos=base.parse_point(r["coords"])
        if not pos:continue
        near={}
        for name,reason in variants(r).items():
            for i,p in idx.get(name,[]):
                d=base.distance(pos,base.point(p["lat"],p["lon"]))
                # Tighter radius for variants; retain uniqueness before
                # selecting target or filtering category.
                if d<=75:near[i]=(p,d,reason)
        if len(near)!=1:
            if near:counts["ambiguous_place"]+=1
            continue
        i,(p,d,reason)=next(iter(near.items()))
        if i not in targets:continue
        if not base.compatible(p,r):counts["type_mismatch"]+=1;continue
        century=base.period(r.get("century",""));year=explicit_date(r.get("date",""))
        if len(r.get("history",""))<60 and not century and not year:
            counts["no_historical_material"]+=1;continue
        # Avoid asserting that a date with no explicit event denotes construction.
        draft=("La notice Mérimée situe la principale campagne de construction de cet édifice au "+century+".") if century else (f"La notice Mérimée associe à cet édifice la date de {year}." if year else None)
        rec={"id":i,"name":p["n"],"category":p.get("c"),"reference":ref,"source_url":"https://pop.culture.gouv.fr/notice/merimee/"+ref,
             "source":"Ministère de la Culture · Mérimée","license":"Licence Ouverte 2.0","notice_updated":r["updated"],"distance_m":round(d,1),
             "match_rule":reason,"historical_text_chars":len(r.get("history","")),"construction_century":century,"documented_date":year,
             "factual_draft":draft,"status":"source_candidate_not_published"}
        prior=proposed[i].get(ref)
        if prior is not None and prior!=rec:proposed[i]["conflict"]=None
        proposed[i][ref]=rec
    refs=collections.Counter(ref for choices in proposed.values() for ref in choices if ref!="conflict")
    out={}
    for i,choices in proposed.items():
        if len(choices)!=1 or "conflict" in choices:counts["ambiguous_notice"]+=1;continue
        ref,rec=next(iter(choices.items()))
        if refs[ref]!=1:counts["shared_notice"]+=1;continue
        out[i]=rec
    return out,dict(counts)
def main():
    a=argparse.ArgumentParser()
    for arg in ("atlas-root","coverage","baseline","output","parquet"):a.add_argument("--"+arg,type=pathlib.Path,required=True)
    args=a.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    prior=read(args.baseline/"summary.json")
    if prior["registry_sha256"]!=REGISTRY or prior["source"]["sha256"]!=PIN:raise ValueError("Wrong baseline")
    known=read(args.baseline/"known-leads.json");strict=read(args.baseline/"new-merimee-leads.json")
    excluded={r["id"] for r in known+strict}
    if len(known)!=962 or len(strict)!=130 or len(excluded)!=1092:raise ValueError("Baseline mismatch")
    summary=read(args.coverage/"summary.json")
    if summary["registry_sha256"]!=REGISTRY:raise ValueError("Wrong registry")
    queue=read(args.coverage/"missing-material.json");byid={r["id"]:r for r in queue}
    if len(byid)!=40411 or not excluded<=set(byid):raise ValueError("Wrong target inventory")
    source=base.download(args.parquet)
    if source["sha256"]!=PIN:raise ValueError("Source changed; review before comparison")
    _,aliases,overrides,_=load_registry(args.atlas_root)
    raw,regions,conflicts=catalogue(args.atlas_root/"enrichi")
    if conflicts:raise ValueError("Conflicting catalogue")
    places={i:p for i,p,_,_ in canonicalize(raw,regions,aliases,overrides,True)}
    targets=set(byid)-excluded
    out,counts=expand(places,targets,read_extended(args.parquet),strict)
    if counts.get("rows")!=46785 or set(out)&excluded:raise ValueError("Comparison integrity failed")
    for i,r in out.items():r["rarity"]=byid[i]["rarity"]
    report={"registry_sha256":REGISTRY,"source":source,"baseline_count":1092,"new_candidates":len(out),"combined_candidates":1092+len(out),"new_by_rarity":dict(collections.Counter(r["rarity"] for r in out.values())),"match_rules":dict(collections.Counter(r["match_rule"] for r in out.values())),"new_factual_drafts":sum(bool(r["factual_draft"]) for r in out.values()),"matching":counts,"approved_texts":0}
    for name,value in (("summary",report),("additional-merimee-leads",list(out.values()))):
        (args.output/(name+".json")).write_text(json.dumps(value,ensure_ascii=False,indent=2))
    print("STORY_VARIANTS",json.dumps(report,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
