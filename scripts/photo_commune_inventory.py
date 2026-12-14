"""National P18 reference inventory, not licence approval.
Use the official INSEE codes in bounded batches. Preserve tested selections.
No images downloaded, no app/CW5 writes. Unresolved => illustration.
"""
import argparse,collections,json,pathlib,time,urllib.error,datetime,email.utils
from photo_commune_pilot import GEO,SPARQL,CODE,get,municipalities,candidates
GEO_SHA="e4908650fa93b6ed7f3556e5733412438292e952cef1f79c348fba034db6b4d0"
def batch_query(codes):
    if not codes or len(codes)>160 or any(not CODE.fullmatch(c) for c in codes):raise ValueError("Invalid batch")
    values=" ".join('"'+c+'"' for c in codes)
    q="SELECT DISTINCT ?code ?item ?image WHERE { VALUES ?code { "+values+" } ?item wdt:P374 ?code; wdt:P18 ?image. } ORDER BY ?code ?image"
    obj,sha=get(SPARQL,{"format":"json","query":q})
    rows=obj.get("results",{}).get("bindings")
    if not isinstance(rows,list):raise ValueError("Invalid Wikidata result")
    return rows,sha
def retry_after_seconds(header,now=None):
    """Honor both Retry-After formats. If unknown, use a conservative delay."""
    if header:
        try:return max(120,int(header))
        except ValueError:
            try:
                dt=email.utils.parsedate_to_datetime(header)
                if dt.tzinfo is None:dt=dt.replace(tzinfo=datetime.timezone.utc)
                now=now or datetime.datetime.now(datetime.timezone.utc)
                return max(120,int((dt-now).total_seconds())+1)
            except (TypeError,ValueError,OverflowError):pass
    return 300
def paced_query(codes):
    try:return batch_query(codes)
    except urllib.error.HTTPError as e:
        if e.code!=429:raise
        delay=retry_after_seconds(e.headers.get("Retry-After") if e.headers else None)
        # Never retry sooner than the service asks. Long waits are deferred
        # to a later run instead of consuming the job or hammering the API.
        if delay>600:raise
        print("WIKIDATA_BACKOFF",delay,flush=True)
        time.sleep(delay)
        return batch_query(codes)
def load_previous(paths,bycode):
    out={}
    for path in paths:
        s=json.loads((path/"summary.json").read_text())
        if s["geo_response_sha256"]!=GEO_SHA or s["errors"]:raise ValueError("Invalid prior sample")
        for r in json.loads((path/"records.json").read_text()):
            i=r["code"]
            if i not in bycode or i in out or bycode[i]["name"]!=r["name"]:raise ValueError("Prior sample conflict")
            out[i]=r
    if len(out)!=240 or sum(bool(r.get("photo")) for r in out.values())!=226:raise ValueError("Wrong baseline")
    return out
def main():
    a=argparse.ArgumentParser()
    for x in ("pilot","expanded","output"):a.add_argument("--"+x,type=pathlib.Path,required=True)
    a.add_argument("--max-batches",type=int,default=30)
    a.add_argument("--resume",type=pathlib.Path)
    args=a.parse_args()
    if not 1<=args.max_batches<=150:raise ValueError("Bounded audit budget")
    args.output.mkdir(parents=True,exist_ok=True)
    data,sha=get(GEO)
    if sha!=GEO_SHA:raise ValueError("Official commune snapshot changed; requalification required")
    bycode=municipalities(data)
    if len(bycode)!=34746:raise ValueError("Wrong census")
    previous=load_previous([args.pilot,args.expanded],bycode)
    if args.resume:
        prior=json.loads((args.resume/"summary.json").read_text())
        rows=json.loads((args.resume/"records.json").read_text())
        if prior.get("geo_response_sha256")!=GEO_SHA or len(rows)!=prior["inventory_count"] or len({r["code"] for r in rows})!=len(rows):raise ValueError("Invalid checkpoint")
        saved={r["code"]:r for r in rows}
        if any(saved.get(code)!=r for code,r in previous.items()):raise ValueError("Prior sample changed")
        if any(code not in bycode or r["name"]!=bycode[code]["name"] for code,r in saved.items()):raise ValueError("Checkpoint identity mismatch")
        if sum(bool(r.get("photo")) for r in rows)!=226:raise ValueError("Prior photos changed")
        previous=saved
    remaining=sorted(set(bycode)-set(previous))
    results=dict(previous);errors=[];hashes=[]
    checkpoint=args.output/"records.json"
    def save():
        tmp=checkpoint.with_suffix(".tmp")
        tmp.write_text(json.dumps(list(results.values()),ensure_ascii=False,indent=2))
        tmp.replace(checkpoint)
        state={"inventory_count":len(results),"geo_response_sha256":GEO_SHA,"errors":errors,"checkpoint":True}
        p=args.output/"summary.json";tmp=p.with_suffix(".tmp");tmp.write_text(json.dumps(state));tmp.replace(p)
    save()
    for offset in range(0,min(len(remaining),160*args.max_batches),160):
        codes=remaining[offset:offset+160]
        try:
            rows,sha=paced_query(codes);hashes.append(sha)
            for code in codes:
                status,files=candidates(code,rows)
                results[code]=dict(bycode[code],status=status,candidate_files=files,photo=None,
                                   fallback="illustration_cimes",licence_check="required_before_display")
            save()
        except (OSError,ValueError,RuntimeError) as e:
            errors.append({"offset":offset,"error":str(e)[:250]});break
        time.sleep(15)
    report={"scope":"bounded national reference inventory cumulative","official_communes":len(bycode),"previous_sample_preserved":240,"previous_inventory_preserved":len(previous),"geo_response_sha256":GEO_SHA,
            "inventory_count":len(results),"not_yet_scanned":len(bycode)-len(results),
            "status_counts":dict(collections.Counter(r["status"] for r in results.values())),
            "new_references_only":sum(r["status"]=="p18_candidate" for r in results.values()),
            "previous_metadata_eligible":226,"visual_validation_count":0,"published":0,"wikidata_response_sha256":hashes,"errors":errors,
            "note":"P18 references only, not photo approval. Preserve existing selected photographs. Unresolved or unsuitable photos use existing CIMES illustration. No application changes."}
    (args.output/"summary.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print("COMMUNE_REFERENCE_INVENTORY",json.dumps(report,ensure_ascii=False),flush=True)
    if errors:raise SystemExit(2)
    if args.max_batches==150 and len(results)!=len(bycode):raise ValueError("Incomplete final inventory")
if __name__=="__main__":main()
