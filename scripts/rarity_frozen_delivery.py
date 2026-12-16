"""Lossless delivery of the approved frozen registry; no ranking recomputation."""
import argparse,collections,hashlib,json,pathlib
EXPECTED="6ac6fb55395d3ad23cd529bc448fe12dfcec8fdd34c1a7e431c67b8f45ab2db4"
VERSION="CIMES-rarete-2026-12-14-v1"
COUNTS={"classique":122109,"remarquable":56086,"exceptionnelle":3532}
LABELS=("classique","remarquable","exceptionnelle")
HOLDS="n6587030338 n9533534653 n4941773941 n1746677987 n5489056983 n4396777158 a395127034 w61995842".split()
def digest(o):return hashlib.sha256(json.dumps(o,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()
def shard(id):
    h=2166136261
    for ch in id:h=((h^ord(ch))*16777619)&0xffffffff
    return f"{h&255:02x}"
def write(path,o):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(o,sort_keys=True,separators=(",",":"),ensure_ascii=False),encoding="utf-8")
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--source",type=pathlib.Path,required=True)
    p.add_argument("--old",type=pathlib.Path,required=True)
    p.add_argument("--out",type=pathlib.Path,required=True)
    a=p.parse_args()
    raw=a.source.read_bytes()
    assert hashlib.sha256(raw).hexdigest()==EXPECTED,"Source is not the approved 14 December registry"
    new=json.loads(raw)
    assert collections.Counter(new.values())==COUNTS
    assert len(new)==181727 and all(new[k]=="remarquable" for k in HOLDS)
    old={}
    for f in sorted((a.old/"shards").glob("*.json")):
        d=json.loads(f.read_text())
        assert not set(old)&set(d)
        assert all(shard(k)==f.stem and type(v) is int and v in (0,1,2) for k,v in d.items())
        old.update(d)
    assert set(new)==set(old),"Catalogue mismatch; no activation allowed"
    aliases=json.loads((a.old/"aliases.json").read_text())
    assert all(v in new for v in aliases.values()) and not set(aliases)&set(new)
    groups={f"{i:02x}":{} for i in range(256)}
    for k,v in new.items():groups[shard(k)][k]=LABELS.index(v)
    manifest={"schema":1,"status":"frozen-registry-staged-not-app-activated","version":VERSION,"source_sha256":EXPECTED,"catalogue_commit":"f286448a96c1d44420cbfac1b6139e38d3b81b06","counts":COUNTS,"named_cards":len(new),"shards":{}}
    for key,group in groups.items():
        path=a.out/"shards"/(key+".json")
        write(path,group)
        manifest["shards"][key]={"count":len(group),"sha256":hashlib.sha256(path.read_bytes()).hexdigest()}
    replay={}
    for key in groups:
        d=json.loads((a.out/"shards"/(key+".json")).read_text())
        assert all(shard(k)==key for k in d)
        replay.update({k:LABELS[v] for k,v in d.items()})
    assert replay==new and digest(replay)==EXPECTED
    changes=collections.Counter(f"{LABELS[old[k]]}->{new[k]}" for k in new if LABELS[old[k]]!=new[k])
    manifest["changes"]=dict(changes)
    write(a.out/"manifest.json",manifest)
    print(json.dumps({"counts":COUNTS,"changed":sum(changes.values()),"changes":dict(changes),"roundtrip_sha256":digest(replay),"aliases_unchanged":len(aliases),"verified_ids":len(replay),"app_activated":False}),flush=True)
if __name__=="__main__":main()
