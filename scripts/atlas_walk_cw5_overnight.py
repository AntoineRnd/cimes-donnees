"""Bounded overnight CW5 staging; no publication or credentials.
Each worker qualifies optimized real-data pack bytes before staging its own
disjoint canonical lots. Every completed owner is independently checked.
"""
import argparse, json, pathlib, shutil, subprocess, time
import atlas_walk_cw5_metropole as metro
import atlas_walk_cw5_batch_plan as planner
import atlas_walk_cw5_fast_stage as fast
import atlas_walk_cw5_stage_release as release
import atlas_walk_national as catalogue
import atlas_walk_partition as cw5

SOURCE_SHA="bafdc4bc0c4fe7e33a9bc80ac8e55bdc075d84a3ae45624fbaae08da12ffd05a"
BOUNDARY_SHA="a3f170b6c2dd8918ea0c0e34f5a8fda2b774ad4001fcb1b448d85ec9dd6f991b"
CATALOGUE_SHA="c5fe684ba97e2607b8fba6da49b236f182834879"
PILOTS=(("s195_8","s195_9"),("s180_22","s178_-5"))
# Limit simultaneous jobs, retained bytes, and per-wave time; never buy capacity.
WAVE_SECONDS=45*60
WAVE_BYTES=500_000_000
MIN_FREE=6_000_000_000

def write(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value,ensure_ascii=False,indent=2)+"\n")
    tmp.replace(path)

def verify(manifest,inv,ident):
    row=manifest["packs"][ident]
    assert set(manifest["packs"])=={ident}
    assert (manifest["source_sha256"],manifest["catalogue_commit"],manifest["boundary_sha256"],manifest["status"])==(SOURCE_SHA,CATALOGUE_SHA,BOUNDARY_SHA,"staged-not-live")
    assert row["file"]==ident+".cwp" and row["bounds"]==inv["packs"][ident]["bounds"]
    return row

def check_owner(path,manifest,inv,ident):
    row=verify(manifest,inv,ident)
    head=release.check_pack(path/row["file"],row)
    assert head["id"]==ident and head["bounds"]==row["bounds"]
    return row

def check_disk(root):
    if shutil.disk_usage(root).free<MIN_FREE:
        raise RuntimeError("Insufficient free disk; stop staging without publication")

def prepare(a,inv,plan):
    root=a.work;root.mkdir(parents=True,exist_ok=True)
    assert fast.digest(a.source)==SOURCE_SHA
    cw5.selftest()
    check_disk(root)
    filtered=root/"highways.pbf"
    fast.filter_highways(a.source,filtered)
    write(root/"inventory.json",inv);write(root/"lots.json",plan)
    report={"status":"running","worker":a.worker,"source_sha256":SOURCE_SHA,"boundary_sha256":BOUNDARY_SHA,"catalogue_commit":CATALOGUE_SHA,"filtered_bytes":filtered.stat().st_size,"comparisons":{}}
    write(root/"parity.json",report)
    for ident in PILOTS[a.worker]:
        key=metro.parse_id(ident)
        crop=fast.extract_groups(filtered,{"pilot":[key]},root/"pilot_extract")["pilot"]
        direct=root/"direct"/ident;optimized=root/"optimized"/ident
        t=time.monotonic()
        old=metro.stage(a.source,SOURCE_SHA,[key],direct,inv,CATALOGUE_SHA)
        direct_seconds=round(time.monotonic()-t,2)
        t=time.monotonic()
        new=metro.stage(crop,SOURCE_SHA,[key],optimized,inv,CATALOGUE_SHA)
        x=check_owner(direct,old,inv,ident);y=check_owner(optimized,new,inv,ident)
        report["comparisons"][ident]={"identical":x["sha256"]==y["sha256"],"direct_sha":x["sha256"],"optimized_sha":y["sha256"],"bytes":y["bytes"],"direct_seconds":direct_seconds,"optimized_seconds":round(time.monotonic()-t,2)}
        write(root/"parity.json",report)
        if x["sha256"]!=y["sha256"]:
            report["status"]="failed";write(root/"parity.json",report)
            raise RuntimeError("Real pack parity mismatch: "+ident)
        shutil.rmtree(direct);shutil.rmtree(optimized);shutil.rmtree(crop.parent)
    report["status"]="pass";write(root/"parity.json",report)
    write(root/"state.json",{"status":"staged-not-live","worker":a.worker,"assigned_lots":[l["id"] for l in plan["lots"][a.worker::2]],"completed":{},"blocked":{},"waves":[]})

