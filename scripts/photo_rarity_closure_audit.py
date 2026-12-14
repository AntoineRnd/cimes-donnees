"""Targeted Wikidata closure audit for the approved floor preview.
Read-only evidence collection. Preserve every checkpoint. No release on
incomplete evidence; never bypass Wikimedia maxlag or infer missing articles.
"""
import argparse,collections,csv,io,json,pathlib,re,time,zipfile,urllib.parse,urllib.request,urllib.error
from photo_priority_audit import catalogue,canonicalize,load_registry,digest
from photo_rarity_diagnostic import WITNESSES,wiki_sites,EXCLUDED
from photo_reference_proposals import UA,WIKIDATA
from photo_national_batch import batches

PREVIEW="0a851fd4510d82c1e8efea61bf031d9a1d97df5abfde7f16dfa7331f18a532d8"
class TemporaryWikidataError(RuntimeError):
    def __init__(self,message,retry_after=0):
        super().__init__(message)
        self.retry_after=retry_after

def single_request(part):
    # One request per attempt, no nested retry loop. Honour maxlag and
    # Retry-After; do not switch endpoint to circumvent service backpressure.
    params={"action":"wbgetentities","ids":"|".join(part),"props":"sitelinks","format":"json","maxlag":5}
    req=urllib.request.Request(WIKIDATA+"?"+urllib.parse.urlencode(params),headers={"User-Agent":UA})
    def retry_delay(headers):
        try:return max(0,int(headers.get("Retry-After","0")))
        except (ValueError,TypeError):return 0
    try:
        with urllib.request.urlopen(req,timeout=30) as resp:
            delay=retry_delay(resp.headers)
            data=json.load(resp)
    except urllib.error.HTTPError as exc:
        if exc.code in (429,500,502,503,504):
            raise TemporaryWikidataError("HTTP "+str(exc.code),retry_delay(exc.headers)) from exc
        raise
    if "error" in data:
        error=data["error"]
        if error.get("code") in ("maxlag","ratelimited","readonly"):
            raise TemporaryWikidataError(str(error)[:250],delay)
        raise RuntimeError(str(error)[:250])
    return data

def reasons(row,category,change):
    lo,hi=float(row["score"]),float(row["score_upper"])
    if row["named"]!="1":return []
    why=[]
    if row["id"] in WITNESSES:why.append("witness")
    if row["rarity_before"]=="exceptionnelle" or row["category"]=="sommet":return why
    if row["rarity"]=="exceptionnelle":
        why.append("new_exceptional")
        if change and change.get("heritage_gate") and change.get("frwiki") is None:why.append("unverified_frwiki")
    if lo<4.25<=hi:why.append("national_threshold_crossing")
    if category.get("percentile_eligible") and category["category_exceptional"].get("needed",0)>0:
        m=category["category_exceptional"]
        cut=m.get("boundary_score")
        if cut is None:cut=m.get("cutoff_score")
        cut=max(3.0,cut if cut is not None else 3.0)
        if hi>=cut and lo<=cut and hi>lo:why.append("exceptional_category_boundary")
        if lo<3<=hi and cut==3.0:why.append("exceptional_floor_crossing")
    # Existing remarkable choices use a historical pinned score. Check only
    # candidates whose uncertainty can affect the relevant percentile boundary.
    m=category["category_remarkable"]
    if row["rarity_before"]=="classique" and row["rarity"]!="exceptionnelle" and m.get("needed",0)>0:
        cut=max(1.0,m.get("cutoff_score") or 1.0)
        if hi>=cut and lo<=cut and hi>lo:why.append("remarkable_category_boundary")
    if row["language_status"]=="zero_stored" and not any(x in why for x in ("witness","unverified_frwiki","new_exceptional")):return []
    return why

def collect(args):
    def read(p):return json.loads(p.read_text())
    summary=read(args.preview/"summary.json")
    before=read(args.preview/"candidate-not-live.json")
    if summary["candidate_digest"]!=PREVIEW or digest(before)!=PREVIEW:raise ValueError("Wrong approved preview")
    changes={r["id"]:r for r in read(args.preview/"changes-review.json") if r["rarity"]=="exceptionnelle"}
    levels,aliases,overrides,_=load_registry(args.atlas_root)
    raw,regions,conflicts=catalogue(args.atlas_root/"enrichi")
    if conflicts:raise ValueError("Catalogue conflicts")
    reject={r["id"] for r in read(args.direct/"rejected.json")}
    if len(reject)!=91:raise ValueError("Wrong identity audit")
    qid_by_id={i:p.get("wd") if i not in reject else None for i,p,_,_ in canonicalize(raw,regions,aliases,overrides,True)}
    tasks=[];unlinked=[]
    with zipfile.ZipFile(args.preview/"cimes-rarete-geolocalisee-PLANCHERS-PROVISOIRE.zip") as z:
        with z.open(z.namelist()[0]) as f:
            for row in csv.DictReader(io.TextIOWrapper(f,encoding="utf-8")):
                c=summary["categories"].get(row["category"])
                if not c:continue
                why=reasons(row,c,changes.get(row["id"]))
                if not why:continue
                q=qid_by_id.get(row["id"])
                record={"id":row["id"],"name":row["name"],"qid":q,"category":row["category"],"score_lower":float(row["score"]),"score_upper":float(row["score_upper"]),"rarity":row["rarity"],"reasons":why}
                if isinstance(q,str) and re.fullmatch(r"Q\d+",q):tasks.append(record)
                else:unlinked.append(record)
    if not set(WITNESSES)<={r["id"] for r in tasks}:raise ValueError("Missing linked witness")
    return tasks,unlinked

