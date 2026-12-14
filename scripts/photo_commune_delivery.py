"""Build compact, complete reference shards for the existing Atlas photo resolver.
This is a test-branch delivery, not approval of any unverified photograph.
Existing on-device selections always take priority in the application.
"""
import argparse,collections,hashlib,json,pathlib,re,unicodedata
RELEASE="commune-p18-49309514508"
GEO_SHA="e4908650fa93b6ed7f3556e5733412438292e952cef1f79c348fba034db6b4d0"
CODE=re.compile(r"^(?:[0-9]{5}|2[AB][0-9]{3})$")
COUNTS={"metadata_eligible":226,"ambiguous_identity":1330,"no_eligible_licence_or_metadata":4,"p18_candidate":32662,"no_p18":524}
BAD=re.compile(r"\b(?:blason|blasonnement|armoiries|coat of arms|wappen|location map|locator map|carte de localisation|carte geographique|carte topographique|carte administrative|carte routiere|logo|flag|drapeau|plan cadastral|map of)\b")
def key_ok(s):
    if not isinstance(s,str) or not 1<=len(s)<=240 or re.search(r"[\x00-\x1f|/\\]",s) or not re.search(r"\.(?:jpe?g|png|webp)$",s,re.I):return False
    plain="".join(c for c in unicodedata.normalize("NFKD",s.lower().replace("_"," ")) if not unicodedata.combining(c))
    plain=re.sub(r"[^a-z0-9]+"," ",plain)
    return not BAD.search(plain)
def references(row):
    if row["status"] not in {"metadata_eligible","p18_candidate"}:return []
    selected=(row.get("photo") or {}).get("file_key")
    keys=([selected] if selected else [])+row.get("candidate_files",[])
    out=[]
    for s in keys:
        if key_ok(s):
            s=s.replace("_"," ").strip()
            if s not in out:out.append(s)
    return out[:3]
def write(path,data):
    payload=(json.dumps(data,ensure_ascii=False,sort_keys=True,separators=(",",":"))+"\n").encode()
    path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(payload)
    return hashlib.sha256(payload).hexdigest()
def main():
    a=argparse.ArgumentParser()
    a.add_argument("--inventory",type=pathlib.Path,required=True);a.add_argument("--output",type=pathlib.Path,required=True);args=a.parse_args()
    s=json.loads((args.inventory/"summary.json").read_text())
    rows=json.loads((args.inventory/"records.json").read_text())
    if s.get("geo_response_sha256")!=GEO_SHA or s.get("not_yet_scanned")!=0 or s.get("errors") or s.get("inventory_count")!=34746 or s.get("status_counts")!=COUNTS:raise ValueError("Unqualified inventory")
    if len(rows)!=34746 or len({r["code"] for r in rows})!=34746 or dict(collections.Counter(r["status"] for r in rows))!=COUNTS:raise ValueError("Invalid source records")
    shards=collections.defaultdict(dict);filtered=0;with_ref=0
    for r in rows:
        code=r["code"]
        if not CODE.fullmatch(code) or code.startswith(("97","98","99")):raise ValueError("Invalid metropolitan code")
        if not isinstance(r["name"],str) or not r["name"]:raise ValueError("Missing official name")
        keys=references(r)
        with_ref+=bool(keys)
        if r["status"] in {"metadata_eligible","p18_candidate"} and not keys:filtered+=1
        shards[code[:2]][code]=keys
    index={}
    for dep,photos in sorted(shards.items()):
        index[dep]={"count":len(photos),"sha256":write(args.output/(dep+".json"),{"schema":1,"release":RELEASE,"department":dep,"photos":photos})}
    report={"schema":1,"release":RELEASE,"source_run":49309514508,"official_communes":34746,"reference_communes":with_ref,"illustration_communes":34746-with_ref,
            "filtered_reference_communes":filtered,"prior_metadata_eligible":226,"source_geo_sha256":GEO_SHA,"shards":index,
            "license_gate":"existing Commons verification before display","visual_validation_count":0,"status":"test-branch-references"}
    write(args.output/"manifest.json",report)
    print("COMMUNE_PHOTO_DELIVERY",json.dumps({k:v for k,v in report.items() if k!="shards"}),flush=True)
if __name__=="__main__":main()
