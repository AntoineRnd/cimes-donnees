/* Experimental CW4 corridor graph decoder. Not wired to the application yet.
   Input is the decompressed byte stream and precomputed verified attachments.
   This graph is for album eligibility only, never GPS or navigation. */
(function(root){"use strict";
const MAX_LINKS=250000,MAX_BYTES=6000000,MAX_ID=2000000000;
const format=schema=>schema===5?{links:1200000,bytes:24000000,id:Number.MAX_SAFE_INTEGER}:schema===4?{links:MAX_LINKS,bytes:MAX_BYTES,id:MAX_ID}:null;
function scan(bytes,schema=4,visit=null){
 const spec=format(schema);if(!spec)throw Error("Unsupported corridor format");
 if(!(bytes instanceof Uint8Array)||bytes.length<4||bytes.length>spec.bytes||bytes[0]!==67||bytes[1]!==87||bytes[2]!==48+schema)throw Error("Invalid CW4 header");
 let pos=3;
 function read(){
  let value=0,mult=1;
  for(let n=0;n<(schema===5?8:6);n++){
   if(pos>=bytes.length)throw Error("Truncated CW4");
   const b=bytes[pos++];value+=(b&127)*mult;
   if(!Number.isSafeInteger(value))throw Error("Corridor integer out of range");
   if(!(b&128)){if(value>(schema===5?spec.id:MAX_ID*4))throw Error("Corridor integer out of range");return value;}
   mult*=128;
  }
  throw Error("CW4 varint overflow");
 }
 const count=read();if(count>spec.links||count>(bytes.length-pos)/3)throw Error("CW4 count out of range");
 let a=0;
 for(let i=0;i<count;i++){
  a+=read();const b=a+read(),v=read(),d=v%3-1,w=Math.floor(v/3);
  if(!Number.isSafeInteger(a)||!Number.isSafeInteger(b)||a<(schema===5?1:0)||b<=a||b>spec.id||w<1||w>100000)throw Error("Invalid CW4 link");
  if(visit)visit(a,b,d,w);
 }
 if(pos!==bytes.length)throw Error("Unexpected CW4 trailing data");
 return count;
}
function decode(bytes,schema=4){const rows=[];scan(bytes,schema,(a,b,d,w)=>rows.push([a,b,d,w]));return rows;}
class Heap{
 constructor(){this.a=[];}
 push(id,d){const a=this.a,v=[id,d];let i=a.length;a.push(v);while(i){const p=(i-1)>>1;if(a[p][1]<=d)break;a[i]=a[p];i=p;}a[i]=v;}
 pop(){const a=this.a,r=a[0],v=a.pop();if(a.length){let i=0;while(i*2+1<a.length){let j=i*2+1;if(j+1<a.length&&a[j+1][1]<a[j][1])j++;if(a[j][1]>=v[1])break;a[i]=a[j];i=j;}a[i]=v;}return r;}
}
function graph(tiles,schema=4){
 const spec=format(schema);if(!spec)throw Error("Unsupported corridor format");
 const adj=new Map();let count=0;
 function add(a,b,w){let row=adj.get(a);if(!row)adj.set(a,row=new Map());if(w<(row.get(b)??Infinity))row.set(b,w);}
 for(const bytes of tiles){
  const rows=decode(bytes,schema);count+=rows.length;if(count>spec.links)throw Error("CW4 graph too large");
  for(const [a,b,d,w] of rows){
   if(!adj.has(a))adj.set(a,new Map());if(!adj.has(b))adj.set(b,new Map());
   if(d>=0)add(a,b,w);if(d<=0)add(b,a,w);
  }
 }
 return adj;
}
// CSR graph: OSM IDs remain exact Numbers (not Int32 IDs). Only dense
// indexes and integer metre weights are stored in typed arrays. Duplicate
// directed edges keep their minimum weight, as in the reference Map graph.
class CompactGraph{
 constructor(ids,index,offset,neighbors,weights){this.ids=ids;this.index=index;this.offset=offset;this.neighbors=neighbors;this.weights=weights;this.size=ids.length;}
 has(id){return this.index.has(id);}
 get(id){
  const i=this.index.get(id);if(i===undefined)return undefined;
  const g=this,lo=g.offset[i],hi=g.offset[i+1];
  function lookup(b){const j=g.index.get(b);if(j===undefined)return undefined;let a=lo,z=hi;while(a<z){const m=(a+z)>>>1;if(g.neighbors[m]<j)a=m+1;else z=m;}return a<hi&&g.neighbors[a]===j?g.weights[a]:undefined;}
  return {size:hi-lo,get:lookup,has:b=>lookup(b)!==undefined,*[Symbol.iterator](){for(let p=lo;p<hi;p++)yield [g.ids[g.neighbors[p]],g.weights[p]];}};
 }
 *[Symbol.iterator](){for(const id of this.ids)yield [id,this.get(id)];}
}
function compactGraph(tiles,schema=4){
 const spec=format(schema);if(!spec)throw Error("Unsupported corridor format");
 const index=new Map();let count=0;
 const addId=id=>{if(!index.has(id))index.set(id,index.size);};
 for(const bytes of tiles){count+=scan(bytes,schema,(a,b)=>{addId(a);addId(b);});if(count>spec.links)throw Error("CW4 graph too large");}
 const ids=new Float64Array(index.size);for(const [id,i] of index)ids[i]=id;
 const offset=new Uint32Array(ids.length+1);
 for(const bytes of tiles)scan(bytes,schema,(a,b,d)=>{if(d>=0)offset[index.get(a)+1]++;if(d<=0)offset[index.get(b)+1]++;});
 for(let i=1;i<offset.length;i++)offset[i]+=offset[i-1];
 const cursor=offset.slice(0,-1),stride=131072,packed=new Float64Array(offset[ids.length]);
 const push=(a,b,w)=>{packed[cursor[index.get(a)]++]=index.get(b)*stride+w;};
 for(const bytes of tiles)scan(bytes,schema,(a,b,d,w)=>{if(d>=0)push(a,b,w);if(d<=0)push(b,a,w);});
 const neighbors=new Uint32Array(packed.length),weights=new Uint32Array(packed.length);
 let write=0;
 for(let i=0;i<ids.length;i++){
  const lo=offset[i],hi=offset[i+1],row=packed.subarray(lo,hi);if(row.length>1)row.sort();
  offset[i]=write;let prev=-1;
  for(const value of row){const j=Math.floor(value/stride);if(j===prev)continue;prev=j;neighbors[write]=j;weights[write]=value-j*stride;write++;}
 }
 offset[ids.length]=write;
 return new CompactGraph(ids,index,offset,neighbors,weights);
}
function compactDistances(g,seeds,limit,targets){
 const remaining=targets===null?null:new Set([...targets].filter(id=>g.has(id))),settled=new Map();
 if(remaining&&!remaining.size)return settled;
 const best=new Float64Array(g.size);best.fill(Infinity);const heap=new Heap();
 function seed(i,d){if(i!==undefined&&d<=limit&&d<best[i]){best[i]=d;heap.push(i,d);}}
 for(const [id,d] of seeds)seed(g.index.get(id),d);
 while(heap.a.length){
  const [i,d]=heap.pop();if(best[i]!==d)continue;
  const id=g.ids[i];
  if(remaining?.delete(id)){settled.set(id,d);if(!remaining.size)break;}
  if(remaining===null)settled.set(id,d);
  for(let p=g.offset[i];p<g.offset[i+1];p++)seed(g.neighbors[p],d+g.weights[p]);
 }
 return settled;
}
function validAnchor(row,schema=4){
 return Array.isArray(row)&&row.length===2&&Number.isSafeInteger(row[0])&&row[0]>=0&&row[0]<=(format(schema)?.id??-1)&&Number.isFinite(row[1])&&row[1]>=0&&row[1]<=12000;
}
function distances(adj,seeds,limit,schema=4,targets=null){
 if(!Number.isFinite(limit)||limit<=0||limit>24000||!Array.isArray(seeds)||!seeds.every(row=>validAnchor(row,schema)))throw Error("Invalid CW4 start");
 if(adj instanceof CompactGraph)return compactDistances(adj,seeds,limit,targets);
 // With explicit targets, only return settled shortest distances to those nodes.
 const remaining=targets===null?null:new Set([...targets].filter(id=>adj.has(id))),settled=new Map();
 if(remaining&&!remaining.size)return settled;
 const best=new Map(),heap=new Heap();
 function seed(a,d){if(adj.has(a)&&d<=limit&&d<(best.get(a)??Infinity)){best.set(a,d);heap.push(a,d);}}
 for(const [a,d] of seeds)seed(a,d);
 while(heap.a.length){const [a,d]=heap.pop();if(best.get(a)!==d)continue;
  if(remaining?.delete(a)){settled.set(a,d);if(!remaining.size)break;}
  for(const [b,w] of adj.get(a)||[])seed(b,d+w);
 }
 return remaining===null?best:settled;
}
// Connectivity evidence, not a route certificate. Count the union of reachable
// portions of reciprocal equal-weight edges, never double-count a road, and do
// not traverse one-way edges in this conservative measure. A straight rural
// road should not score lower simply because it has fewer intersections.
function reachableLength(adj,seeds,limit=1500,schema=5){
 const reciprocal=(a)=>[...(adj.get(a)||[])].filter(([b,w])=>a!==b&&w>0&&Number.isFinite(w)&&adj.get(b)?.get(a)===w);
 const network={has:id=>adj.has(id),get:reciprocal};
 const best=distances(network,seeds,limit,schema);
 const visited=new Map();let total=0;
 for(const [a,d] of best){
  for(const [b,w] of reciprocal(a)){
   const lo=Math.min(a,b),hi=Math.max(a,b);
   let seen=visited.get(lo);if(!seen)visited.set(lo,seen=new Set());if(seen.has(hi))continue;seen.add(hi);
   const fromA=Math.max(0,Math.min(w,limit-d));
   const fromB=Math.max(0,Math.min(w,limit-(best.get(b)??Infinity)));
   total+=Math.min(w,fromA+fromB);
  }
 }
 return total;
}
function verify(tiles,seeds,places,attachments,limit,adj=null,schema=4){
 adj=adj||graph(tiles,schema);
 // Place attachments are accepted only for the identical public catalogue coordinate.
 // Missing or mismatched attachments do not certify a place.
 const best=distances(adj,seeds,limit,schema),out=new Map();
 for(const p of places){
  if(typeof p?.id!=="string"||!Number.isFinite(p.lat)||!Number.isFinite(p.lon??p.lng))continue;
  const r=attachments.get(p.id);
  if(!Array.isArray(r)||r.length!==4||r[0]!==p.id||r[1]!==Math.round(p.lat*1e6)||r[2]!==Math.round((p.lon??p.lng)*1e6)||!Array.isArray(r[3])||!r[3].every(row=>validAnchor(row,schema)))continue;
  const d=r[3].reduce((min,[a,w])=>Math.min(min,(best.get(a)??Infinity)+w),Infinity);
  if(d<=limit)out.set(p.id,Math.ceil(d));
 }
 return out;
}
root.CimesAtlasCorridors={decode,scan,graph,compactGraph,distances,verify,reachableLength};
})(typeof window==="object"?window:globalThis);
