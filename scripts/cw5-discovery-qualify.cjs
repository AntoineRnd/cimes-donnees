/* Exact recorder loaded from frozen app source, not a reimplementation. */
"use strict";
const fs=require("node:fs"),path=require("node:path"),crypto=require("node:crypto");
const file=path.join(__dirname,"fixtures","cw5-app-activity-recorder-821289e5.js");
const raw=fs.readFileSync(file);
const blob=crypto.createHash("sha1").update("blob "+raw.length+"\0").update(raw).digest("hex");
if(blob!=="d092ce0593b18f9b5b6e3ded6aa3b726358c579c")throw Error("Recorder source mismatch "+blob);
require(file);
const R=globalThis.CimesRecorder;
const data=JSON.parse(fs.readFileSync(0,"utf8"));
const results=data.map(row=>({id:row.id,qualified:row.points.map(q=>R.qualify({lat:q[0],lng:q[1],a:5,ele:q[2]??null},row.place))}));
process.stdout.write(JSON.stringify(results));
