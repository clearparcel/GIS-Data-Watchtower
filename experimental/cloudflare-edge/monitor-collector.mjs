// Read-only, bounded collector for a single explicitly configured deployment.
// Authentication is injected by the caller; never log response bodies or errors.
import {readSchedulerObservation,validateSchedulerScope} from "./scheduler-observation.mjs";
import {makeObservationStore,validateObservationLocation} from "./scheduler-observation-store.mjs";
const MAX_BYTES=262144,ATTEMPT="type.googleapis.com/google.cloud.scheduler.logging.AttemptFinished";
const tokenPattern=/^[\x21-\x7e]+$/;
function identifier(value,pattern){if(typeof value!=="string"||!pattern.test(value))throw Error("invalid scope");return value;}
function checkedScope(c){
  if(typeof c?.active!=="boolean")throw Error("explicit active state required");
  if(!c.active)return {active:false};
  const account=identifier(c.account,/^[a-f0-9]{32}$/);
  const dataset=x=>identifier(x,/^[A-Za-z_][A-Za-z0-9_]{0,63}$/);
  const edge=dataset(c.edgeDataset),refresh=dataset(c.refreshDataset);
  if(edge===refresh)throw Error("separate datasets required");
  const project=identifier(c.project,/^[a-z][a-z0-9-]{4,28}[a-z0-9]$/);
  const location=identifier(c.location,/^[a-z][a-z0-9-]{1,39}$/);
  const job=identifier(c.job,/^[A-Za-z0-9_-]{1,128}$/);
  const u=new URL(c.healthUrl);
  if(u.protocol!=="https:"||u.username||u.password||u.port||u.pathname!=="/healthz"||
    u.search||u.hash||!/^[a-z0-9.-]+$/.test(u.hostname)||!u.hostname.includes(".")||
    u.href!==c.healthUrl)throw Error("invalid health URL");
  const maxAge=c.maxPublicationAgeSeconds;
  if(!Number.isSafeInteger(maxAge)||maxAge<60||maxAge>86400)throw Error("invalid freshness limit");
  return {active:true,account,edge,refresh,project,location,job,healthUrl:u.href,maxAge};
}
function token(x){return identifier(x,tokenPattern);}
function time(value){
  if(typeof value!=="string"||!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?Z$/.test(value))throw Error("invalid time");
  const t=Date.parse(value);
  if(!Number.isFinite(t)||new Date(t).toISOString().slice(0,19)!==value.slice(0,19))throw Error("invalid time");
  return t;
}
function stamp(clock){
  const n=clock();if(!Number.isSafeInteger(n)||n<0)throw Error("invalid clock");return new Date(n).toISOString();
}
function abortable(promise,signal){
  return new Promise((resolve,reject)=>{
    const abort=()=>reject(Error("request deadline"));
    const clean=()=>signal.removeEventListener("abort",abort);
    signal.addEventListener("abort",abort,{once:true});
    Promise.resolve(promise).then(v=>{clean();resolve(v);},e=>{clean();reject(e);});
    if(signal.aborted){clean();abort();}
  });
}
function cancel(stream){try{stream?.cancel().catch(()=>{});}catch{}}
async function body(response,signal){
  if(!response.body)throw Error("missing body");
  const reader=response.body.getReader(),chunks=[];let count=0;
  try{
    while(true){const {done,value}=await abortable(reader.read(),signal);if(done)break;
      count+=value.byteLength;if(count>MAX_BYTES)throw Error("response bound");
      chunks.push(value);
    }
  }catch(e){cancel(reader);throw e;}finally{reader.releaseLock();}
  const bytes=new Uint8Array(count);let at=0;
  for(const part of chunks){bytes.set(part,at);at+=part.byteLength;}
  return JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(bytes));
}
async function request(fetcher,url,options,timeoutMs){
  const controller=new AbortController(),signal=controller.signal;
  const timer=setTimeout(()=>controller.abort(),timeoutMs);
  try{
    const pending=Promise.resolve(fetcher(url,{...options,redirect:"error",cache:"no-store",signal}));
    // A nonconforming transport that returns late must not retain its body.
    pending.then(r=>{if(signal.aborted)cancel(r?.body);},()=>{});
    const response=await abortable(pending,signal);
    if(response.status!==200){cancel(response.body);return {status:response.status,data:null};}
    try{return {status:200,data:await body(response,signal)};}
    catch(e){if(signal.aborted)throw e;return {status:200,data:null};}
  }finally{clearTimeout(timer);}
}
function queries(s){
  const a=" FROM "+s.edge+" WHERE timestamp > NOW() - INTERVAL ";
  return {
    minute:"SELECT double4, max(double2), sum(double1 * _sample_interval)"+a+"'1' HOUR AND index1 = 'admission-v1' GROUP BY double4 LIMIT 65",
    day:"SELECT double5, max(double3)"+a+"'2' DAY AND index1 = 'admission-v1' GROUP BY double5 LIMIT 4",
    results:"SELECT blob1, sum(double1 * _sample_interval) AS estimated_count"+a+"'15' MINUTE AND index1 = 'public-result-v1' GROUP BY blob1 LIMIT 16",
    rotation:"SELECT blob2, max(timestamp) AS last_new_rotation FROM "+s.refresh+" WHERE timestamp > NOW() - INTERVAL '1' DAY AND index1 = 'refresh-v1' AND blob1 = 'object_rotation' AND blob2 = 'accepted' GROUP BY blob2 LIMIT 1"
  };
}
const FIELDS={minute:["double4","max(double2)"],day:["double5","max(double3)"],results:["blob1","estimated_count"],rotation:["blob2","last_new_rotation"]};
const LABELS=new Set(["ip_limited","global_limited","admission_unavailable","origin_auth_denied","origin_redirect","origin_unavailable","upstream_2xx","upstream_304","upstream_4xx","upstream_5xx","upstream_other"]);
function projectedValue(key,field,value){
  if(key==="rotation"){
    if(field==="blob2"&&value==="accepted")return value;
    if(field==="last_new_rotation"&&typeof value==="string"&&/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$/.test(value)){
      time(value.replace(" ","T")+"Z");return value;
    }
  }else if(key==="results"){
    if(field==="blob1"&&LABELS.has(value))return value;
    if(field==="estimated_count"&&typeof value==="number"&&Number.isFinite(value)&&value>0)return value;
  }else if(Number.isSafeInteger(value)&&value>=0)return value;
  throw Error("invalid projected value");
}
async function collectQuery(s,key,sql,cf,fetcher,clock,timeoutMs){
  try{
    const response=await request(fetcher,"https://api.cloudflare.com/client/v4/accounts/"+s.account+"/analytics_engine/sql",
      {method:"POST",headers:{"Authorization":"Bearer "+token(cf),"Content-Type":"text/plain"},body:sql},timeoutMs);
    if(response.status!==200)throw Error("query failed");
    const r=response.data,limit={minute:65,day:4,results:16,rotation:2}[key];
    if(!Array.isArray(r?.data)||r.rows!==r.data.length||r.rows>=limit)throw Error("incomplete data");
    // Project exact expected fields. Do not persist unrecognized metadata.
    const data=r.data.map(row=>{
      if(!row||typeof row!=="object"||Array.isArray(row))throw Error("invalid row");
      return Object.fromEntries(FIELDS[key].map(f=>{
        return [f,projectedValue(key,f,row[f])];
      }));
    });
    return {ok:true,read_at:stamp(clock),rows:data.length,data};
  }catch{return {ok:false};}
}
async function collectScheduler(s,google,fetcher,clock,timeoutMs){
  try{
    const start=new Date(clock()-3600000).toISOString();
    const scope="resource.type = \"cloud_scheduler_job\" AND resource.labels.project_id = \""+s.project+"\" AND resource.labels.location = \""+s.location+"\" AND resource.labels.job_id = \""+s.job+"\" AND jsonPayload.@type = \""+ATTEMPT+"\" AND timestamp >= \""+start+"\"";
    const response=await request(fetcher,"https://logging.googleapis.com/v2/entries:list",{method:"POST",
      headers:{"Authorization":"Bearer "+token(google),"Content-Type":"application/json"},
      body:JSON.stringify({resourceNames:[s.logView??("projects/"+s.project)],filter:scope,orderBy:"timestamp desc",pageSize:20})},timeoutMs);
    if(response.status!==200||!response.data||typeof response.data!=="object"||Array.isArray(response.data))throw Error("log query failed");
    const r=response.data,entries=r.entries??[];
    if(r.nextPageToken||!Array.isArray(entries)||entries.length>=20)throw Error("log query incomplete");
    const data=entries.map(e=>{
      const labels=e.resource?.labels,p=e.jsonPayload;
      if(e.resource?.type!=="cloud_scheduler_job"||labels?.project_id!==s.project||labels?.location!==s.location||
        labels?.job_id!==s.job||p?.["@type"]!==ATTEMPT||p.jobName!=="projects/"+s.project+"/locations/"+s.location+"/jobs/"+s.job)
        throw Error("scope mismatch");
      const code=typeof p.debugInfo==="string"?p.debugInfo.match(/Original HTTP response code number = ([1-5][0-9]{2})(?![0-9])/g):null;
      if(!code||code.length!==1)throw Error("missing or ambiguous HTTP evidence");
      const finished=time(e.timestamp);
      if(finished<Date.parse(start)||finished>clock())throw Error("attempt outside observation window");
      return {finished_at:new Date(finished).toISOString(),http_status:Number(code[0].slice(-3))};
    });
    return {ok:true,read_at:stamp(clock),data};
  }catch{return {ok:false};}
}
async function collectHealth(s,fetcher,clock,timeoutMs){
  try{
    const response=await request(fetcher,s.healthUrl,{method:"GET",headers:{"Accept":"application/json"}},timeoutMs);
    const checked_at=stamp(clock);
    if(response.status!==200)return {checked_at,status:response.status,body_ok:false};
    let valid=false;
    try{
      const h=response.data,at=Date.parse(checked_at);
      // Publication timestamps from the app carry +00:00 (microseconds possible).
      const published=time(typeof h.public_published_at==="string"?h.public_published_at.replace(/\+00:00$/,"Z"):null);
      const age=h.age_seconds;
      valid=h.status==="ok"&&h.directory_status==="available"&&Number.isSafeInteger(age)&&age>=0&&age<=s.maxAge&&
        published<=at&&at-published<=s.maxAge*1000&&Math.abs((at-published)/1000-age)<=30;
    }catch{/* malformed HTTP 200 is not healthy */}
    return {checked_at,status:200,body_ok:valid};
  }catch{return null;}
}
export async function collect(scope,{cfToken,googleToken,fetcher=fetch,clock=Date.now,timeoutMs=12000}={}){
  const s=checkedScope(scope);
  if(!s.active)return {active:false};
  if(!Number.isSafeInteger(timeoutMs)||timeoutMs<1||timeoutMs>12000)throw Error("invalid request deadline");
  const q=queries(s),keys=Object.keys(q);
  const result=await Promise.all([...keys.map(k=>collectQuery(s,k,q[k],cfToken,fetcher,clock,timeoutMs)),collectScheduler(s,googleToken,fetcher,clock,timeoutMs),collectHealth(s,fetcher,clock,timeoutMs)]);
  return {active:true,queries:Object.fromEntries(keys.map((k,i)=>[k,result[i]])),scheduler:result[4],health:result[5]};
}

