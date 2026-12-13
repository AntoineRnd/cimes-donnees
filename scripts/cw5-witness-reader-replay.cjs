/* Local-only replay of the actual app CW5 reader pinned at 4c1ddd86.
   No fake national inventory, no network calls, no deployment. */
const fs=require("node:fs"),path=require("node:path"),vm=require("node:vm"),assert=require("node:assert/strict");
const {createHash,webcrypto}=require("node:crypto");
const [folder,catalogue,fixture]=process.argv.slice(2);
const sha=b=>createHash("sha256").update(b).digest("hex");
const files={
 "atlas-walk-cw5.js":"27b08b5e8f69fe16e98092bfb812ac0f3d5d62b4",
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
assert.equal(manifest.report.attachment_policy,"discovery-witness-v1-experimental");
const spec=JSON.parse(fs.readFileSync(fixture)),city=spec.cities.find(c=>c.id==="voves"),wanted=new Set(city.rows.map(r=>r.id));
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
 const client=await C.createLocalQualification(read,sha(index));
 const result=await client.window(city.center,12000,[...cat.values()],{diagnostics:true,automaticDeparture:true});
 assert.equal(result.reason,null,"No qualifying camp origin");
 assert.equal(result.witnessAudit?.length,city.rows.length,"Missing real reader replay");
 const rows=city.rows.map(r=>{
  const got=result.witnessAudit.find(a=>a.id===r.id),ref=r.orsMeters;
  const flag=ref==null?"reference-unavailable":!got.qualified?"no-packed-witness-return":got.arrivalMeters<=1.5*ref||got.arrivalMeters-ref<=150?"coherent":"detour";
  return {id:r.id,name:r.name,ref,...got,flag};
 });
 const summary={city:city.id,readerCommit:"4c1ddd86c2d84f2e462adf3f8b1a761435ab1991",localRoot:sha(index),calls,bytes,rows,coherent:rows.filter(r=>r.flag==="coherent").length,comparable:rows.filter(r=>r.ref!=null).length,notCertified:true};
 console.log("CW5_WITNESS_READER",JSON.stringify(summary));
 fs.writeFileSync(path.join(folder,"reader-replay.json"),JSON.stringify(summary,null,2));
})().catch(e=>{console.error(e);process.exitCode=1;});
