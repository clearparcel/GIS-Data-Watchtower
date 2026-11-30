// Private staging adapter; no token, arbitrary SQL, persistence, or notification delivery.
// Uses the new Analytics SQL sampling-aware dialect, retaining existing evaluator semantics.
import {evaluate,planTransitions} from "./monitor.mjs";
import {renderMetrics} from "./managed-monitor-draft.mjs";
const MIN=60000,DAY=86400000;
const KEYS=["minute","day","results","rotation"];
const LIMITS={minute:65,day:4,results:16,rotation:2};
const LABELS=new Set(["ip_limited","global_limited","admission_unavailable","origin_auth_denied","origin_redirect","origin_unavailable","upstream_2xx","upstream_304","upstream_4xx","upstream_5xx","upstream_other"]);
function dataset(v){if(typeof v!=="string"||!/^[A-Za-z_][A-Za-z0-9_]{0,63}$/.test(v))throw Error("invalid dataset");return "events.analyticsEngine."+v;}
function clockValue(clock){const v=clock();if(!Number.isSafeInteger(v)||v<2*DAY||v>8640000000000000)throw Error("invalid clock");return v;}
function number(v,integer=false){
 if(typeof v==="string"&&/^(?:0|[1-9]\d{0,15})(?:\.\d{1,12})?$/.test(v))v=Number(v);
 if(typeof v!=="number"||!Number.isFinite(v)||v<0||v>Number.MAX_SAFE_INTEGER||(integer&&!Number.isSafeInteger(v)))throw Error("invalid metric");
 return v;
}
function utc(v){
 if(typeof v!=="string"||!/^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?(?:Z|\+00:00)?$/.test(v))throw Error("invalid timestamp");
 const s=v.replace(" ","T").replace(/\+00:00$/,"").replace(/Z$/,"")+"Z";
 const t=Date.parse(s);
 if(!Number.isFinite(t)||new Date(t).toISOString().slice(0,19)!==s.slice(0,19))throw Error("invalid timestamp");
 return new Date(t).toISOString();
}
export function fixedQueries(scope,now){
 if(typeof scope?.active!=="boolean")throw Error("explicit active flag required");
 if(!scope.active)return {};
 const edge=dataset(scope.edgeDataset),refresh=dataset(scope.refreshDataset);
 if(edge===refresh)throw Error("separate datasets required");
 const end=new Date(now).toISOString();
 const where=" WHERE timestamp >= $start AND timestamp < $end AND ";
 const q=(query,age)=>({query,params:{start:new Date(now-age).toISOString(),end}});
 return {
  minute:q("SELECT double4 AS bucket, APPROX_MAX(double2) AS units FROM "+edge+where+"index1 = 'admission-v1' GROUP BY double4 LIMIT 65",60*MIN),
  day:q("SELECT double5 AS bucket, APPROX_MAX(double3) AS units FROM "+edge+where+"index1 = 'admission-v1' GROUP BY double5 LIMIT 4",2*DAY),
  results:q("SELECT blob1 AS category, SUM(double1) AS estimated_count FROM "+edge+where+"index1 = 'public-result-v1' GROUP BY blob1 LIMIT 16",15*MIN),
  rotation:q("SELECT blob2 AS category, APPROX_MAX(timestamp) AS last_new_rotation FROM "+refresh+where+"index1 = 'refresh-v1' AND blob1 = 'object_rotation' AND blob2 = 'accepted' GROUP BY blob2 LIMIT 1",DAY)
 };
}
export function projectQuery(key,r,readAt){
 if(!KEYS.includes(key)||!Array.isArray(r?.data)||!Number.isSafeInteger(r.rows)||r.rows!==r.data.length||r.rows>=LIMITS[key]||r.nextPageToken||r.next_page_token||r.cursor||r.has_more||r.truncated)throw Error("incomplete query");
 const groups=new Set();
 const data=r.data.map(x=>{
  if(!x||typeof x!=="object"||Array.isArray(x))throw Error("invalid row");
  let v,k;
  if(key==="minute"||key==="day"){
   k=number(x.bucket,true);
   const value=number(x.units,true);
   if(value<1||value>(key==="minute"?600:40000))throw Error("invalid counter");
   v=key==="minute"?{double4:k,"max(double2)":value}:{double5:k,"max(double3)":value};
  }else if(key==="results"){
   k=x.category;if(!LABELS.has(k))throw Error("unexpected result label");
   const count=number(x.estimated_count);if(count<=0)throw Error("invalid estimated count");
   v={blob1:k,estimated_count:count};
  }else{
   k=x.category;if(k!=="accepted")throw Error("invalid rotation label");
   v={blob2:k,last_new_rotation:utc(x.last_new_rotation)};
  }
  if(groups.has(k))throw Error("duplicate group");groups.add(k);return v;
 });
 return {ok:true,read_at:utc(readAt),rows:data.length,data};
}
async function queryOnce(binding,key,query,clock,deadlineMs,started){
 let timer;
 try{
  if(typeof binding?.query!=="function")throw Error("binding unavailable");
  const r=await Promise.race([
   Promise.resolve().then(()=>binding.query(query)),
   new Promise((_,reject)=>{timer=setTimeout(()=>reject(Error("deadline")),deadlineMs);})
  ]);
  const t=clockValue(clock);
  if(t<started)throw Error("clock moved backward");
  return projectQuery(key,r,new Date(t).toISOString());
 }catch{return {ok:false};}finally{clearTimeout(timer);}
}
export async function collectKeyless(scope,{binding,clock=Date.now,deadlineMs=12000}={}){
 if(typeof scope?.active!=="boolean")throw Error("explicit active flag required");
 if(!scope.active)return {active:false};
 if(!Number.isSafeInteger(deadlineMs)||deadlineMs<1||deadlineMs>12000)throw Error("invalid deadline");
 const started=clockValue(clock),q=fixedQueries(scope,started);
 const all=await Promise.all(KEYS.map(key=>queryOnce(binding,key,q[key],clock,deadlineMs,started)));
 return {active:true,queries:Object.fromEntries(KEYS.map((k,i)=>[k,all[i]]))};
}
// Only internal, already sanitized scheduler and health evidence may be combined.
// A diagnostic simulation is not a real active deployment.
export function evaluateKeyless(snapshot,{scheduler,health,now,minuteLimit,dayLimit,prior={},project}={}){
 if(typeof snapshot?.active!=="boolean")throw Error("explicit active flag required");
 const findings=evaluate({...snapshot,scheduler,health},{now,minuteLimit,dayLimit});
 const transition=planTransitions(findings,prior);
 const metrics=renderMetrics(findings,{project,scope:"isolated",now});
 return {mode:"preview_only_no_writes",findings,...transition,metrics};
}
