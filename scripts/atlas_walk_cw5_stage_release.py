"""Assemble immutable CW5 staged objects for an S3-compatible public host.
No network writes, no automatic certification, no credential handling.
Only packs sharing source, catalogue and boundary provenance may be combined.
"""
import argparse, hashlib, json, pathlib, re, shutil

def sha(path):
    with path.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def json_bytes(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()
def check_digest(value,n):
    if not isinstance(value,str) or not re.fullmatch(r"[a-f0-9]{%s}"%n,value):raise ValueError("Invalid provenance")
    return value
def check_pack(path,row):
    if not path.is_file() or path.stat().st_size!=row["bytes"] or sha(path)!=row["sha256"]:raise ValueError("Pack integrity mismatch")
    with path.open("rb") as f:
        head=f.read(row["header_bytes"])
        if hashlib.sha256(head).hexdigest()!=row["header_sha256"]:raise ValueError("Header integrity mismatch")
        if head[:4]!=b"CWP5" or int.from_bytes(head[4:8],"little")!=len(head)-8:raise ValueError("Invalid CWP5 header")
        h=json.loads(head[8:])
        if h["blocks"]!=row["blocks"]:raise ValueError("Block table mismatch")
        for b in sorted(row["blocks"].values(),key=lambda x:x["offset"]):
            f.seek(len(head)+b["offset"])
            if hashlib.sha256(f.read(b["bytes"])).hexdigest()!=b["sha256"]:raise ValueError("Compressed block integrity mismatch")
    return h
def stage(inventory,manifests,out):
    inv=json.loads(inventory.read_text())
    boundary=check_digest(inv["boundary_sha256"],64)
    rows={};provenance=None
    for manifest in manifests:
        m=json.loads(manifest.read_text())
        if m["schema"]!=5 or m["status"]!="staged-not-live":raise ValueError("Not a national staged manifest")
        p=(check_digest(m["source_sha256"],64),check_digest(m["catalogue_commit"],40),check_digest(m["boundary_sha256"],64))
        if p[2]!=boundary or provenance is not None and provenance!=p:raise ValueError("Mixed CW5 provenance")
        provenance=p
        for ident,row in m["packs"].items():
            if not re.fullmatch(r"s-?\d{1,4}_-?\d{1,4}",ident) or ident not in inv["packs"] or row["file"]!=ident+".cwp":raise ValueError("Invalid pack owner")
            f=manifest.parent/row["file"]
            h=check_pack(f,row)
            if h["id"]!=ident or h["bounds"]!=inv["packs"][ident]["bounds"] or row["bounds"]!=h["bounds"]:raise ValueError("Owner bounds mismatch")
            if ident in rows:
                if rows[ident][1]["sha256"]!=row["sha256"]:raise ValueError("Conflicting pack reproducibility")
                continue
            rows[ident]=(f,row)
    if not rows or provenance is None:raise ValueError("No packs")
    if out.exists():raise ValueError("Output must be a new directory")
    source,catalogue,boundary=provenance
    version=hashlib.sha256(json_bytes([source,catalogue,boundary,sorted((k,r["sha256"]) for k,(_,r) in rows.items())])).hexdigest()
    dest=out/"cw5"/version
    dest.mkdir(parents=True)
    index={"schema":5,"status":"staged-not-live","source_sha256":source,"catalogue_commit":catalogue,"boundary_sha256":boundary,"packs":{},"empty":[],"missing_inventory_count":len(set(inv["packs"])-set(rows))}
    for ident,(f,row) in sorted(rows.items()):
        shutil.copyfile(f,dest/(ident+".cwp"))
        sidecar={**row,"id":ident,"source_sha256":source,"catalogue_commit":catalogue}
        b=json_bytes(sidecar)
        (dest/(ident+".json")).write_bytes(b)
        index["packs"][ident]={k:row[k] for k in ("bytes","header_bytes","sha256","header_sha256")}
        index["packs"][ident].update(manifest_bytes=len(b),manifest_sha256=hashlib.sha256(b).hexdigest())
    # This staged root is deliberately rejected by the production client.
    # Neither a missing owner nor a pack outside the inventory is considered empty.
    root=json_bytes(index);(dest/"index.json").write_bytes(root)
    result={"version":version,"prefix":"cw5/"+version+"/","index_bytes":len(root),"index_sha256":hashlib.sha256(root).hexdigest(),"pack_count":len(rows),"missing_inventory_count":index["missing_inventory_count"],"object_count":2*len(rows)+1,"stored_bytes":sum(f.stat().st_size for f in dest.iterdir()),"status":"staged-not-live"}
    (out/"report.json").write_bytes(json_bytes(result))
    return result
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--inventory",required=True,type=pathlib.Path)
    p.add_argument("--manifest",required=True,type=pathlib.Path,nargs="+")
    p.add_argument("--out",required=True,type=pathlib.Path)
    a=p.parse_args()
    print(json.dumps(stage(a.inventory,a.manifest,a.out),indent=2))
if __name__=="__main__":main()
