#!/usr/bin/env python3
"""Atomic catalogue publication: freeze all previous rarities, score new named IDs nationally.
Run before staging an enriched extraction. Historical IDs remain in the registry.
"""
import argparse, collections, hashlib, json, pathlib, subprocess, sys, tempfile
ROOT=pathlib.Path("enrichi")
LEVELS={"classique":0,"remarquable":1,"exceptionnelle":2}
def write(p,x):
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(",",":")),encoding="utf-8")
def shard(s):
    h=2166136261
    for c in s:
        assert ord(c)<128,s
        h=((h^ord(c))*16777619)&0xffffffff
    return f"{h&255:02x}"
def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--check-only",action="store_true")
    args=parser.parse_args()
    base=ROOT/"rarete"
    old=json.loads((base/"rarete-par-lieu-corrigee.json").read_text())
    assert old and all(v in LEVELS for v in old.values())
    regions=sorted(p for p in ROOT.iterdir() if (p/"lieux/index.json").exists())
    assert len(regions)==22,"Incomplete national catalogue"
    places={}; digest=hashlib.sha256()
    for r in regions:
        index=json.loads((r/"lieux/index.json").read_text())
        paths=sorted(p for p in (r/"lieux").glob("*.json") if p.name!="index.json")
        assert paths,r.name
        # The index and all actual tile bytes identify the exact catalogue.
        for p in [r/"lieux/index.json",*paths]:
            raw=p.read_bytes()
            digest.update(str(p).encode()+b"\x00"+hashlib.sha256(raw).digest())
            if p.name=="index.json":continue
            for e in json.loads(raw)["elements"]:
                ident=e["id"];shard(ident)
                if ident not in places:places[ident]={**e,"reg":r.name}
    named=[e for e in places.values() if not e.get("unnamed") and (e.get("n") or "").strip()]
    with tempfile.TemporaryDirectory() as tmp:
        tmp=pathlib.Path(tmp)
        write(tmp/"catalogue-national.json",named)
        subprocess.run([sys.executable,str(pathlib.Path(__file__).with_name("rarete_finale.py").resolve()),"corrige"],cwd=tmp,check=True)
        proposed=json.loads((tmp/"rarete-par-lieu-corrigee.json").read_text())
    assert set(proposed)=={e["id"] for e in named}
    registry=dict(old)
    for ident in sorted(places):
        registry.setdefault(ident,proposed.get(ident,"classique"))
    assert set(places)<=set(registry) and all(registry[k]==v for k,v in old.items())
    groups=collections.defaultdict(dict)
    for ident,level in registry.items():groups[shard(ident)][ident]=LEVELS[level]
    assert len(groups)==256 and all(groups.values())
    restored={ident:list(LEVELS)[code] for key,group in groups.items() for ident,code in group.items() if shard(ident)==key}
    assert restored==registry
    counts=collections.Counter(registry[k] for k in places)
    report={"schema":1,"catalogue_sha256":digest.hexdigest(),"active":len(places),"named":len(named),"registered":len(registry),"new_ids":len(set(registry)-set(old)),"active_counts":dict(counts),"registry_counts":dict(collections.Counter(registry.values())),"previous_assignments_preserved":len(old),"shards":256}
    print(json.dumps(report,ensure_ascii=False),flush=True)
    if args.check_only:return
    write(base/"rarete-par-lieu-corrigee.json",registry)
    for key,group in groups.items():write(base/"shards"/(key+".json"),group)
    write(base/"publication.json",report)
    # Verify the exact on-disk files before the extraction is committed.
    actual={}
    for p in (base/"shards").glob("*.json"):
        for ident,code in json.loads(p.read_text()).items():
            assert shard(ident)==p.stem and ident not in actual
            actual[ident]=list(LEVELS)[code]
    assert actual==registry
if __name__=="__main__":main()
