"""Isolate HTTP method, request size and spatial extent using frozen terrain.
No production writes. Stop on rate limits; exact parity required."""
import argparse,collections,json,math,pathlib,time
from cw5_ign_post_benchmark import IGN,read_fixture,comparison,MODEL,SEED

def grouped(points,indices,limit,cell=None):
    if cell is None:bins={0:list(indices)}
    else:
        bins=collections.defaultdict(list)
        for i in indices:
            lat,lon=points[i]
            bins[(math.floor(lat/cell),math.floor(lon/cell))].append(i)
    for ids in bins.values():
        for i in range(0,len(ids),limit):yield ids[i:i+limit]

def main(root,cache,out):
    points,expected=read_fixture(root,cache);ign=IGN()
    out.mkdir(parents=True,exist_ok=True)
    report={"status":"diagnostic-not-national","model":MODEL,"cacheSha256":SEED,"tests":[]}
    def save(): (out/"report.json").write_text(json.dumps(report,indent=2)+"\n")
    # Same 60 points, same grouping: isolate HTTP method independently of size.
    sample=list(range(0,30))+list(range(500,515))+list(range(700,715))
    allids=list(range(len(points)))
    cases=[("get15-control","GET",15,None,sample),("post15-method","POST",15,None,sample),
           ("get60","GET",60,None,sample),("post60","POST",60,None,sample),
           ("post200-local-1km","POST",200,.01,allids),("post500-local-1km","POST",500,.01,allids),
           ("post500-local-5km","POST",500,.05,allids),("get100-local-5km","GET",100,.05,allids)]
    for name,method,size,cell,indices in cases:
        started=time.monotonic();before=ign.calls;values=[];ref=[];details=[];error=None
        batches=list(grouped(points,indices,size,cell))
        try:
            for ids in batches:
                v=ign.request([points[i] for i in ids],method);e=[expected[i] for i in ids]
                values.extend(v);ref.extend(e)
                details.append({"n":len(ids),"latSpan":max(points[i][0] for i in ids)-min(points[i][0] for i in ids),"lonSpan":max(points[i][1] for i in ids)-min(points[i][1] for i in ids),**comparison(v,e)})
                if ign.errors.get("429"):raise RuntimeError("Rate limiting observed")
        except Exception as exc:error=type(exc).__name__+":"+str(exc)[:160]
        row={"name":name,"method":method,"size":size,"cellDegrees":cell,"seconds":round(time.monotonic()-started,3),"requests":ign.calls-before,"expected":len(indices),"complete":len(values)==len(indices),"error":error,"comparison":comparison(values,ref),"batches":details}
        report["tests"].append(row);save()
        print("CW5_IGN_DIAGNOSTIC",json.dumps({k:v for k,v in row.items() if k!="batches"}),flush=True)
        if name=="get15-control":assert row["complete"] and row["comparison"]["different"]==0 and not error,"Reference drift"
        if ign.errors.get("429"):raise RuntimeError("Stop after throttling")
    candidates=[r for r in report["tests"] if r["expected"]==1000 and r["complete"] and r["comparison"]["different"]==0 and r["comparison"]["missing"]==0 and not r["error"] and r["seconds"]<387.112]
    report["selected"]=min(candidates,key=lambda r:r["seconds"])["name"] if candidates else None
    report["status"]="local-batch-parity-passed-not-national" if candidates else "no-qualified-local-batch"
    report["httpErrors"]=dict(ign.errors);save()
    print("CW5_IGN_DIAGNOSTIC_GATE",json.dumps({"status":report["status"],"selected":report["selected"],"httpErrors":report["httpErrors"]}),flush=True)
    assert candidates,"No exact-parity acceleration"
if __name__=="__main__":
    p=argparse.ArgumentParser()
    for name in ("root","cache","out"):p.add_argument("--"+name,type=pathlib.Path,required=True)
    a=p.parse_args();main(a.root,a.cache,a.out)
