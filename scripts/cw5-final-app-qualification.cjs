/* Offline national audit, pinned application code. Only test index admission
   is extended from local <=100 owners to the exact 1594 + 136 frozen inventory.
   The production reader must reject it. No GPS, network, player data or live flag. */
const fs=require("node:fs"),path=require("node:path"),vm=require("node:vm"),assert=require("node:assert/strict");
const {createHash,webcrypto}=require("node:crypto");
const {execFileSync}=require("node:child_process");
const [root,app,catalogue,out]=process.argv.slice(2);
const rev="3ee7c753f42e4c88de993851421c55f00484b25c",commit="c5fe684ba97e2607b8fba6da49b236f182834879";
const git=(dir)=>execFileSync("git",["-C",dir,"rev-parse","HEAD"],{encoding:"utf8"}).trim();
assert.equal(git(app),rev);assert.equal(git(catalogue),commit);
const sha=b=>createHash("sha256").update(b).digest("hex"),index=fs.readFileSync(path.join(root,"index.json")),meta=JSON.parse(index);
assert.equal(Object.keys(meta.packs).length,1594);assert.equal(meta.empty.length,136);assert.equal(meta.catalogue_commit,commit);
const fixture=JSON.parse(fs.readFileSync(path.join(app,"tests/fixtures/cw5-national-holdout-2026-12-13.json")));
assert.equal(fixture.status,"frozen-before-national-build");assert.equal(fixture.rows.length,100);
assert.equal(new Set(fixture.rows.map(r=>r.code)).size,100);
assert.ok(fixture.rows.every(r=>!fixture.excludedCommuneCodes.includes(r.code)));
for(let i=0;i<5;i++)assert.equal(fixture.rows.filter(r=>r.populationClass===i).length,20);
const report={status:"running-not-live",appCommit:rev,catalogueCommit:commit,root:sha(index),fixtureSeed:fixture.seed,publication:false,readerAdmission:"audit-only national witness index; shipped reader remains disabled",rows:[]};
function save(){fs.mkdirSync(path.dirname(out),{recursive:true});fs.writeFileSync(out,JSON.stringify(report,null,2));}
const storage=new Map();
const localStorage={get length(){return storage.size},key:i=>[...storage.keys()][i],getItem:k=>storage.get(k)??null,setItem:(k,v)=>storage.set(k,String(v)),removeItem:k=>storage.delete(k)};
const prefix="/AntoineRnd/cimes-donnees/"+commit+"/data/";
const fetcher=async url=>{
 const u=new URL(url);assert.equal(u.hostname,"raw.githubusercontent.com");assert.ok(u.pathname.startsWith(prefix));
 const tail=u.pathname.slice(prefix.length);assert.match(tail,/^[a-z0-9_/-]+\.json$/);
 try{return new Response(fs.readFileSync(path.join(catalogue,"data",tail)),{status:200});}catch(e){if(e.code==="ENOENT")return new Response("",{status:404});throw e;}
};
const ctx=vm.createContext({Uint8Array,DataView,Blob,DecompressionStream,TextDecoder,Map,Set,console,crypto:webcrypto,URL,URLSearchParams,AbortController,setTimeout,clearTimeout,fetch:fetcher,localStorage});
ctx.self=ctx;ctx.window=ctx;
const load=(file,src)=>vm.runInContext(src??fs.readFileSync(path.join(app,file),"utf8"),ctx,{filename:file});
load("www/lib/h3-js.js");
for(const name of ["atlas-identities.js","atlas-albums.js","atlas-walk-corridors.js","atlas-walk-pilot.js","donnees.js"])load("www/js/"+name);
const file="www/js/atlas-walk-cw5.js",original=fs.readFileSync(path.join(app,file),"utf8");
load(file,original);
async function read(name,offset,length){
 assert.match(name,/^(index\.json|s-?\d{1,4}_-?\d{1,4}\.(json|cwp))$/);
 const f=path.join(root,name);
 if(length===undefined)return Uint8Array.from(fs.readFileSync(f));
 const fd=fs.openSync(f,"r");
 try{const b=Buffer.alloc(length);let n=0;while(n<length){const x=fs.readSync(fd,b,n,length-n,offset+n);if(!x)break;n+=x;}assert.equal(n,length);return Uint8Array.from(b);}finally{fs.closeSync(fd);}
}
function replaceOnce(s,a,b){assert.equal(s.split(a).length,2,"Audit admission marker changed");return s.replace(a,b);}
(async()=>{
 save();
 const shipped=ctx.CimesAtlasCW5;
 await assert.rejects(shipped.create(read,sha(index)));
 await assert.rejects(shipped.createLive(read,sha(index)));
 await assert.rejects(shipped.createLocalQualification(read,sha(index),commit));
 let audit=replaceOnce(original,"!int(Object.keys(index.packs).length,1,100)","Object.keys(index.packs).length!==1594");
 audit=replaceOnce(audit,"||index.empty.length!==0):Object.keys(index.packs).length!==1594)","||index.empty.length!==136):Object.keys(index.packs).length!==1594)");
 load(file,audit);
 const C=ctx.CimesAtlasCW5,A=ctx.CimesAtlasAlbums,D=ctx.CimesDonnees;
 await assert.rejects(C.create(read,sha(index)));
 await assert.rejects(C.createLive(read,sha(index)));
 await assert.rejects(C.createLocalQualification(read,sha(index),"0".repeat(40)),/catalogue version mismatch/);
 const client=await C.createLocalQualification(read,sha(index),commit);
 for(const [i,row] of fixture.rows.entries()){
  for(const origin of ["mairie","ban"]){
   const start=Date.now(),center=row[origin].center;
   const result={case:i+1,populationClass:row.populationClass,origin,success:false};
   try{
    const r=12000,dy=r/110540,dx=r/(111000*Math.max(.08,Math.cos(center[0]*Math.PI/180)));
    const cat=await D.lieuxPourCW5([center[0]-dy,center[1]-dx,center[0]+dy,center[1]+dx],commit);
    assert.ok(cat.ok&&cat.catalogueCommit===commit);
    const pool=A.candidates(cat.all,C.distance,center,new Set()),rural=pool.filter(p=>p.d<=3000).length<30;
    const scope=await client.scoped(center,r,pool,{rural,found:[],active:[],diagnostics:true,automaticDeparture:true,maxWitnesses:3,progressive:true});
    const albums=A.proposeProgressive([],cat.all,[],{camp:"audit-"+i+"-"+origin,label:"Audit",center,dist:C.distance,rural,stages:scope.stages});
    result.success=albums.length>0;
    result.albums=albums.length;result.reason=scope.reason??null;result.departureMode=scope.departureMode??(result.success?"direct":null);
    result.stages=(scope.stages??[]).map(s=>({policy:s.policy,reason:s.reason??null,plans:s.plans?.length??0}));
   }catch(e){result.error=String(e).slice(0,250);}
   result.elapsedMs=Date.now()-start;report.rows.push(result);save();
   console.log("CW5_HOLDOUT_CASE",JSON.stringify(result));if(global.gc)global.gc();
  }
 }
 assert.equal(report.rows.length,200);
 const count=rows=>({total:rows.length,passed:rows.filter(r=>r.success).length});
 report.summary={global:count(report.rows),rural:count(report.rows.filter(r=>r.populationClass<2)),urban:count(report.rows.filter(r=>r.populationClass>=2)),classes:Array.from({length:5},(_,i)=>count(report.rows.filter(r=>r.populationClass===i))),mairie:count(report.rows.filter(r=>r.origin==="mairie")),ban:count(report.rows.filter(r=>r.origin==="ban"))};
 const s=report.summary;s.passes=s.global.passed>=180&&s.rural.passed>=60&&s.urban.passed>=117;
 report.status=s.passes?"holdout-passed-not-live":"holdout-threshold-not-met-not-live";save();
 console.log("CW5_HOLDOUT_FINAL",JSON.stringify(s));
 if(!s.passes)process.exitCode=1;
})().catch(e=>{console.error(e);process.exitCode=1;});