def main():
    a=argparse.ArgumentParser()
    for arg in ("atlas-root","direct","preview","output"):a.add_argument("--"+arg,type=pathlib.Path,required=True)
    a.add_argument("--prior",type=pathlib.Path)
    a.add_argument("--max-batches",type=int,default=200)
    a.add_argument("--scope",choices=("exceptional","all"),default="all")
    a.add_argument("--backoff",type=int,default=300)
    args=a.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    tasks,unlinked=collect(args)
    grouped=collections.defaultdict(list)
    for r in tasks:grouped[r["qid"]].append(r)
    def priority(q):
        tags={t for r in grouped[q] for t in r["reasons"]}
        return (0 if "witness" in tags else 1 if "new_exceptional" in tags else 2 if any("exceptional" in t or "national" in t for t in tags) else 3,q)
    qids=set(grouped);evidence={}
    if args.prior:
        saved=json.loads((args.prior/"summary.json").read_text())
        if saved["preview_digest"]!=PREVIEW:raise ValueError("Wrong checkpoint")
        evidence={q:v for q,v in json.loads((args.prior/"sitelink-evidence.json").read_text()).items() if q in qids and isinstance(v,list)}
    initial=len(evidence)
    scoped={q for q in qids if args.scope=="all" or priority(q)[0]<3}
    pending=sorted(scoped-set(evidence),key=priority)
    first=[q for q in pending if priority(q)[0]==0]
    rest=[q for q in pending if priority(q)[0]!=0]
    work=([first] if first else [])+list(batches(rest,50))
    failures=[];paused=False
    def save_evidence():
        p=args.output/"sitelink-evidence.json"
        t=p.with_suffix(".tmp");t.write_text(json.dumps(evidence,ensure_ascii=False,separators=(",",":")));t.replace(p)
    (args.output/"tasks.json").write_text(json.dumps(tasks,ensure_ascii=False,separators=(",",":")))
    (args.output/"unlinked-review.json").write_text(json.dumps(unlinked,ensure_ascii=False,indent=2))
    save_evidence()
    print("CLOSURE_QUEUE",json.dumps({"rows":len(tasks),"qids":len(qids),"initial_resolved":initial,"scope":args.scope,"scope_qids":len(scoped),"scope_pending":len(pending),"reason_counts":collections.Counter(t for r in tasks for t in r["reasons"]),"priority_counts":collections.Counter(priority(q)[0] for q in qids),"unlinked":len(unlinked)}),flush=True)
    for part in work[:args.max_batches]:
        for attempt in range(2):
            try:
                response=single_request(part)
                for q in part:
                    sites=wiki_sites(response.get("entities",{}).get(q,{}))
                    if sites is not None:evidence[q]=sorted(sites)
                break
            except (OSError,ValueError,RuntimeError) as exc:
                msg=str(exc)[:250]
                temporary=isinstance(exc,TemporaryWikidataError) or any(x in msg.lower() for x in ("maxlag","429","503","too busy","timeout","timed out"))
                if temporary and attempt==0:
                    delay=max(args.backoff,getattr(exc,"retry_after",0))
                    if delay<=900:
                        print("CLOSURE_BACKOFF",delay,msg,flush=True);time.sleep(delay);continue
                failures.append({"qids":part,"error":msg});paused=True;break
        save_evidence()
        print("CLOSURE_PROGRESS",len(scoped&set(evidence)),"/",len(scoped),"scope",args.scope,flush=True)
        if paused:break
        time.sleep(2)
    unresolved=sorted(qids-set(evidence),key=priority)
    scope_unresolved=sorted(scoped-set(evidence),key=priority)
    (args.output/"pending-qids.json").write_text(json.dumps(unresolved))
    def record(r):
        sites=evidence.get(r["qid"])
        return {**r,"verified":sites is not None,"actual_wikipedia_count":len(sites) if sites is not None else None,"actual_filtered_count":len(set(sites)-EXCLUDED) if sites is not None else None,"excluded_editions":sorted(set(sites)&EXCLUDED) if sites is not None else None,"frwiki":"frwiki" in sites if sites is not None else None}
    witness={WITNESSES[r["id"]]:record(r) for r in tasks if r["id"] in WITNESSES}
    verified_promotions=[record(r) for r in tasks if "new_exceptional" in r["reasons"] and r["qid"] in evidence]
    report={"preview_digest":PREVIEW,"requested_qids":len(qids),"scope":args.scope,"scope_requested_qids":len(scoped),"scope_resolved_qids":len(scoped&set(evidence)),"scope_pending_qids":len(scope_unresolved),"scope_complete":not scope_unresolved and not failures,"resolved_qids":len(evidence),"initial_resolved":initial,"pending_qids":len(unresolved),"endpoint_paused":paused,"failures":failures,"witnesses":witness,"verified_new_exceptional_rows":len(verified_promotions),"unlinked_rows":len(unlinked),"unlinked_exceptional_rows":sum("new_exceptional" in r["reasons"] for r in unlinked),"unlinked_uncertain_rows":sum(r["score_lower"]!=r["score_upper"] for r in unlinked),"complete":not unresolved and not failures,"publication":False,"freeze_ready":False,"limitations":["Current actual Wikipedia edition lists, not historical snapshots. No tier assigned by this audit.","No automatic publication or freeze; replay the same approved rule with verified evidence and compare changes.","Unlinked places and uncertain historical counts remain explicitly flagged.","Targeted boundary scope, not a census of all 181727 named places. Changes in live counts outside audited scope may exist.","Existing exceptional and qualified summit tiers protected."]}
    (args.output/"summary.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
    (args.output/"verified-promotions.json").write_text(json.dumps(verified_promotions,ensure_ascii=False,indent=2))
    print("CLOSURE_AUDIT",json.dumps(report,ensure_ascii=False),flush=True)
    if not report["scope_complete"]:raise SystemExit(2)
if __name__=="__main__":main()
