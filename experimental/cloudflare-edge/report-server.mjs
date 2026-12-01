// Isolated Cloud Run service. Platform IAM must require the dedicated
// Scheduler caller; this is not an alternate public authentication mechanism.
import http from "node:http";
import {pathToFileURL} from "node:url";
import {runSample,validateCollectorScope} from "./report-collector.mjs";
import {boundedJson} from "./report-auth.mjs";
const META="http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token";
export function config(env){
 if(!["true","false"].includes(env.MONITOR_ACTIVE))throw Error("explicit active state");
 if(env.MONITOR_ACTIVE==="false")return {active:false};
 if(env.MONITOR_ENV!=="staging")throw Error("isolated environment required");
 const n=x=>{if(!/^[1-9][0-9]{0,4}$/.test(x??""))throw Error("number");return Number(x);};
 const project=env.MONITOR_PROJECT,location=env.MONITOR_LOCATION;
 if(!/^[a-z][a-z0-9-]{4,28}[a-z0-9]$/.test(project??"")||!/^[a-z][a-z0-9-]{1,39}$/.test(location??"")||
 !/^[A-Za-z0-9_-]{1,128}$/.test(env.COLLECTION_JOB??""))throw Error("scheduler configuration");
 if(!["true","false"].includes(env.MONITOR_WRITE))throw Error("explicit write state");
 const scope={active:true,environment:"staging",collectorProject:project,
  project:env.OBSERVATION_PROJECT,location:env.OBSERVATION_LOCATION,job:env.REFRESH_JOB,
  schedulerJob:"projects/"+project+"/locations/"+location+"/jobs/"+env.COLLECTION_JOB,
  observation:{bucket:env.OBSERVATION_BUCKET,object:env.OBSERVATION_OBJECT},
  healthUrl:env.HEALTH_URL,maxPublicationAgeSeconds:n(env.HEALTH_MAX_AGE),
  reportEndpoint:env.REPORT_ENDPOINT,reportCallerEmail:env.REPORT_CALLER_EMAIL,
  minuteLimit:n(env.MINUTE_LIMIT),dayLimit:n(env.DAY_LIMIT),write:env.MONITOR_WRITE==="true"};
 validateCollectorScope(scope);
 return scope;
}
export async function runtimeToken(fetcher=fetch){
 const r=await boundedJson(META,{method:"GET",headers:{"Metadata-Flavor":"Google"}},{fetcher,ms:3500,max:16384});
 if(r.status!==200||typeof r.data?.access_token!=="string"||r.data.token_type?.toLowerCase()!=="bearer"||
 !Number.isFinite(r.data.expires_in)||r.data.expires_in<60)throw Error("metadata unavailable");
 return r.data.access_token;
}
export function createHandler(scope,{clock=Date.now,fetcher=fetch,run=runSample}={}){
 let inFlight=false,lastSlot=-1;
 return async(req,res)=>{
  const send=(status,data)=>{res.writeHead(status,{"Content-Type":"application/json","Cache-Control":"no-store"});res.end(JSON.stringify(data));};
  if(req.method!=="POST"||req.url!=="/v1/collect"||req.headers["transfer-encoding"]!==undefined||
   (req.headers["content-length"]!==undefined&&req.headers["content-length"]!=="0"))return send(404,{status:"denied"});
  if(!scope.active)return send(200,{status:"disabled"});
  const time=req.headers["x-cloudscheduler-scheduletime"],job=req.headers["x-cloudscheduler-jobname"];
  let scheduledAt=typeof time==="string"&&/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,9})?Z$/.test(time)?Date.parse(time):NaN;
  // Date.parse normalizes some impossible calendar dates; require the same UTC components.
  if(Number.isSafeInteger(scheduledAt)&&new Date(scheduledAt).toISOString().slice(0,19)!==time.slice(0,19))scheduledAt=NaN;
  const now=clock(),slot=Math.floor(now/300000);
  if(job!==scope.schedulerJob||!Number.isSafeInteger(scheduledAt)||Math.floor(scheduledAt/300000)!==slot||
   scheduledAt>now||now-scheduledAt>120000)return send(400,{status:"invalid_schedule"});
  if(inFlight||slot<=lastSlot)return send(409,{status:"duplicate"});
  inFlight=true;lastSlot=slot;
  try{
   const result=await run(scope,{scheduledAt,clock,fetcher,getGoogleToken:()=>runtimeToken(fetcher),confirmIsolatedWrite:scope.write});
   // No raw observations, response bodies, token details or service IDs.
   const ok=result.status==="sample"&&(!scope.write||result.write?.heartbeat?.status==="accepted");
   const findings=scope.write?undefined:result.findings?.filter(f=>f.id==="scheduler"||f.id==="health");
   return send(ok?200:result.status==="duplicate"?409:503,{status:result.status,reportStatus:result.reportStatus,findings,metricConfirmed:scope.write?ok:undefined});
  }catch{return send(503,{status:"failed"});}
  finally{inFlight=false;}
 };
}
if(process.argv[1]&&import.meta.url===pathToFileURL(process.argv[1]).href){
 const scope=config(process.env);
 const server=http.createServer({requestTimeout:35000,headersTimeout:5000,maxHeaderSize:16384},createHandler(scope));
 server.listen(Number(process.env.PORT??8080),"0.0.0.0");
}
