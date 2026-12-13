#!/usr/bin/env python3
"""Finalize a review-only delivery package from the already validated audit artifact.
No network I/O, OSM, new geometry scan, retirement or production activation."""
import argparse, collections, csv, hashlib, json, pathlib, re, shutil

TIERS=("classique","remarquable","exceptionnelle")
EXPECTED_RARITY="6f7f427f1923f7cfacfb1033d66156622956fe9d5682810e01074db09adea039"
EXPECTED_RELEASE="457a5654e8533aee7510bd0f8fce360148e15bf8457c72b704a3c29dfb75d6a5"
def read(path):return json.loads(path.read_text(encoding="utf-8"))
def digest(o):return hashlib.sha256(json.dumps(o,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()
def write(path,o):path.write_text(json.dumps(o,ensure_ascii=False,separators=(",",":"))+"\n",encoding="utf-8")
def shard(id):
    assert re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9:_-]{0,127}",id),id
    h=2166136261
    for ch in id:h=((h^ord(ch))*16777619)&0xffffffff
    return f"{h&255:02x}"
def duplicate_class(p):
    same_qid=bool(p["wd_a"] and p["wd_a"]==p["wd_b"])
    different_qid=bool(p["wd_a"] and p["wd_b"] and p["wd_a"]!=p["wd_b"])
    if same_qid and p["metres"]<=150:return "shared-qid-near-review"
    if different_qid:return "different-qid-do-not-merge"
    if same_qid:return "shared-qid-distant-review"
    if p["kind_a"]!=p["kind_b"]:return "near-name-different-kind-review"
    return "near-name-same-kind-review"
def main():
    ap=argparse.ArgumentParser();ap.add_argument("--audit",type=pathlib.Path,required=True);ap.add_argument("--old-rarity",type=pathlib.Path,required=True);ap.add_argument("--out",type=pathlib.Path,required=True);a=ap.parse_args()
    assert not a.out.resolve().is_relative_to(a.audit.resolve())
    a.out.mkdir(parents=True,exist_ok=True)
    m=read(a.audit/"candidate-rarity.json");old=read(a.old_rarity)
    assert digest(m)==EXPECTED_RARITY and len(m)==181741
    assert all(v in TIERS for v in m.values()) and all(v in TIERS for v in old.values())
    package=a.out/"delivery-candidate";shutil.copytree(a.audit/"delivery-candidate",package)
    manifest=read(package/"manifest.json")
    assert manifest["release"]==EXPECTED_RELEASE and manifest["rarity_sha256"]==EXPECTED_RARITY and not manifest["activation_allowed"]
    # Generate the same FNV-1a / 256-shard format the existing iPhone loader uses.
    rd=package/"rarity";rd.mkdir()
    buckets=collections.defaultdict(dict)
    for k,v in m.items():buckets[shard(k)][k]=TIERS.index(v)
    assert len(buckets)==256
    shard_meta={};combined={}
    for key,items in sorted(buckets.items()):
        path=rd/(key+".json");write(path,items);actual=read(path)
        assert all(shard(k)==key and k not in combined for k in actual)
        combined.update(actual)
        shard_meta[key]={"count":len(actual),"sha256":digest(actual),"bytes":path.stat().st_size}
    assert {k:TIERS[v] for k,v in combined.items()}==m
    assigned=set()
    for prefix,meta in manifest["territory_shards"].items():
        data=read(package/"territories"/(prefix+".json"))
        assert digest(data)==meta["sha256"] and data["release"]==EXPECTED_RELEASE
        for row in data["territories"].values():
            assert row["counts"]==list(map(len,row["ids"]))
            for tier,ids in enumerate(row["ids"]):
                for ident in ids:
                    assert ident not in assigned and combined[ident]==tier
                    assigned.add(ident)
    assert len(assigned)==176663
    legacy=read(package/"legacy-retention.json")
    assert len(legacy)==128 and not set(legacy)&set(m)
    # This supplement is historical reference only, never a new earned rarity.
    legacy_rows=[{"id":k,"old_published_rarity":old.get(k),"candidate_count":len(v["candidates"]),"status":"retain-no-active-alias","name":v["place"].get("n")} for k,v in sorted(legacy.items())]
    write(package/"legacy-rarity-reference.json",legacy_rows)
    common=set(old)&set(m)
    downgrades=[{"id":k,"old":old[k],"candidate":m[k]} for k in sorted(common) if TIERS.index(m[k])<TIERS.index(old[k])]
    write(a.out/"published-rarity-regressions.json",downgrades)
    pairs=read(a.audit/"duplicate-review.json")["pairs"]
    rows=[{**p,"review":duplicate_class(p),"rarity_disagrees":p["rarity_a"]!=p["rarity_b"],"decision":"keep-distinct-pending-evidence"} for p in pairs]
    rows.sort(key=lambda p:(not p["rarity_disagrees"],p["review"],p["metres"],p["a"],p["b"]))
    write(a.out/"duplicate-decision-register.json",rows)
    with (a.out/"duplicate-decision-register.csv").open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader()
        for row in rows:w.writerow({**row,"reasons":";".join(row["reasons"])})
    boundary=read(a.audit/"territory-boundary-review.json")
    mismatch=read(a.audit/"territory-assignment-mismatches.json")
    unresolved=read(a.audit/"territory-index-candidate.json")["unresolved_ids"]
    withheld={r["id"] for r in mismatch if r["resolution"]=="withheld-ambiguous"}
    assert set(unresolved)=={r["id"] for r in boundary["remaining"]}|withheld
    assert set(unresolved).isdisjoint(assigned)
    write(package/"unassigned-territory-ids.json",sorted(unresolved))
    manifest["rarity_shards"]=shard_meta
    manifest["unassigned_sha256"]=digest(sorted(unresolved))
    manifest["legacy_rarity_reference_sha256"]=digest(legacy_rows)
    manifest["activation_allowed"]=False
    write(package/"manifest.json",manifest)
    report={"status":"staging-not-live","release":EXPECTED_RELEASE,"rarity_shards":len(shard_meta),"largest_rarity_shard_bytes":max(x["bytes"] for x in shard_meta.values()),"territory_rarity_exact_parity":len(assigned),"old_rarity_overlap":len(common),"published_rarity_downgrades":len(downgrades),"old_rarity_ids_absent_from_candidate":len(set(old)-set(m)),"legacy_reference_rarities":dict(collections.Counter(r["old_published_rarity"] or "not-in-old-mapping" for r in legacy_rows)),"duplicates_by_evidence":dict(collections.Counter(r["review"] for r in rows)),"rarity_disagreements_by_evidence":dict(collections.Counter(r["review"] for r in rows if r["rarity_disagrees"])),"duplicate_review_examples":rows[:6],"unassigned":len(unresolved),"active_aliases":0,"activation_allowed":False}
    write(a.out/"report.json",report)
    print(json.dumps(report,ensure_ascii=False))
if __name__=="__main__":main()