def wave(a,inv,plan):
    root=a.work
    parity=json.loads((root/"parity.json").read_text())
    assert parity["status"]=="pass" and parity["worker"]==a.worker
    state=json.loads((root/"state.json").read_text())
    assert state["worker"]==a.worker
    out=root/("wave-"+str(a.wave));out.mkdir(exist_ok=False)
    lots=plan["lots"][a.worker::2]
    assigned={p for l in lots for p in l["packs"]}
    assert set(state["completed"])|set(state["blocked"])<=assigned
    assert not(set(state["completed"])&set(state["blocked"]))
    deadline=time.monotonic()+WAVE_SECONDS
    written=0;count=0;stop="assigned-owners-processed"
    def checkpoint():
        done=set(state["completed"])
        state["completed_lots"]=[l["id"] for l in lots if set(l["packs"])<=done]
        state["partial_or_blocked_lots"]=[l["id"] for l in lots if set(l["packs"])& (done|set(state["blocked"])) and l["id"] not in state["completed_lots"]]
        state["assigned_pack_count"]=len(assigned)
        state["completed_pack_count"]=len(done)
        state["stored_pack_bytes"]=sum(v["bytes"] for v in state["completed"].values())
        write(root/"state.json",state);write(out/"checkpoint.json",state)
    try:
        for lot in lots:
            pending=[p for p in lot["packs"] if p not in state["completed"] and p not in state["blocked"]]
            if not pending:continue
            if time.monotonic()>=deadline or written>=WAVE_BYTES:
                stop="wave-budget";break
            check_disk(root)
            # One full degree extract at a time; each owner is then rebuilt separately.
            crops=root/"lot_extract"
            if crops.exists():shutil.rmtree(crops)
            crop=fast.extract_groups(root/"highways.pbf",{"lot":[metro.parse_id(p) for p in lot["packs"]]},crops)["lot"]
            for ident in pending:
                if time.monotonic()>=deadline or written>=WAVE_BYTES:
                    stop="wave-budget";break
                check_disk(root)
                temp=out/(".building-"+ident)
                target=out/"owners"/ident
                try:
                    manifest=metro.stage(crop,SOURCE_SHA,[metro.parse_id(ident)],temp,inv,CATALOGUE_SHA)
                    row=check_owner(temp,manifest,inv,ident)
                    target.parent.mkdir(exist_ok=True)
                    temp.rename(target)
                    state["completed"][ident]={"lot":lot["id"],"sha256":row["sha256"],"bytes":row["bytes"],"wave":a.wave}
                    count+=1;written+=row["bytes"]
                except ValueError as exc:
                    # Sparse coastal/ocean packs are NOT classified as empty or complete.
                    if str(exc)!="Insufficient network":raise
                    state["blocked"][ident]={"lot":lot["id"],"reason":str(exc)}
                finally:
                    if temp.exists():shutil.rmtree(temp)
                checkpoint()
            shutil.rmtree(crops)
            if stop=="wave-budget":break
    except Exception:
        stop="failed";raise
    finally:
        state["waves"].append({"wave":a.wave,"new_packs":count,"new_pack_bytes":written,"stop":stop})
        checkpoint()
        print(json.dumps({k:state[k] for k in ("worker","completed_pack_count","assigned_pack_count","completed_lots","stored_pack_bytes","waves")},indent=2),flush=True)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--phase",choices=["prepare","wave"],required=True)
    p.add_argument("--worker",type=int,choices=[0,1],required=True)
    p.add_argument("--wave",type=int,choices=[1,2,3,4])
    p.add_argument("--work",type=pathlib.Path,required=True)
    p.add_argument("--source",type=pathlib.Path,required=True)
    p.add_argument("--boundary",type=pathlib.Path,required=True)
    p.add_argument("--catalogue",type=pathlib.Path,required=True)
    a=p.parse_args()
    a.work=a.work.resolve();a.source=a.source.resolve();a.boundary=a.boundary.resolve()
    assert fast.digest(a.boundary)==BOUNDARY_SHA
    catalogue.ROOT=a.catalogue.resolve()
    assert subprocess.check_output(["git","-C",str(catalogue.ROOT),"rev-parse","HEAD"],text=True).strip()==CATALOGUE_SHA
    inv=metro.inventory(a.boundary);plan=planner.plan(inv)
    assert inv["pack_count"]==1594 and plan["lot_count"]==121
    if a.phase=="prepare":prepare(a,inv,plan)
    else:
        if a.wave is None:p.error("--wave required")
        wave(a,inv,plan)
if __name__=="__main__":main()
