"""Bounded CW5 preprocessing. Qualification only: never publishes.
Keep complete highway ways and their original tagged nodes. No changes to the
walking eligibility filter, topology, owner grid, weights, or pack format.
"""
import argparse, hashlib, json, math, pathlib, re, subprocess, tempfile
import atlas_walk_partition as cw5

MAX_EXTRACTS=2  # deliberately bounded until national RAM measurements
def digest(path):
    with path.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def crop_bounds(keys):
    keys=sorted(set(keys))
    if not keys or len(keys)>16:raise ValueError("Invalid group")
    if max(y for y,x in keys)-min(y for y,x in keys)>3 or max(x for y,x in keys)-min(x for y,x in keys)>3:
        raise ValueError("Extract group exceeds one degree")
    s=min(cw5.bounds(k)[0] for k in keys);w=min(cw5.bounds(k)[1] for k in keys)
    n=max(cw5.bounds(k)[2] for k in keys);e=max(cw5.bounds(k)[3] for k in keys)
    dy=cw5.HALO/110540;dx=cw5.HALO/(111000*math.cos(math.radians(n+dy)))
    # Superset of the exact crop used by cw5.build, including its extra margin.
    return [w-dx-.021,s-dy-.021,e+dx+.021,n+dy+.021]
def filter_highways(source,dest):
    # No -R or -t: referenced nodes and their barrier/access tags must survive.
    subprocess.run(["osmium","tags-filter",str(source),"w/highway","-o",str(dest),"--overwrite"],check=True)
    subprocess.run(["osmium","check-refs",str(dest)],check=True)
def extract_groups(source,groups,output):
    if not 1<=len(groups)<=MAX_EXTRACTS:raise ValueError("Too many simultaneous extracts")
    output=output.resolve();output.mkdir(parents=True,exist_ok=True)
    extracts=[]
    for ident,keys in sorted(groups.items()):
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,60}",ident):raise ValueError("Invalid group name")
        extracts.append({"output":ident+".osm.pbf","bbox":crop_bounds(keys)})
    config=output/"extracts.json"
    config.write_text(json.dumps({"directory":str(output),"extracts":extracts}))
    subprocess.run(["osmium","extract","-c",str(config),"-s","complete_ways",str(source),"--overwrite"],check=True)
    result={}
    for ident in groups:
        dest=output/(ident+".osm.pbf")
        subprocess.run(["osmium","check-refs",str(dest)],check=True)
        result[ident]=dest
    return result
def prepare(source,expected,groups,output):
    if not re.fullmatch(r"[a-f0-9]{64}",expected) or digest(source)!=expected:raise ValueError("Source digest mismatch")
    output.mkdir(parents=True,exist_ok=True)
    filtered=output/"highways.osm.pbf"
    filter_highways(source,filtered)
    result=extract_groups(filtered,groups,output/"extracts")
    report={"schema":5,"status":"preprocessed-not-certified","source_sha256":expected,"source_bytes":source.stat().st_size,"filtered_bytes":filtered.stat().st_size,
            "extracts":{k:{"file":str(p.relative_to(output)),"sha256":digest(p),"bytes":p.stat().st_size,"packs":[cw5.name(v) for v in sorted(groups[k])],"bbox":crop_bounds(groups[k])} for k,p in result.items()}}
    (output/"preprocess.json").write_text(json.dumps(report,indent=2))
    print(json.dumps(report,indent=2),flush=True)
    return result
def parse_group(value):
    name,sep,raw=value.partition("=")
    if not sep or not re.fullmatch(r"[a-zA-Z0-9_-]{1,60}",name):raise ValueError("Invalid group")
    keys=[]
    for v in raw.split(","):
        if not re.fullmatch(r"s-?\d{1,4}_-?\d{1,4}",v):raise ValueError("Invalid pack ID")
        k=tuple(map(int,v[1:].split("_")))
        if cw5.name(k)!=v or not (-360<=k[0]<360 and -720<=k[1]<720):raise ValueError("Invalid owner")
        keys.append(k)
    if len(set(keys))!=len(keys):raise ValueError("Duplicate owners")
    crop_bounds(keys)
    return name,keys
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--source",type=pathlib.Path,required=True)
    p.add_argument("--source-sha256",required=True)
    p.add_argument("--group",action="append",required=True)
    p.add_argument("--out",type=pathlib.Path,required=True)
    a=p.parse_args()
    pairs=[parse_group(g) for g in a.group]
    groups=dict(pairs)
    if len(groups)!=len(pairs) or len(groups)>MAX_EXTRACTS:raise ValueError("Duplicate/too many groups")
    owners=[v for keys in groups.values() for v in keys]
    if len(owners)!=len(set(owners)):raise ValueError("Overlapping owner groups")
    prepare(a.source,a.source_sha256,groups,a.out)
if __name__=="__main__":main()
