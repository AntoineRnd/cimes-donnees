"""Deterministic named Atlas neighbourhoods from complete IRIS walkable masks."""
import json,pathlib,collections,re
import h3
MIN,MAX=30,120
def build(records):
    groups=collections.defaultdict(list);out={};excluded={}
    for code in sorted(records):groups[code[:7]].append(code)
    def emit(members,key):
        cells=set().union(*(set(records[k]["cells"]) for k in members))
        if not cells or len(cells)>MAX:raise ValueError("invalid group "+key)
        largest=min(members,key=lambda k:(-len(records[k]["cells"]),k))
        name=re.sub(r"\s+\d+$","",records[largest]["name"]).strip()
        out[key]={"name":name,"iris":sorted(members),"cells":sorted(cells),"total":len(cells)}
    for g,ks in sorted(groups.items()):
        total=sum(len(records[k]["cells"]) for k in ks)
        if total<=MAX:
            emit(ks,"g:"+g);continue
        parts={}
        for k in ks:
            cells=set(records[k]["cells"])
            if len(cells)>MAX:excluded[k]="peripheral";continue
            parts[k]=([k],cells)
        # Revisit all small groups; a blocked fragment must not stop other mergers.
        while True:
            merged=False
            for k in sorted(parts,key=lambda k:(len(parts[k][1]),k)):
                members,cells=parts[k]
                if len(cells)>=MIN:continue
                adjacent=set().union(*(set(h3.grid_disk(c,1)) for c in cells))
                neighbors=[o for o,(_,cc) in parts.items() if o!=k and len(cc|cells)<=MAX and adjacent&cc]
                if not neighbors:continue
                o=min(neighbors,key=lambda o:(len(parts[o][1]),o))
                mm,cc=parts.pop(o);parts.pop(k)
                key=min(members+mm);parts[key]=(sorted(members+mm),cells|cc)
                merged=True;break
            if not merged:break
        for k,(members,cells) in sorted(parts.items()):
            # Small isolated groups are retained for audit rather than fabricated adjacency.
            if len(cells)<MIN:
                for m in members:excluded[m]="isolated-small"
                continue
            emit(members,"i:"+min(members))
    return out,excluded
def main():
    root=pathlib.Path("enrichi/atlas-iris");idx=json.loads((root/"index.json").read_text())
    records={}
    for t in idx["tiles"]:
        for k,r in json.loads((root/(t+".json")).read_text())["districts"].items():
            if k in records:assert records[k]==r
            assert r["total"]==len(set(r["cells"]))
            records[k]=r
    out,excluded=build(records)
    assigned=set();seen=set();tiles=collections.defaultdict(dict)
    for k,r in out.items():
        assert not assigned.intersection(r["iris"]);assigned.update(r["iris"])
        assert not seen.intersection(r["cells"]);seen.update(r["cells"])
        for t in {h3.cell_to_parent(c,5) for c in r["cells"]}:tiles[t][k]=r
    assert assigned.isdisjoint(excluded) and assigned|set(excluded)==set(records)
    dest=pathlib.Path("enrichi/atlas-quartiers");dest.mkdir(parents=True,exist_ok=True)
    for t,rr in sorted(tiles.items()):(dest/(t+".json")).write_text(json.dumps({"schema":1,"res":10,"districts":rr},ensure_ascii=False,separators=(",",":")),encoding="utf-8")
    (dest/"index.json").write_text(json.dumps({"schema":1,"res":10,"tileRes":5,"districts":len(out),"tiles":sorted(tiles),"excluded":dict(collections.Counter(excluded.values())),"completion":80,"minTarget":MIN,"max":MAX,"sources":idx["sources"]},ensure_ascii=False),encoding="utf-8")
    for city,prefix in [("Paris","751"),("Grenoble","38185"),("Quimper","29232")]:
        rr=[r for r in out.values() if r["iris"][0].startswith(prefix)]
        assert rr,city
        print(city,len(rr),"cartes",min(r["total"] for r in rr),max(r["total"] for r in rr),flush=True)
    print("TOTAL",len(out),"quartiers",len(excluded),"IRIS exclus",flush=True)
if __name__=="__main__":main()
