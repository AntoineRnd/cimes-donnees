/* Local activity recorder: no route snapping, no network, no score changes.
 * Coordinates are [latitude, longitude]; pauses and signal gaps split the trace. */
(function(root){
'use strict';
const dist=(a,b)=>{const r=Math.PI/180,d=(b[0]-a[0])*r,l=(b[1]-a[1])*r,h=Math.sin(d/2)**2+Math.cos(a[0]*r)*Math.cos(b[0]*r)*Math.sin(l/2)**2;return 12742000*Math.asin(Math.sqrt(Math.min(1,h)));};
const MAX=30000,MAX_ACCURACY=25,MAX_GAP=45000;
function fix(p){const lat=p.latitude,lng=p.longitude,a=p.accuracy,t=p.time;if(![lat,lng,a,t].every(Number.isFinite)||Math.abs(lat)>90||Math.abs(lng)>180||a<0||a>MAX_ACCURACY||t<=0)return null;const ele=typeof p.altitude==='number'&&Number.isFinite(p.altitude)&&typeof p.verticalAccuracy==='number'&&p.verticalAccuracy>=0&&p.verticalAccuracy<=25?p.altitude:null;return {lat,lng,a,t,ele};}
function create(sport,now=Date.now()){return {id:'cimes-gps-'+now+'-'+Math.random().toString(36).slice(2,10),sport:['course','marche','trail','velo'].includes(sport)?sport:'marche',started:now,paused:[],fixes:[]};}
function pause(s,now=Date.now()){if(!s.paused.some(x=>x[1]===null))s.paused.push([now,null]);}
function resume(s,now=Date.now()){const p=s.paused.at(-1);if(p&&p[1]===null)p[1]=now;}
function paused(s,t){return s.paused.some(([a,b])=>t>=a&&(b===null||t<b));}
function add(s,p){const f=fix(p);if(!f||f.t<s.started||paused(s,f.t)||s.fixes.length>=MAX)return false;const last=s.fixes.at(-1);if(last&&f.t<=last.t)return false;s.fixes.push(f);return true;}
function merge(s,raw){const all=new Map(s.fixes.map(p=>[p.t,p]));for(const p of raw||[]){const f=fix(p);if(f&&f.t>=s.started&&!paused(s,f.t))all.set(f.t,f);}s.fixes=[...all.values()].sort((a,b)=>a.t-b.t).slice(0,MAX);}
function summarize(s,end=Date.now()){
 const segs=[];let line=[],last=null,km=0,dp=0,baseEle=null,filteredEle=null,fast=0,accepted=0;
 const flush=()=>{if(line.length>=2)segs.push(line);line=[];last=null;baseEle=null;filteredEle=null;};
 for(const f of s.fixes){if(f.t>end||paused(s,f.t))continue;let q=[f.lat,f.lng,f.ele===null?null:Math.round(f.ele),f.a,f.t];
  if(last){const dt=(f.t-last.t)/1000,d=dist([last.lat,last.lng],q),gap=dt*1000>MAX_GAP||s.paused.some(([a,b])=>a<=f.t&&(b===null||b>last.t));
   if(gap){flush();}else if(dt<=0){continue;}else if(d/dt>(s.sport==='velo'?16.7:8.4)){fast+=d;flush();continue;}else if(d<Math.max(5,Math.min(12,(last.a+f.a)/3))){continue;}else km+=d/1000;
  }
  if(f.ele!==null){filteredEle=filteredEle===null?f.ele:.35*f.ele+.65*filteredEle;if(baseEle===null)baseEle=filteredEle;else if(Math.abs(filteredEle-baseEle)>=5){if(filteredEle>baseEle)dp+=filteredEle-baseEle;baseEle=filteredEle;}}
  line.push(q);last=f;accepted++;
 }
 flush();
 return {segs,km,dp:Math.round(dp),fast:fast/1000,dur:activeDuration(s,end),accepted};
}
function activeDuration(s,end=Date.now()){
 const cut=s.paused.reduce((n,[a,b])=>n+Math.max(0,Math.min(end,b??end)-Math.max(s.started,a)),0);
 return Math.max(0,Math.round((end-s.started-cut)/1000));
}
// Display only: cache a complete geometry snapshot, never change the stored fixes or final summary.
// Replayed native batches replace the fixes array; new fixes append; pause changes invalidate.
function liveSnapshot(s,end=Date.now(),previous=null){
 const last=s.fixes.at(-1),pauseKey=JSON.stringify(s.paused),ended=s.ended||null;
 const reusable=previous&&previous.activity===s&&previous.fixes===s.fixes&&previous.length===s.fixes.length&&previous.last===last&&previous.pauseKey===pauseKey&&previous.ended===ended&&end>=previous.end&&(!last||last.t<=previous.end);
 if(reusable)return {snapshot:previous,changed:false,stats:{...previous.stats,dur:activeDuration(s,end)}};
 const stats=summarize(s,end),snapshot={activity:s,fixes:s.fixes,length:s.fixes.length,last,pauseKey,ended,end,stats};
 return {snapshot,changed:true,stats};
}
function toRun(s,end=Date.now()){const a=summarize(s,end);if(!a.segs.length||a.km<.03||a.dur<10)return null;const names={course:'Course',trail:'Trail',marche:'Marche',velo:'Vélo'};return {id:s.id,name:names[s.sport]+' · Cimes',t:s.started,dur:a.dur,km:a.km,dp:a.dp,segs:a.segs,start:a.segs[0][0].slice(0,2),fast:a.fast,sport:s.sport,gpsRule:1,src:'cimes',from:'GPS Cimes',importedAt:end};}
function inside(p,poly){let on=false;for(let i=0,j=poly.length-1;i<poly.length;j=i++){const a=poly[i],b=poly[j];if((a[0]>p[0])!==(b[0]>p[0])&&p[1]<(b[1]-a[1])*(p[0]-a[0])/(b[0]-a[0])+a[1])on=!on;}return on;}
function polyDistance(q,poly){const sx=111320*Math.cos(q[0]*Math.PI/180),sy=110540;let best=Infinity;for(let i=0,j=poly.length-1;i<poly.length;j=i++){const a=poly[j],b=poly[i],x=(a[1]-q[1])*sx,y=(a[0]-q[0])*sy,dx=(b[1]-a[1])*sx,dy=(b[0]-a[0])*sy,d=dx*dx+dy*dy,t=d?Math.max(0,Math.min(1,-(x*dx+y*dy)/d)):0;best=Math.min(best,Math.hypot(x+t*dx,y+t*dy));}return best;}
function qualify(f,p){const lng=p.lng??p.lon;if(!Number.isFinite(p.lat)||!Number.isFinite(lng))return false;const q=[f.lat,f.lng],type=p.t||p.c;
 if(type==='sommet'&&Number.isFinite(p.ele)&&(f.ele===null||f.ele<p.ele-50))return false;
 if(Array.isArray(p.poly)&&p.poly.length>2){const edge=polyDistance(q,p.poly);if(inside(q,p.poly))return edge>=f.a;if(type==='parc'||type==='reserve')return false;return edge<=60;}
 return dist(q,[p.lat,lng])<=60;
}
function measureRun(p,r){if(Array.isArray(r.gpsConfirmedIds)&&r.gpsConfirmedIds.includes(String(p.id)))return {d:0,gpsConfirmed:true};let min=Infinity;for(const seg of r.segs||[]){let last=null;for(const q of seg){const f={lat:q[0],lng:q[1],ele:q[2],a:q[3],t:q[4]};if(!Number.isFinite(f.a)||!Number.isFinite(f.t))continue;min=Math.min(min,dist(q,[p.lat,p.lng??p.lon]));if(!qualify(f,p)){last=null;continue;}if(last&&f.t-last.t>=2000&&f.t-last.t<=20000)return {d:min,inside:!!p.poly,ele:f.ele,gpsConfirmed:true};if(!last||f.t-last.t>20000)last=f;}}return {d:min,gpsConfirmed:false};}
function detector(known=[]){const done=new Set(known.map(String)),pending=new Map();return {reset:()=>pending.clear(),check(f,places){const found=[];for(const p of places){const id=String(p.id??'');if(!id||done.has(id))continue;if(!qualify(f,p)){pending.delete(id);continue;}const old=pending.get(id);if(old&&f.t-old.t>=2000&&f.t-old.t<=20000){done.add(id);pending.delete(id);found.push(p);}else if(!old||f.t-old.t>20000)pending.set(id,{t:f.t});}return found;}};}
function confirmedPlaces(s,places,end=Date.now()){const d=detector(),found=new Set();let prev=null;for(const f of s.fixes){if(f.t>end||paused(s,f.t))continue;if(prev&&(f.t-prev.t>MAX_GAP||s.paused.some(([a,b])=>a<=f.t&&(b===null||b>prev.t))||dist([prev.lat,prev.lng],[f.lat,f.lng])/Math.max(.001,(f.t-prev.t)/1000)>(s.sport==='velo'?16.7:8.4))){d.reset();prev=f;continue;}prev=f;const near=places.filter(p=>p.poly||Math.abs(p.lat-f.lat)<.002&&Math.abs((p.lng??p.lon)-f.lng)<.004);for(const p of d.check(f,near))found.add(String(p.id));}return [...found];}
function reachedSteps(s,places,end=Date.now()){const done=new Set();for(const f of s.fixes){if(f.t>end||paused(s,f.t))continue;for(const p of places){if(done.has(p.id))continue;const d=dist([f.lat,f.lng],[p.lat,p.lng??p.lon]);if(d<=75||qualify(f,p))done.add(p.id);}}return [...done];}
root.CimesRecorder={liveSnapshot,activeDuration,reachedSteps,confirmedPlaces,create,add,merge,pause,resume,paused,fix,summarize,toRun,detector,qualify,measureRun,dist,MAX,MAX_ACCURACY};
})(typeof window==='undefined'?globalThis:window);