// Pure validation shared by startup and the hosted keyless collector.
export function validateIndependentScope(scope){
 if(typeof scope?.active!=="boolean")throw Error("explicit active state required");
 if(!scope.active)return {active:false};
 const scheduler=validateSchedulerScope(scope);
 const observation=validateObservationLocation(scope.observation??{});
 const u=new URL(scope.healthUrl);
 if(u.protocol!=="https:"||u.username||u.password||u.port||u.pathname!=="/healthz"||u.search||u.hash||u.href!==scope.healthUrl)throw Error("invalid health URL");
 const maxAge=scope.maxPublicationAgeSeconds;
 if(!Number.isSafeInteger(maxAge)||maxAge<60||maxAge>86400)throw Error("invalid freshness limit");
 return {active:true,scheduler,observation,healthUrl:u.href,maxAge};
}
async function readHostedScheduler(s,googleToken,fetcher,clock,timeoutMs){
 try{
  const store=makeObservationStore(s.observation,googleToken,{fetcher,clock,ms:timeoutMs});
  return readSchedulerObservation(await store.read(),s.scheduler,clock());
 }catch{return {ok:false};}
}
// Hosted keyless collector uses the sanitized object and has no Logging grants.
export async function collectIndependent(scope,{googleToken,fetcher=fetch,clock=Date.now,timeoutMs=12000}={}){
 const s=validateIndependentScope(scope);
 if(!s.active)return {};
 if(!Number.isSafeInteger(timeoutMs)||timeoutMs<1||timeoutMs>12000)throw Error("invalid request deadline");
 const [scheduler,health]=await Promise.all([readHostedScheduler(s,googleToken,fetcher,clock,timeoutMs),collectHealth(s,fetcher,clock,timeoutMs)]);
 return {scheduler,health};
}
