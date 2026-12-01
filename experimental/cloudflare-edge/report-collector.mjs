// Staging-only collection orchestration; runtime credentials are injected.
// A single slot uses a canonical timestamp so replay cannot overwrite a sample.
import {pullReport,validateReportTarget} from "./report-client.mjs";
import {collectIndependent,validateIndependentScope} from "./monitor-collector.mjs";
import {evaluate,validateMonitorLimits} from "./monitor.mjs";
import {submitIsolatedMetrics} from "./managed-monitor-transport.mjs";
// Validate both branches and evaluator limits before retrieving runtime credentials.
export function validateCollectorScope(scope){
 if(typeof scope?.active!=="boolean")throw Error("explicit active state");
 if(!scope.active)return;
 if(scope.environment!=="staging")throw Error("isolated scope required");
 validateIndependentScope(scope);
 const {email}=validateReportTarget({endpoint:scope.reportEndpoint,callerEmail:scope.reportCallerEmail});
 if(!/^[a-z][a-z0-9-]{4,28}[a-z0-9]$/.test(scope.collectorProject??"")||
  email.split("@")[1]!==scope.collectorProject+".iam.gserviceaccount.com")throw Error("caller project mismatch");
 validateMonitorLimits(scope.minuteLimit,scope.dayLimit);
}
export async function runSample(scope,{getGoogleToken,clock=Date.now,fetcher=fetch,confirmIsolatedWrite=false,scheduledAt}={}){
 if(typeof scope?.active!=="boolean")throw Error("explicit active state");
 if(!scope.active)return {status:"disabled"};
 if(scope.environment!=="staging")throw Error("isolated scope required");
 const started=clock(),slot=Math.floor(started/300000),deadline=started+30000;
 if(!Number.isSafeInteger(scheduledAt)||Math.floor(scheduledAt/300000)!==slot||scheduledAt>started||started-scheduledAt>120000)return {status:"stale_schedule"};
 validateCollectorScope(scope);
 if(typeof getGoogleToken!=="function")throw Error("runtime credential provider required");
 let token,timer;
 try{
  token=await Promise.race([Promise.resolve().then(getGoogleToken),new Promise((_,reject)=>{timer=setTimeout(()=>reject(Error("deadline")),4000);})]);
 }catch{return {status:"credential_unavailable"};}finally{clearTimeout(timer);}
 if(typeof token!=="string"||!/^[A-Za-z0-9_.~-]{1,8192}$/.test(token))return {status:"credential_unavailable"};
 const remaining=Math.min(12000,deadline-clock());
 if(remaining<1)return {status:"deadline"};
 const [remote,independent]=await Promise.all([
  pullReport({endpoint:scope.reportEndpoint,callerEmail:scope.reportCallerEmail,googleToken:token,slot},{fetcher,clock,deadline:Math.min(started+22000,deadline-4000)}),
  collectIndependent(scope,{googleToken:token,fetcher,clock,timeoutMs:remaining})
 ]);
 const now=clock();
 if(now>=deadline||Math.floor(now/300000)!==slot)return {status:"deadline"};
 if(remote.status==="duplicate")return {status:"duplicate"};
 const findings=evaluate({active:true,queries:remote.queries??{},...independent},{now:new Date(now).toISOString(),minuteLimit:scope.minuteLimit,dayLimit:scope.dayLimit});
 const write=await submitIsolatedMetrics(findings,{projectId:scope.collectorProject,now:new Date(slot*300000).toISOString(),googleToken:token,confirmIsolatedWrite,fetcher,deadlineMs:Math.min(12000,deadline-now),absoluteDeadline:deadline,clock});
 return {status:"sample",reportStatus:remote.status,findings:findings.map(({id,status})=>({id,status})),write};
}
