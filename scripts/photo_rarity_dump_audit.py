"""Read the official wb_items_per_site SQL dump offline, not the live API.
Collect sitelinks for the pinned catalogue in one sequential scan.
Never treat an absent QID as a verified zero. No release or tier change here.
"""
import argparse,collections,gzip,hashlib,json,pathlib,re
from photo_priority_audit import catalogue,canonicalize,load_registry,digest
from photo_rarity_diagnostic import CANDIDATE,EXCLUDED,wiki_sites

PREVIEW="0a851fd4510d82c1e8efea61bf031d9a1d97df5abfde7f16dfa7331f18a532d8"
PREFIX=b"INSERT INTO \x60wb_items_per_site\x60 VALUES "
# SQL quoted values may contain escaped quotes, commas, parentheses and
# multibyte page names. Binary values may also be rendered as hexadecimal.
VALUE=rb"(?:'(?:[^'\\]+|\\.)*'|0x[0-9A-Fa-f]+)"
ROW=re.compile(rb"\((\d+),(\d+),("+VALUE+rb"),"+VALUE+rb"\)")
FIELDS=(b"ips_row_id",b"ips_item_id",b"ips_site_id",b"ips_site_page")
def parse_insert(line):
    if not line.startswith(PREFIX):raise ValueError("unexpected insert prefix")
    pos=len(PREFIX);n=len(line)
    while True:
        m=ROW.match(line,pos)
        if not m:raise ValueError("unparsed SQL tuple at byte "+str(pos))
        yield int(m[2]),m[3]
        pos=m.end()
        if line[pos:pos+1]==b",":
            pos+=1
        elif line[pos:pos+1]==b";" and not line[pos+1:].strip():
            return
        else:raise ValueError("unparsed SQL separator at byte "+str(pos))

def decode_site(value):
    if value.startswith(b"0x"):value=bytes.fromhex(value[2:].decode("ascii"))
    else:value=value[1:-1]
    if not re.fullmatch(rb"[a-zA-Z0-9_-]+",value):raise ValueError("invalid site identifier")
    return value.decode("ascii")

def scan(lines,targets,progress=False):
    found=collections.defaultdict(set);schema=[];rows=0;in_schema=False;footer=False;inserts=0
    for line in lines:
        if line.startswith(b"CREATE TABLE \x60wb_items_per_site\x60"):
            in_schema=True
        elif in_schema:
            field=re.match(rb"\s+\x60([^\x60]+)\x60\s",line)
            if field:schema.append(field[1])
            if line.startswith(b")"):in_schema=False
        if line.startswith(PREFIX):
            if tuple(schema)!=FIELDS:raise ValueError("Unexpected SQL table schema: "+str(schema))
            inserts+=1
            for number,site in parse_insert(line):
                rows+=1
                if number in targets:found[number].add(decode_site(site))
            if progress and inserts%500==0:print("DUMP_PROGRESS",rows,len(found),"/",len(targets),flush=True)
        elif line.startswith(b"INSERT INTO "):raise ValueError("Unexpected table in SQL dump")
        if line.startswith(b"-- Dump completed on"):footer=True
    if tuple(schema)!=FIELDS or not inserts or not footer:raise ValueError("Incomplete SQL dump or schema")
    return found,rows

def checksum_entry(manifest):
    matches=[]
    for line in manifest.splitlines():
        m=re.fullmatch(r"([0-9a-fA-F]{32})\s+\*?(wikidatawiki-(\d{8})-wb_items_per_site\.sql\.gz)",line.strip())
        if m:matches.append((m[1].lower(),m[2],m[3]))
    if len(matches)!=1:raise ValueError("Cannot identify unique dated checksum")
    return matches[0]

def check_file(path,expected):
    md5=hashlib.md5(usedforsecurity=False);sha=hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(8*1024*1024),b""):
            md5.update(chunk);sha.update(chunk)
    if md5.hexdigest()!=expected:raise ValueError("Official dump checksum mismatch")
    return sha.hexdigest()

