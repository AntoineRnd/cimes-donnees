"""Lossless rarity sharding; absence is unknown, never implicitly classic."""
import json,pathlib,collections
root=pathlib.Path("enrichi/rarete")
src=json.loads((root/"rarete-par-lieu-corrigee.json").read_text())
assert len(src)==181741
counts=collections.Counter(src.values())
assert counts=={"classique":140220,"remarquable":36348,"exceptionnelle":5173},counts
def shard(s):
    h=2166136261
    for c in s:
        assert ord(c)<128
        h=((h^ord(c))*16777619)&0xffffffff
    return f"{h&255:02x}"
codes={"classique":0,"remarquable":1,"exceptionnelle":2}
groups=collections.defaultdict(dict)
for k,v in src.items():groups[shard(k)][k]=codes[v]
out=root/"shards";out.mkdir(exist_ok=True)
for k,g in sorted(groups.items()):
    (out/(k+".json")).write_text(json.dumps(g,separators=(",",":"),sort_keys=True),encoding="utf-8")
restored={}
for p in out.glob("*.json"):
    g=json.loads(p.read_text())
    for k,v in g.items():
        assert shard(k)==p.stem and k not in restored
        restored[k]=list(codes)[v]
assert restored==src
sizes=[p.stat().st_size for p in out.glob("*.json")]
print("Lossless",len(restored),"IDs",len(sizes),"shards; bytes total",sum(sizes),"max",max(sizes))
