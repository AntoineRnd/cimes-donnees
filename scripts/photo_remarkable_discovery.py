"""National representative pilot for remarkable cards missing image references.
600 linked places and 120 unlinked, category/region round robin, reference-only.
No downloads, license gate, production write, or rarity changes.
"""
import argparse,collections,hashlib,json,pathlib,re
from photo_priority_audit import digest
from photo_reference_proposals import request,COMMONS,WIKIDATA,norm,key
from photo_national_batch import batches,claims
from photo_exceptional_pilot import entity_identity
from photo_discovery_remaining import add,candidate,search_commons
EXPECTED="8c27620e3c239a52cdc05532b655672eaa618e4ecc228d01a9424ed1e9efe337"
def valid_qid(p):return bool(re.fullmatch(r"Q\d+",str(p.get("qid") or "")))
def sample(rows,n):
    groups=collections.defaultdict(list)
    for p in rows:groups[(p.get("category") or "",(p.get("regions") or ["unknown"])[0])].append(p)
    queues=[]
    for k in sorted(groups):
        q=sorted(groups[k],key=lambda p:hashlib.sha256(p["id"].encode()).hexdigest())
        queues.append(collections.deque(q))
    out=[]
    while queues and len(out)<n:
        for q in queues:
            if len(out)==n:break
            if q:out.append(q.popleft())
        queues=[q for q in queues if q]
    return out
def localkey(s):
    return key(re.sub(r"^(?:File|Fichier|Datei|Archivo):","",str(s or ""),flags=re.I))
def wiki_primary(entities,lang):
    api="https://"+lang+".wikipedia.org/w/api.php"
    titles={q:e.get("sitelinks",{}).get(lang+"wiki",{}).get("title") for q,e in entities.items()}
    out={}
    for part in batches([(q,t) for q,t in titles.items() if t],20):
        data=request(api,{"action":"query","titles":"|".join(t for q,t in part),"prop":"pageimages|pageprops","piprop":"name","pilicense":"any","ppprop":"wikibase_item","redirects":1,"format":"json"})
        for p in data.get("query",{}).get("pages",{}).values():
            q=p.get("pageprops",{}).get("wikibase_item")
            if q in dict(part) and p.get("pageimage"):out[q]=(api,p["pageimage"])
    return out
def metadata(files,errors,label):
    groups=collections.defaultdict(dict)
    for f in files:
        groups[f["host"]][localkey(f["file"])]=f
    out={}
    for host,by in groups.items():
        for part in batches(list(by.values()),25):
            try:
                d=request(host,{"action":"query","titles":"|".join("File:"+f["file"] for f in part),"prop":"imageinfo|coordinates","iiprop":"url|size|mime|extmetadata","iiextmetadatafilter":"Artist|LicenseShortName|LicenseUrl|Restrictions","format":"json"})
                for p in d.get("query",{}).get("pages",{}).values():
                    out[(host,localkey(p.get("title")))]=p
            except (OSError,ValueError,RuntimeError) as e:
                errors.append({"stage":"metadata","batch":label,"error":str(e)[:200]})
    return out
def main():
    a=argparse.ArgumentParser()
    for arg in ("candidate","audit","output"):a.add_argument("--"+arg,type=pathlib.Path,required=True)
    a.add_argument("--linked",type=int,default=600);a.add_argument("--unlinked",type=int,default=120)
    args=a.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    mapping=json.loads(args.candidate.read_text());audit=json.loads(args.audit.read_text())
    if digest(mapping)!=EXPECTED:raise ValueError("Wrong pinned candidate")
    pool=[p for p in audit if mapping.get(p["id"])=="remarquable"]
    if len(pool)!=21364:raise ValueError("Unexpected remarkable panel")
    linked=[p for p in pool if valid_qid(p)];unlinked=[p for p in pool if not valid_qid(p)]
    selected=sample(linked,args.linked)+sample(unlinked,args.unlinked)
    (args.output/"panel.json").write_text(json.dumps(selected,ensure_ascii=False))
    rows=[];errors=[]
    def record(p,files,pages,ident):
        found={}
        for f in files.values():
            c=candidate(p,f,pages.get((f["host"],localkey(f["file"])),{}),ident)
            if c:
                old=found.setdefault(c["source_page"],c)
                old["sources"]=sorted(set(old["sources"]+c["sources"]))
        priority={"direct_subject_review":0,"name_and_location_review":1,"manual_subject_review":2}
        matches=sorted(found.values(),key=lambda c:(priority[c["subject_evidence"]],c["file"]))
        rows.append({"id":p["id"],"name":p["name"],"qid":p.get("qid"),"category":p.get("category"),"regions":p.get("regions"),"identity":ident,"candidates":matches})
    def save():
        results={}
        for label,subset in [("linked",[r for r in rows if valid_qid(r)]),("unlinked",[r for r in rows if not valid_qid(r)])]:
            results[label]={"processed":len(subset),"with_candidate":sum(bool(r["candidates"]) for r in subset),"with_subject_evidence":sum(any(c["subject_evidence"]!="manual_subject_review" for c in r["candidates"]) for r in subset),"with_license_metadata_pass":sum(any(c["license_metadata"]["metadata_pass"] for c in r["candidates"]) for r in subset)}
        report={"pool":len(pool),"linked_pool":len(linked),"unlinked_pool":len(unlinked),"sample_size":len(selected),"strata":"category and first region; round robin; deterministic hash within stratum; not a population-weighted estimate","results":results,"total_candidates":sum(len(r["candidates"]) for r in rows),"errors":errors,"publication_approved":0}
        (args.output/"summary.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
        (args.output/"candidates.json").write_text(json.dumps(rows,ensure_ascii=False,separators=(",",":")))
        print("REMARKABLE_DISCOVERY",json.dumps({**report,"errors":len(errors)},ensure_ascii=False),flush=True)
    for chunk in batches([p for p in selected if valid_qid(p)],20):
        qids=sorted({p["qid"] for p in chunk});files={}
        try:
            entities=request(WIKIDATA,{"action":"wbgetentities","ids":"|".join(qids),"props":"claims|labels|aliases|sitelinks","languages":"fr","sitefilter":"frwiki|enwiki|dewiki|itwiki|eswiki","format":"json"}).get("entities",{})
            primary={}
            for lang in ("fr","en","de","it","es"):
                # Search further editions only if no primary photo yet.
                primary.update(wiki_primary({q:e for q,e in entities.items() if q not in primary},lang))
            for q in qids:
                f={};e=entities.get(q,{})
                for img in claims(e,"P18"):add(f,COMMONS,img,"wikidata_P18")
                if q in primary:
                    host,img=primary[q];add(f,host,img,"article_primary")
                files[q]=f
            pages=metadata([f for fs in files.values() for f in fs.values()],errors,qids[0])
            for p in chunk:record(p,files[p["qid"]],pages,entity_identity(p,entities.get(p["qid"],{})))
        except (OSError,ValueError,RuntimeError,KeyError) as e:
            errors.append({"stage":"linked","ids":[p["id"] for p in chunk],"error":str(e)[:200]})
        save()
    for p in [p for p in selected if not valid_qid(p)]:
        f={}
        try:
            search_commons(f,p)
            pages=metadata(list(f.values()),errors,p["id"])
            record(p,f,pages,{"state":"needs_identity_review"})
        except (OSError,ValueError,RuntimeError,KeyError) as e:
            errors.append({"stage":"unlinked","id":p["id"],"error":str(e)[:200]})
        if len(rows)%20==0:save()
    save()
    if errors:raise SystemExit(2)
if __name__=="__main__":main()
