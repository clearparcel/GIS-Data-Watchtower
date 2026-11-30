// PRIVATE STAGING ONLY. No scheduling, credential discovery, real notifications,
// descriptor creation, policy activation, or production metric namespace.
import {renderMetrics} from "./managed-monitor-draft.mjs";
const PREFIX="custom.googleapis.com/watchtower/edge_monitor_test_v1/";
const MAX_BYTES=16384;
const tokenPattern=/^[\x21-\x7e]{1,8192}$/;
function project(x){if(typeof x!=="string"||!/^[a-z][a-z0-9-]{4,28}[a-z0-9]$/.test(x))throw Error("invalid project");return x;}
function safeToken(x){if(typeof x!=="string"||!tokenPattern.test(x))throw Error("explicit staging authorization required");return x;}
function cancel(x){try{x?.cancel()?.catch(()=>{});}catch{}}
function abortable(promise,signal){
 return new Promise((resolve,reject)=>{
  const abort=()=>reject(Error("deadline"));
  signal.addEventListener("abort",abort,{once:true});
  Promise.resolve(promise).then(v=>{signal.removeEventListener("abort",abort);resolve(v);},
    e=>{signal.removeEventListener("abort",abort);reject(e);});
  if(signal.aborted){signal.removeEventListener("abort",abort);abort();}
 });
}
async function emptySuccess(response,signal){
 if(response.status!==200&&response.status!==204){cancel(response.body);return false;}
 if(!response.body)return true;
 const r=response.body.getReader(),chunks=[];let size=0;
 try{
  while(true){const {done,value}=await abortable(r.read(),signal);if(done)break;
   size+=value.byteLength;if(size>MAX_BYTES)throw Error("response bound");chunks.push(value);}
  const bytes=new Uint8Array(size);let at=0;
  for(const c of chunks){bytes.set(c,at);at+=c.byteLength;}
  const raw=new TextDecoder("utf-8",{fatal:true}).decode(bytes).trim();
  if(!raw)return true;
  const parsed=JSON.parse(raw);
  return !!parsed&&typeof parsed==="object"&&!Array.isArray(parsed)&&Object.keys(parsed).length===0;
 }catch(e){cancel(r);throw e;}finally{r.releaseLock();}
}
async function post(fetcher,url,batch,token,deadlineMs){
 const controller=new AbortController(),signal=controller.signal;
 const timer=setTimeout(()=>controller.abort(),deadlineMs);
 try{
  const pending=Promise.resolve(fetcher(url,{method:"POST",redirect:"error",cache:"no-store",
    headers:{Authorization:"Bearer "+token,"Content-Type":"application/json"},body:JSON.stringify(batch),signal}));
  pending.then(r=>{if(signal.aborted)cancel(r?.body);},()=>{});
  const response=await abortable(pending,signal);
  if(response.status!==200&&response.status!==204){
   cancel(response.body);
   // An API rejection can still contain partial writes. Never retry or
   // assert no state points were written.
   return {status:"not_confirmed",httpStatus:response.status};
  }
  return {status:await emptySuccess(response,signal)?"accepted":"not_confirmed",httpStatus:response.status};
 }catch{return {status:"not_confirmed"};}finally{clearTimeout(timer);}
}
export async function submitIsolatedMetrics(findings,{projectId,now,googleToken,
 confirmIsolatedWrite=false,fetcher=fetch,deadlineMs=12000,absoluteDeadline=Infinity,clock=Date.now}={}){
 const p=project(projectId);
 if(!Number.isSafeInteger(deadlineMs)||deadlineMs<1||deadlineMs>12000)throw Error("invalid deadline");
 const batches=renderMetrics(findings,{project:p,scope:"isolated",now});
 const state=batches.stateBatch.timeSeries,heartbeat=batches.heartbeatBatch.timeSeries;
 if(!state.length)return {mode:"disabled",statePoints:0,heartbeatPoints:0};
 if(state.length<6||state.length>12||heartbeat.length!==1)throw Error("invalid metric batch");
 for(const x of [...state,...heartbeat]){
  if(!x.metric.type.startsWith(PREFIX)||x.resource.type!=="global"||x.resource.labels.project_id!==p)throw Error("isolated scope mismatch");
 }
 if(confirmIsolatedWrite!==true)return {mode:"preview_only",statePoints:state.length,heartbeatPoints:heartbeat.length};
 const token=safeToken(googleToken),url="https://monitoring.googleapis.com/v3/projects/"+p+"/timeSeries";
 const remaining=()=>Math.min(deadlineMs,absoluteDeadline-clock());
 if(remaining()<1)return {mode:"isolated_write",state:{status:"not_attempted"},heartbeat:{status:"not_attempted"},statePoints:0,heartbeatPoints:0};
 const a=await post(fetcher,url,batches.stateBatch,token,remaining());
 if(a.status!=="accepted")return {mode:"isolated_write",state:a,heartbeat:{status:"not_attempted"},statePoints:state.length,heartbeatPoints:0};
 if(remaining()<1)return {mode:"isolated_write",state:a,heartbeat:{status:"not_attempted"},statePoints:state.length,heartbeatPoints:0};
 const b=await post(fetcher,url,batches.heartbeatBatch,token,remaining());
 return {mode:"isolated_write",state:a,heartbeat:b,statePoints:state.length,heartbeatPoints:1};
}
