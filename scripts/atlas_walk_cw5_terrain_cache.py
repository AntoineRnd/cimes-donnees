"""Persistent versioned public terrain sample cache. Offline lookup is separate
from acquisition. Missing or nonfinite values never become certifications."""
import collections,math,pathlib,sqlite3
MODEL="IGN:ign_rge_alti_wld:benchmark-v1"
def key(p):
    lat,lon=map(float,p[:2])
    if not all(map(math.isfinite,(lat,lon))) or not (-90<=lat<=90 and -180<=lon<=180):raise ValueError("Invalid coordinates")
    return round(lat*1e7),round(lon*1e7)
class TerrainCache:
    def __init__(self,path,model=MODEL):
        self.model=model;self.db=sqlite3.connect(path)
        self.db.execute("CREATE TABLE IF NOT EXISTS terrain (model TEXT, lat INTEGER, lon INTEGER, z REAL NOT NULL, PRIMARY KEY(model,lat,lon))")
    def lookup(self,points):
        result=[]
        for p in points:
            row=self.db.execute("SELECT z FROM terrain WHERE model=? AND lat=? AND lon=?",(self.model,*key(p))).fetchone()
            result.append(row[0] if row and math.isfinite(row[0]) and row[0]>-9999 else None)
        return result
    def acquire(self,points,fetch):
        # Deduplicate and fetch missing coordinates only. Commit valid results
        # even if another batch fails; do not cache failures as values.
        missing={}
        for p,z in zip(points,self.lookup(points)):
            if z is None:missing[key(p)]=p[:2]
        for offset in range(0,len(missing),200):
            batch=list(missing.values())[offset:offset+200]
            values,source=fetch(batch)
            if len(values)!=len(batch):raise ValueError("Unexpected terrain response length")
            with self.db:
                for p,z in zip(batch,values):
                    if isinstance(z,(int,float)) and math.isfinite(z) and z>-9999:
                        self.db.execute("INSERT OR IGNORE INTO terrain VALUES (?,?,?,?)",(self.model,*key(p),z))
        return self.lookup(points)
    def close(self):self.db.close()
def gate(statuses):
    """Fixed eligible summit ID inventory supplied before acquisition."""
    if not statuses:raise ValueError("Empty summit inventory")
    allowed={"qualified","no-path","access-excluded","altitude-missing"}
    if not set(statuses.values())<=allowed:raise ValueError("Unknown or incomplete status")
    counts=collections.Counter(statuses.values());missing=counts["altitude-missing"]
    return {"total":len(statuses),"counts":dict(counts),"missingFraction":missing/len(statuses),"passes":100*missing<len(statuses)}
def selftest():
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        path=pathlib.Path(d)/"cache.sqlite";points=[[45,5],[45.0001,5],[45,5]]
        calls=[]
        def fetch(batch):
            calls.append(batch);return [300,None][:len(batch)],"fixture"
        c=TerrainCache(path);assert c.acquire(points,fetch)==[300,None,300];c.close()
        c=TerrainCache(path);assert c.acquire(points,fetch)==[300,300,300];assert len(calls[-1])==1;c.close()
        c=TerrainCache(path,"changed-model");assert c.lookup(points)==[None,None,None];c.close()
    assert gate({str(i):"qualified" for i in range(100)})["passes"]
    assert not gate({str(i):"altitude-missing" if i==0 else "qualified" for i in range(100)})["passes"]
    assert gate({str(i):"altitude-missing" if i==0 else "qualified" for i in range(101)})["passes"]
    print("Persistent terrain cache: valid reuse, missing-only retries, model isolation, strict <1% gate OK")
if __name__=="__main__":selftest()
