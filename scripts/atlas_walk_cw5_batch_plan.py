"""Deterministic bounded lots for CW5 inventory; no upload or billing."""
import argparse, collections, json, pathlib, re

def plan(inv):
    if inv.get("schema")!=5 or inv.get("status")!="inventory-only" or not re.fullmatch(r"[a-f0-9]{64}",inv.get("boundary_sha256","")):
        raise ValueError("Invalid geographic inventory")
    packs=inv.get("packs")
    if not isinstance(packs,dict) or not packs or inv.get("pack_count")!=len(packs):
        raise ValueError("Invalid pack count")
    groups=collections.defaultdict(list)
    for ident,row in packs.items():
        if not re.fullmatch(r"s-?\d{1,4}_-?\d{1,4}",ident):
            raise ValueError("Invalid owner")
        y,x=map(int,ident[1:].split("_"))
        if ident!=f"s{y}_{x}" or not (-360<=y<360 and -720<=x<720) or row.get("bounds")!=[y/4,x/4,(y+1)/4,(x+1)/4]:
            raise ValueError("Noncanonical owner bounds")
        groups[y//4,x//4].append((y,x,ident))
    lots=[]
    for (y,x),rows in sorted(groups.items()):
        owners=[v[2] for v in sorted(rows)]
        assert 1<=len(owners)<=16
        lots.append({"id":f"lot_{y}_{x}","packs":owners})
    flat=[p for lot in lots for p in lot["packs"]]
    assert len(flat)==len(set(flat))==len(packs) and set(flat)==set(packs)
    return {"schema":5,"status":"plan-only","boundary_sha256":inv["boundary_sha256"],"pack_count":len(flat),"lot_count":len(lots),"lots":lots}

def selftest():
    owners={f"s{y}_{x}":{"bounds":[y/4,x/4,(y+1)/4,(x+1)/4]} for y in range(168,173) for x in range(-5,5)}
    inv={"schema":5,"status":"inventory-only","boundary_sha256":"a"*64,"pack_count":len(owners),"packs":owners}
    a=plan(inv)
    assert a["pack_count"]==50 and all(len(l["packs"])<=16 for l in a["lots"])
    assert plan({**inv,"packs":dict(reversed(list(owners.items())))})==a
    try:plan({**inv,"pack_count":51})
    except ValueError:pass
    else:raise AssertionError("Invalid inventory accepted")
    print("CW5 lot planner: canonical owners, negative longitude, exact coverage, deterministic order")

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--selftest",action="store_true")
    p.add_argument("--inventory",type=pathlib.Path)
    p.add_argument("--out",type=pathlib.Path)
    p.add_argument("--lot")
    a=p.parse_args()
    if a.selftest:selftest();return
    if not a.inventory:p.error("--inventory required")
    result=plan(json.loads(a.inventory.read_text()))
    if a.lot:
        matches=[l for l in result["lots"] if l["id"]==a.lot]
        if len(matches)!=1:p.error("Unknown lot")
        print(" ".join(matches[0]["packs"]))
    elif a.out:
        a.out.write_text(json.dumps(result,separators=(",",":"))+"\n")
        print(f'{result["pack_count"]} owners in {result["lot_count"]} lots')
    else:print(json.dumps(result,indent=2))
if __name__=="__main__":main()
