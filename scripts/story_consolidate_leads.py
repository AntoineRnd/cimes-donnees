"""Consolidate validated story leads and produce short, original factual
Mérimée drafts using structured dates only. References, not publication.
Never replace existing history, change a catalogue identity or recalculate rarity.
"""
import argparse,collections,datetime,json,pathlib,re
from photo_priority_audit import read
import story_merimee_enrichment as base
from story_merimee_variants import PIN,explicit_date
def consolidate(coverage,baseline,variants,dt):
    for p in (coverage,baseline,variants,dt):
        if read(p/"summary.json")["registry_sha256"]!=base.REGISTRY:raise ValueError("Wrong registry")
    byid={r["id"]:r for r in read(coverage/"missing-material.json")}
    if len(byid)!=40411:raise ValueError("Wrong inventory")
    groups=[("existing",read(baseline/"known-leads.json"),962),("merimee",read(baseline/"new-merimee-leads.json"),130),
            ("merimee",read(variants/"additional-merimee-leads.json"),14),("datatourisme",read(dt/"additional-datatourisme-leads.json"),37)]
    manifest={}
    for source,rows,n in groups:
        if len(rows)!=n:raise ValueError("Unexpected baseline "+source)
        for r in rows:
            i=r["id"]
            if i in manifest or i not in byid or r["rarity"]!=byid[i]["rarity"]:raise ValueError("Identity or rarity conflict "+i)
            manifest[i]={"id":i,"name":byid[i]["name"],"rarity":r["rarity"],"category":byid[i]["category"],"source_group":source,
                         "evidence":r,"status":"candidate_not_published"}
    if len(manifest)!=1143:raise ValueError("Wrong total")
    return manifest
def protection(value):
    # Only one explicit unambiguous date, avoid inferring that the entire
    # monument was classified when the source may refer to a portion.
    value=str(value or "").strip()
    m=re.fullmatch(r"(\d{4})[/-](\d{2})[/-](\d{2})\s*:\s*(class[ée] MH|inscrit MH|inscrite MH)",value,re.I)
    if not m:return None
    try:d=datetime.date(*map(int,m.groups()[:3]))
    except ValueError:return None
    if not 1840<=d.year<=datetime.date.today().year:return None
    return {"year":d.year,"kind":"classement" if base.norm(m[4]).startswith("classe") else "inscription"}
def draft(r):
    century=base.period(r.get("century",""));year=explicit_date(r.get("date",""))
    sec=base.period(r.get("secondary",""));prot=protection(r.get("protection",""))
    text=[];facts={}
    if century:
        facts["main_campaign"]=century
        text.append("La principale campagne de construction documentée par Mérimée remonte au "+century+".")
    elif year:
        facts["documented_date"]=year
        text.append("La notice Mérimée associe à cet édifice la date de "+str(year)+".")
    if sec and sec!=century and century:
        facts["secondary_campaign"]=sec
        text.append("Une autre campagne de construction est signalée au "+sec+".")
    if prot:
        facts["protection"]=prot
        text.append("La notice mentionne une mesure de "+prot["kind"]+" au titre des monuments historiques en "+str(prot["year"])+".")
    return (" ".join(text) or None),facts
def merimee_facts(path,manifest):
    import pyarrow.parquet as pq
    pf=pq.ParquetFile(path)
    cols={"ref":"Reference","century":"Siecle_de_la_campagne_principale_de_construction","date":"Datation_de_l_edifice",
          "secondary":"Siecle_de_campagne_secondaire_de_construction","protection":"Date_et_typologie_de_la_protection","updated":"Date_de_la_derniere_mise_a_jour"}
    if not set(cols.values())<=set(pf.schema_arrow.names):raise ValueError("Missing qualified field")
    refs={v["evidence"]["reference"]:i for i,v in manifest.items() if v["source_group"]=="merimee"}
    if len(refs)!=144:raise ValueError("Duplicate Mérimée reference")
    out={};seen=set()
    for batch in pf.iter_batches(batch_size=2048,columns=list(cols.values())):
        for record in batch.to_pylist():
            r={k:base.structured_value(record.get(v)) for k,v in cols.items()}
            ref=r["ref"]
            if ref not in refs:continue
            if ref in seen:raise ValueError("Duplicate source record "+ref)
            seen.add(ref);i=refs[ref]
            text,facts=draft(r)
            if text:
                out[i]={"id":i,"name":manifest[i]["name"],"rarity":manifest[i]["rarity"],"text":text,"facts":facts,
                        "source":"Ministère de la Culture · Mérimée","source_url":"https://pop.culture.gouv.fr/notice/merimee/"+ref,
                        "source_updated":r["updated"],"source_snapshot_sha256":PIN,"license":"Licence Ouverte 2.0","status":"factual_draft_not_published"}
    if set(refs)!=seen:raise ValueError("Missing source notices")
    return out
def main():
    a=argparse.ArgumentParser()
    for x in ("coverage","baseline","variants","datatourisme","parquet","output"):a.add_argument("--"+x,type=pathlib.Path,required=True)
    args=a.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    manifest=consolidate(args.coverage,args.baseline,args.variants,args.datatourisme)
    (args.output/"source-manifest.json").write_text(json.dumps(list(manifest.values()),ensure_ascii=False,indent=2))
    source=base.download(args.parquet)
    if source["sha256"]!=PIN:raise ValueError("Source snapshot changed; requalification required")
    drafts=merimee_facts(args.parquet,manifest)
    report={"registry_sha256":base.REGISTRY,"source_manifest_count":len(manifest),"by_rarity":dict(collections.Counter(r["rarity"] for r in manifest.values())),
            "merimee_drafts":len(drafts),"merimee_without_structured_draft":144-len(drafts),"drafts_with_multiple_facts":sum(len(r["facts"])>1 for r in drafts.values()),
            "drafts_by_rarity":dict(collections.Counter(r["rarity"] for r in drafts.values())),"approved_texts":0,
            "note":"Original short factual drafts only, not a finished history. Existing Wikipedia and DATAtourisme leads remain unvalidated as text. No publication or catalogue change."}
    for name,obj in (("summary",report),("merimee-factual-drafts",list(drafts.values()))):
        (args.output/(name+".json")).write_text(json.dumps(obj,ensure_ascii=False,indent=2))
    print("STORY_CONSOLIDATED",json.dumps(report,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
