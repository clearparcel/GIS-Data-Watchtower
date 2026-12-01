// Isolated Google-side report client. Endpoint and service account are deployment
// configuration, never request input. No retry, redirects, or persistent keys.
import {AUDIENCE,boundedJson} from "./report-auth.mjs";
import {projectQuery} from "./monitor-keyless.mjs";
const names=["minute","day","results","rotation"];
const VALIDATION_HOLD_MS=1000;
class FutureReportTime extends Error{
 constructor(message,latest){super(message);this.latest=latest;}
}
const keys=(x,k)=>x!==null&&typeof x==="object"&&!Array.isArray(x)&&Object.keys(x).length===k.length&&k.every(y=>Object.hasOwn(x,y));
function timestamp(s){
 if(typeof s!=="string"||!/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z$/.test(s))throw Error("timestamp");
 const t=Date.parse(s);if(!Number.isFinite(t)||new Date(t).toISOString()!==s)throw Error("timestamp");return t;
}
export function validateReport(r,{slot,now}){
 if(!keys(r,["version","scope","slot","started_at","queries"])||r.version!==1||r.scope!=="staging"||r.slot!==slot||!keys(r.queries,names))throw Error("envelope");
 const start=timestamp(r.started_at);
 if(!Number.isSafeInteger(now)||Math.floor(start/300000)!==slot||now-start>30000)throw Error("stale report");
 let latest=start;
 const output={};
 for(const name of names){
  const q=r.queries[name];
  if(keys(q,["ok"])&&q.ok===false){output[name]={ok:false};continue;}
  if(!keys(q,["ok","rows","read_at","data"])||q.ok!==true||!Array.isArray(q.data)||q.data.length>64||q.rows!==q.data.length)throw Error("query");
  const read=timestamp(q.read_at);if(read<start||read-start>13000)throw Error("read time");
  latest=Math.max(latest,read);
  const raw=q.data.map(x=>{
   if(name==="minute"||name==="day"){
    const bucket=name==="minute"?"double4":"double5",units=name==="minute"?"max(double2)":"max(double3)",period=name==="minute"?60000:86400000,window=name==="minute"?3600000:172800000;
    if(!keys(x,[bucket,units])||!Number.isSafeInteger(x[bucket])||!Number.isSafeInteger(x[units])||x[bucket]<Math.floor((start-window)/period)||x[bucket]>Math.floor(start/period))throw Error("counter window");
    return {bucket:x[bucket],units:x[units]};
   }
   if(name==="results"){
    if(!keys(x,["blob1","estimated_count"])||typeof x.estimated_count!=="number")throw Error("result");
    return {category:x.blob1,estimated_count:x.estimated_count};
   }
   if(!keys(x,["blob2","last_new_rotation"]))throw Error("rotation");
   const t=timestamp(x.last_new_rotation);if(t>start||t<start-86400000)throw Error("rotation window");
   return {category:x.blob2,last_new_rotation:x.last_new_rotation};
  });
  output[name]=projectQuery(name,{rows:q.rows,data:raw},q.read_at);
 }
 // Validate every field first, but never return a report containing a future timestamp.
 if(latest>now)throw new FutureReportTime(start>now?"stale report":"read time",latest);
 return output;
}
// The receiver may wait once for a small cross-runtime clock difference. Never
// substitute a remote timestamp or add a tolerance to the validation clock.
export async function validateReceivedReport(r,{slot,clock=Date.now,deadline}){
 const received=clock();
 const validNow=t=>Number.isSafeInteger(t)&&Number.isSafeInteger(deadline)&&t<deadline&&Math.floor(t/300000)===slot;
 if(!validNow(received))throw Error("deadline");
 try{return validateReport(r,{slot,now:received});}
 catch(e){
  if(!(e instanceof FutureReportTime)||e.latest-received>VALIDATION_HOLD_MS)throw e;
 }
 const budget=Math.min(deadline-received,(slot+1)*300000-received);
 if(budget<=VALIDATION_HOLD_MS)throw Error("deadline");
 const began=performance.now();
 await new Promise(resolve=>setTimeout(resolve,VALIDATION_HOLD_MS));
 const now=clock();
 if(!validNow(now)||now<received||performance.now()-began>=budget)throw Error("deadline");
 return validateReport(r,{slot,now});
}
function exactEndpoint(value){
 const u=new URL(value);
 if(u.protocol!=="https:"||u.username||u.password||u.port||u.search||u.hash||u.pathname!=="/v1/report"||!u.hostname.endsWith(".workers.dev")||u.href!==value)throw Error("invalid isolated endpoint");
 return u.href;
}
function serviceEmail(s){if(typeof s!=="string"||!/^[a-z][a-z0-9-]{5,29}@[a-z][a-z0-9-]{4,28}[a-z0-9]\.iam\.gserviceaccount\.com$/.test(s))throw Error("invalid service identity");return s;}
function bearer(t){if(typeof t!=="string"||!/^[A-Za-z0-9_.~-]{1,8192}$/.test(t))throw Error("token");return t;}
export function validateReportTarget({endpoint,callerEmail}){
 return {url:exactEndpoint(endpoint),email:serviceEmail(callerEmail)};
}
export async function pullReport({endpoint,callerEmail,googleToken,slot},{fetcher=fetch,clock=Date.now,deadline=clock()+20000}={}){
 const {url,email}=validateReportTarget({endpoint,callerEmail});
 const remaining=cap=>{const n=Math.min(cap,deadline-clock());if(!Number.isSafeInteger(n)||n<1)throw Error("deadline");return n;};
 try{
  if(Math.floor(clock()/300000)!==slot)return {status:"unavailable"};
  const mint=await boundedJson("https://iamcredentials.googleapis.com/v1/projects/-/serviceAccounts/"+email+":generateIdToken",
   {method:"POST",headers:{Authorization:"Bearer "+bearer(googleToken),"Content-Type":"application/json"},body:JSON.stringify({audience:AUDIENCE,includeEmail:true})},{fetcher,ms:remaining(5000),max:16384});
  if(mint.status!==200||!keys(mint.data,["token"]))return {status:"unavailable"};
  const r=await boundedJson(url,{method:"POST",headers:{Authorization:"Bearer "+bearer(mint.data.token)}},{fetcher,ms:remaining(15000)});
  if(r.status===409)return {status:"duplicate"};
  if(r.status!==200)return {status:"unavailable"};
  return {status:"accepted",queries:await validateReceivedReport(r.data,{slot,clock,deadline})};
 }catch{return {status:"unavailable"};}
}