def main():
    a=argparse.ArgumentParser()
    for arg in ("atlas-root","direct","checkpoint","dump","manifest","output"):a.add_argument("--"+arg,type=pathlib.Path,required=True)
    args=a.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    def read(p):return json.loads(p.read_text())
    prior=read(args.checkpoint/"summary.json")
    if prior["preview_digest"]!=PREVIEW:raise ValueError("Wrong audit checkpoint")
    tasks=read(args.checkpoint/"tasks.json")
    task_qids={r["qid"] for r in tasks}
    if len(task_qids)!=prior["requested_qids"]:raise ValueError("Wrong checkpoint scope")
    levels,aliases,overrides,_=load_registry(args.atlas_root)
    raw,regions,conflicts=catalogue(args.atlas_root/"enrichi")
    if conflicts:raise ValueError("Catalogue conflicts")
    reject={r["id"] for r in read(args.direct/"rejected.json")}
    if len(reject)!=91:raise ValueError("Wrong identity audit")
    qids={p.get("wd") for i,p,_,_ in canonicalize(raw,regions,aliases,overrides,True) if i in levels and i not in reject}
    qids={q for q in qids if isinstance(q,str) and re.fullmatch(r"Q\d+",q)}
    if not task_qids<=qids:raise ValueError("Missing linked catalogue QIDs")
    expected,filename,date=checksum_entry(args.manifest.read_text())
    if date!="20261201":raise ValueError("Unexpected dump snapshot date "+date)
    if args.dump.stat().st_size!=1925026161:raise ValueError("Unexpected compressed archive size")
    sha=check_file(args.dump,expected)
    print("DUMP_VERIFIED",filename,sha,len(qids),flush=True)
    with gzip.open(args.dump,"rb") as f:
        found,rows=scan(f,{int(q[1:]) for q in qids},True)
    evidence={"Q"+str(k):sorted(wiki_sites({"sitelinks":{s:{} for s in sites}})) for k,sites in found.items()}
    missing=sorted(qids-set(evidence))
    task_missing=sorted(task_qids-set(evidence))
    prior_exceptional_qids={r["qid"] for r in tasks if set(r["reasons"])-{"remarkable_category_boundary"}}
    def record(r):
        sites=evidence.get(r["qid"])
        return {**r,"verified":sites is not None,"actual_wikipedia_count":len(sites) if sites is not None else None,"actual_filtered_count":len(set(sites)-EXCLUDED) if sites is not None else None,"excluded_editions":sorted(set(sites)&EXCLUDED) if sites is not None else None,"frwiki":"frwiki" in sites if sites is not None else None}
    report={"candidate_digest":CANDIDATE,"preview_digest":PREVIEW,"source_type":"official_wikimedia_sql_snapshot","source_date":date,"source_file":filename,"source_md5":expected,"source_sha256":sha,"source_bytes":args.dump.stat().st_size,"source_rows":rows,"catalogue_qids":len(qids),"resolved_catalogue_qids":len(evidence),"requested_qids":len(task_qids),"resolved_qids":len(task_qids&set(evidence)),"pending_qids":len(task_missing),"exceptional_priority_qids":len(prior_exceptional_qids),"exceptional_priority_resolved":len(prior_exceptional_qids&set(evidence)),"witnesses":[record(r) for r in tasks if "witness" in r["reasons"]],"complete":not task_missing,"publication":False,"freeze_ready":False,"limitations":["Snapshot dated 2026-12-01, archive published 2026-12-04; not live API.","A QID absent from the sitelink table may be missing, redirected, or have no sitelinks. It is not marked verified.","All linked named catalogue QIDs scanned in one pass; no API calls. Same Wikipedia site filter as the existing diagnostic.","No automatic tier assignment or freeze. Replay and review changed tiers and missing decision-relevant QIDs."]}
    for name,obj in (("summary",report),("sitelink-evidence",evidence),("missing-catalogue-qids",missing),("pending-qids",task_missing),("verified-promotions",[record(r) for r in tasks if "new_exceptional" in r["reasons"]]),("tasks",tasks)):
        (args.output/(name+".json")).write_text(json.dumps(obj,ensure_ascii=False,indent=2 if name=="summary" else None))
    print("DUMP_AUDIT",json.dumps(report,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
