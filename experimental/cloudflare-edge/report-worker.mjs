import {verifyReportToken} from "./report-auth.mjs";
import {collectKeyless} from "./monitor-keyless.mjs";
const reply=(code,data)=>Response.json(data,{status:code,headers:{"Cache-Control":"no-store"}});
async function emptyReportBody(request){
 // Workerd exposes even a zero-length HTTP POST as a readable stream.
 // Require unambiguous framing and verify EOF, never trust a header alone.
 const length=request.headers.get("content-length");
 if(request.headers.has("transfer-encoding")||(length!==null&&length!=="0"))return false;
 if(request.body===null)return true;
 if(length!=="0")return false;
 let reader,timer;
 try{
  reader=request.body.getReader();
  const first=await Promise.race([reader.read(),new Promise(resolve=>{timer=setTimeout(()=>resolve(null),250);})]);
  return first?.done===true;
 }catch{return false;}
 finally{
  clearTimeout(timer);
  if(reader){
   try{void reader.cancel().catch(()=>{});}catch{}
   try{reader.releaseLock();}catch{}
  }
 }
}
export class ReportSlot {
 constructor(state){this.state=state;}
 async fetch(request){
  if(request.method!=="POST"||new URL(request.url).pathname!=="/reserve")return reply(404,{});
  const slot=Number(request.headers.get("x-report-slot"));
  if(!Number.isSafeInteger(slot)||slot!==Math.floor(Date.now()/300000))return reply(409,{});
  const ok=await this.state.storage.transaction(async tx=>{
   const prior=await tx.get("slot");
   if(prior!==undefined&&(!Number.isSafeInteger(prior)||prior>=slot))return false;
   await tx.put("slot",slot);return true;
  });
  return reply(ok?200:409,{});
 }
}
export async function report(request,env,{clock=Date.now,fetcher=fetch}={}){
 const u=new URL(request.url);
 if(request.method!=="POST"||u.pathname!=="/v1/report"||u.search||!await emptyReportBody(request))return reply(404,{});
 if(env.REPORT_ACTIVE!=="true")return reply(503,{});
 const auth=request.headers.get("authorization")??"";
 if(!auth.startsWith("Bearer ")||auth.length>8199)return reply(401,{});
 try{
  // Apply per-source pre-auth rate limit; never record address or token.
  const ip=request.headers.get("CF-Connecting-IP");
  if(!ip||!(await env.REPORT_LIMIT.limit({key:ip})).success)return reply(429,{});
 }catch{return reply(503,{});}
 let slot;
 try{slot=await verifyReportToken(auth.slice(7),env,{clock,fetcher});}catch{return reply(401,{});}
 try{
  const stub=env.REPORT_SLOT.get(env.REPORT_SLOT.idFromName("staging-v1"));
  const r=await stub.fetch("https://internal.invalid/reserve",{method:"POST",headers:{"x-report-slot":String(slot)}});
  if(r.status!==200)return reply(r.status===409?409:503,{});
  const started=clock();
  if(Math.floor(started/300000)!==slot)return reply(409,{});
  const data=await collectKeyless({active:true,edgeDataset:env.EDGE_DATASET,refreshDataset:env.REFRESH_DATASET},{binding:env.ANALYTICS_SQL,clock});
  return reply(200,{version:1,scope:"staging",slot,started_at:new Date(started).toISOString(),queries:data.queries});
 }catch{return reply(503,{});}
}
export default {fetch:report};
