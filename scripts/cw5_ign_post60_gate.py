"""Bounded POST60 exact-parity gate, with incremental checkpoint and circuit breaker.
No new terrain is accepted into national caches by this pilot."""
import argparse,json,pathlib,time
from cw5_ign_post_benchmark import IGN,read_fixture,comparison,MODEL,SEED
def main(root,cache,out):
    points,expected=read_fixture(root,cache)
    out.mkdir(parents=True,exist_ok=True)
    ign=IGN();report={"status":"running-not-national","model":MODEL,"cacheSha256":SEED,"target":len(points),"batchSize":60,"completed":0,"batches":[]}
    start=time.monotonic()
    def save():
        report["elapsedSeconds"]=round(time.monotonic()-start,3)
        report["httpErrors"]=dict(ign.errors)
        (out/"report.json").write_text(json.dumps(report,indent=2)+"\n")
    save()
    # Cover all three areas, including the original large-batch mismatch fixture.
    # Preserve separate city groups and use consecutive coordinates within each.
    for lo,hi in [(0,500),(500,700),(700,1000)]:
        for i in range(lo,hi,60):
            stop=min(i+60,hi);before=ign.calls;started=time.monotonic()
            try:
                values=ign.request(points[i:stop],"POST")
                c=comparison(values,expected[i:stop])
            except Exception as e:
                report["status"]="provider-error-stopped";report["error"]=type(e).__name__+":"+str(e)[:200];save()
                print("CW5_POST60_GATE",json.dumps({k:v for k,v in report.items() if k!="batches"}),flush=True)
                raise
            row={"start":i,"stop":stop,"requests":ign.calls-before,"seconds":round(time.monotonic()-started,3),**c}
            report["batches"].append(row)
            if c["different"] or c["missing"]:
                report["status"]="parity-failed";save();print("CW5_POST60_BATCH",json.dumps(row),flush=True);raise AssertionError("POST60 mismatch")
            report["completed"]+=len(values);save()
            print("CW5_POST60_PROGRESS",json.dumps({"completed":report["completed"],"target":len(points),**row}),flush=True)
            if ign.errors.get("429") or sum(ign.errors.values())>=3:
                report["status"]="provider-degraded-stopped";save();raise RuntimeError("Circuit breaker: repeated provider errors")
    assert report["completed"]==len(points)
    report["status"]="exact-parity-passed-not-national";report["requests"]=ign.calls
    save();print("CW5_POST60_GATE",json.dumps({k:v for k,v in report.items() if k!="batches"}),flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser()
    for name in ("root","cache","out"):p.add_argument("--"+name,type=pathlib.Path,required=True)
    a=p.parse_args();main(a.root,a.cache,a.out)
