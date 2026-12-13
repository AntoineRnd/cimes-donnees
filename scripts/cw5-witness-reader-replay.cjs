/* Local-only replay of the actual app CW5 reader pinned at 4c1ddd86.
   No fake national inventory, no network calls, no deployment. */
const fs=require("node:fs"),path=require("node:path"),vm=require("node:vm"),assert=require("node:assert/strict");
const {createHash,webcrypto}=require("node:crypto");
const [folder,catalogue,fixture,cityId='voves']=process.argv.slice(2);
const sha=b=>createHash("sha256").update(b).digest("hex");
const files={
 "atlas-walk-cw5.js":"badfeb34e54d91cc180ac9c2ca073fa4a11ca9a5",
 "atlas-walk-corridors.js":"479806ee70b4f8c704efe192fa6983fda5bba80d",
 "atlas-walk-pilot.js":"57c07cb74e51684d0320674a374801bf355f966c",
 "atlas-albums.js":"87e735af6fcd3a84c2143e7175c93a0ee77668cd"
};
const ctx=vm.createContext({Uint8Array,DataView,Blob,DecompressionStream,TextDecoder,Map,Set,console,crypto:webcrypto,URL,URLSearchParams,AbortController,setTimeout,clearTimeout,fetch:()=>{throw Error("Network forbidden in replay");}});ctx.self=ctx;
for(const name of ["atlas-albums.js","atlas-walk-corridors.js","atlas-walk-pilot.js","atlas-walk-cw5.js"]){
 const b=fs.readFileSync(path.join(__dirname,"fixtures/cw5-lot27",name));
 assert.equal(createHash("sha1").update("blob "+b.length+"\0").update(b).digest("hex"),files[name]);
 vm.runInContext(b.toString("utf8"),ctx,{filename:name});
}
const C=ctx.CimesAtlasCW5,manifestBytes=fs.readFileSync(path.join(folder,"manifest.json")),manifest=JSON.parse(manifestBytes);
assert.ok(["discovery-witness-v1-experimental","discovery-witness-v2-experimental"].includes(manifest.report.attachment_policy));
const spec=JSON.parse(fs.readFileSync(fixture)),city=spec.cities.find(c=>c.id===cityId),wanted=new Set(city.rows.map(r=>r.id));
const cat=new Map();
for(const region of fs.readdirSync(path.join(catalogue,"data"))){
 const dir=path.join(catalogue,"data",region,"lieux");if(!fs.existsSync(dir))continue;
 for(const f of fs.readdirSync(dir).filter(x=>x.endsWith(".json")&&x!=="index.json")){
  for(const p of JSON.parse(fs.readFileSync(path.join(dir,f))).elements??[])if(wanted.has(p.id))cat.set(p.id,p);
 }
}
assert.equal(cat.size,city.rows.length);
const objects=new Map(),packs={};
for(const [id,row] of Object.entries(manifest.packs)){
 const side=Buffer.from(JSON.stringify({id,source_sha256:spec.sourceSnapshotSha256,catalogue_commit:"c5fe684ba97e2607b8fba6da49b236f182834879",...row}));
 objects.set(id+".json",side);
 packs[id]={sha256:row.sha256,header_sha256:row.header_sha256,bytes:row.bytes,header_bytes:row.header_bytes,manifest_bytes:side.length,manifest_sha256:sha(side)};
}
const index=Buffer.from(JSON.stringify({schema:5,status:"local-qualification-not-live",attachment_policy:manifest.report.attachment_policy,missing_inventory_count:0,source_sha256:spec.sourceSnapshotSha256,boundary_sha256:sha(manifestBytes),catalogue_commit:"c5fe684ba97e2607b8fba6da49b236f182834879",empty:[],packs}));
objects.set("index.json",index);
let calls=0,bytes=0;
async function read(name,offset,length){
 assert.match(name,/^(index\.json|s-?\d+_-?\d+\.(json|cwp))$/);
 let b=objects.get(name);
 if(!b){assert.ok(name.endsWith(".cwp")&&packs[name.slice(0,-4)]);const fd=fs.openSync(path.join(folder,name),"r");try{b=Buffer.alloc(length);assert.equal(fs.readSync(fd,b,0,length,offset),length);}finally{fs.closeSync(fd);} }
 else if(length!==undefined)b=b.subarray(offset,offset+length);
 calls++;bytes+=b.length;return new Uint8Array(b);
}
(async()=>{
 // Normal readers must never accept this local test index.
 await assert.rejects(C.create(read,sha(index)));
 await assert.rejects(C.createLive(read,sha(index)));
 const revision=require("node:child_process").execFileSync("git",["-C",catalogue,"rev-parse","HEAD"],{encoding:"utf8"}).trim();
 await assert.rejects(C.createLocalQualification(read,sha(index),"0".repeat(40)),/catalogue version mismatch/);
 const client=await C.createLocalQualification(read,sha(index),revision);
 const results={};
 for(const maxWitnesses of [1,3]){
  const result=await client.window(city.center,12000,[...cat.values()],{diagnostics:true,automaticDeparture:true,maxWitnesses});
  // Refusals count as failures, not missing rows or a selected denominator.
  const audit=result.witnessAudit??[];
  if(result.reason===null)assert.equal(audit.length,city.rows.length,"Missing real reader replay");
  results[maxWitnesses]={reason:result.reason,plans:result.plans?.length??0,rows:city.rows.map(r=>{
   const got=audit.find(a=>a.id===r.id)??{id:r.id,arrivalMeters:null,returnMeters:null,qualified:false,alternatives:0},ref=r.orsMeters;
   const flag=ref==null?"reference-unavailable":!got.qualified?"no-packed-witness-return":got.arrivalMeters<=1.5*ref||got.arrivalMeters-ref<=150?"coherent":"detour";
   return {id:r.id,name:r.name,ref,...got,flag};
  })};
 }
 const rows=results[1].rows.map((one,i)=>{
  const three=results[3].rows[i];assert.equal(one.id,three.id);
  if(one.qualified)assert.ok(three.qualified&&three.arrivalMeters+three.returnMeters<=one.arrivalMeters+one.returnMeters,"Multiple approaches regressed feasible round trip");
  return {id:one.id,name:one.name,ref:one.ref,one,three,savedMeters:one.qualified&&three.qualified?one.arrivalMeters-three.arrivalMeters:null,savedRoundTripMeters:one.qualified&&three.qualified?one.arrivalMeters+one.returnMeters-three.arrivalMeters-three.returnMeters:null};
 });
 const summary={city:city.id,readerCommit:"21f378273f54bdea7a5d9472061ebadc341d6fea",localRoot:sha(index),calls,bytes,rows,reasons:[results[1].reason,results[3].reason],plans:[results[1].plans,results[3].plans],coherentOne:rows.filter(r=>r.one.flag==="coherent").length,coherentThree:rows.filter(r=>r.three.flag==="coherent").length,comparable:rows.filter(r=>r.ref!=null).length,notCertified:true};
 console.log("CW5_WITNESS_COMPARISON",JSON.stringify(summary));
 fs.writeFileSync(path.join(folder,"reader-replay.json"),JSON.stringify(summary,null,2));
})().catch(e=>{console.error(e);process.exitCode=1;});
