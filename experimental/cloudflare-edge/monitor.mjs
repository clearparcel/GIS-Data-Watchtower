// Pure alert evaluation over sanitized observations. No network or persistence.
const SIGNALS=["minute_budget","day_budget","edge_responses","new_rotation","scheduler","health"];
const PROBLEM=new Set(["warning","critical","unknown"]);
const STATES=new Set(["warning","critical","unknown","ok","observed_below","disabled"]);
const RESULTS=new Set(["ip_limited","global_limited","admission_unavailable","origin_auth_denied",
  "origin_redirect","origin_unavailable","upstream_2xx","upstream_304","upstream_4xx","upstream_5xx","upstream_other"]);
const BAD=new Set(["ip_limited","global_limited","admission_unavailable","origin_auth_denied",
  "origin_redirect","origin_unavailable","upstream_5xx","upstream_other"]);
const MINUTE=60000,DAY=86400000;
function utc(value){
  if(typeof value!=="string")throw Error("invalid UTC timestamp");
  const iso=/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$/.test(value)?value.replace(" ","T")+"Z":value;
  if(!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,3})?Z$/.test(iso))throw Error("invalid UTC timestamp");
  const t=Date.parse(iso);
  if(!Number.isFinite(t)||new Date(t).toISOString().slice(0,19)!==iso.slice(0,19))throw Error("invalid UTC timestamp");
  return t;
}
function bounded(n,min,max){return Number.isSafeInteger(n)&&n>=min&&n<=max;}
function dense(items){
  for(let i=0;i<items.length;i++)if(!Object.hasOwn(items,i))return false;
  return true;
}
export function validateMonitorLimits(minuteLimit=300,dayLimit=25000){
  if(!bounded(minuteLimit,1,600)||!bounded(dayLimit,minuteLimit,40000))throw Error("invalid monitor configuration");
}
function fresh(value,now,maxAge){
  const t=utc(value);
  if(t>now||now-t>maxAge)throw Error("stale observation");
  return t;
}
function rows(q,now,limit){
  if(!q||q.ok!==true)throw Error("query unavailable");
  fresh(q.read_at,now,5*MINUTE);
  if(!Array.isArray(q.data)||q.data.length>=limit||q.rows!==q.data.length||!dense(q.data))throw Error("query incomplete");
  return q.data;
}
function unique(items,key){
  if(new Set(items.map(r=>r[key])).size!==items.length)throw Error("duplicate group");
  return items;
}
function signal(id,status,value){
  return value===undefined?{id,status}:{id,status,observed:value};
}
function safe(id,fn){try{return fn();}catch{return signal(id,"unknown");}}
function budgets(id,q,now,limit,minute){
  const bucket=minute?"double4":"double5",max=minute?"max(double2)":"max(double3)";
  const list=unique(rows(q,now,minute?65:4),bucket);
  const current=Math.floor(now/(minute?MINUTE:DAY));
  for(const r of list){
    if(!bounded(r[bucket],0,current)||!bounded(r[max],1,minute?600:40000))
      throw Error("invalid counter");
  }
  // Latest five completed minutes after two-minute ingestion allowance.
  const last=Math.floor((now-2*MINUTE)/MINUTE)-1;
  const selected=minute?list.filter(r=>r[bucket]>=last-4&&r[bucket]<=last):list.filter(r=>r[bucket]===current);
  if(!selected.length)return signal(id,"unknown");
  const observed=Math.max(...selected.map(r=>r[max]));
  if(observed>=limit)return signal(id,"critical",observed);
  if(observed>=Math.ceil(limit*.8))return signal(id,"warning",observed);
  if(minute&&selected.length!==5)return signal(id,"unknown",observed);
  return signal(id,"observed_below",observed);
}
export function evaluate(snapshot,{now,minuteLimit=300,dayLimit=25000}={}){
  const clock=utc(now);
  if(typeof snapshot?.active!=="boolean")throw Error("invalid monitor configuration");
  validateMonitorLimits(minuteLimit,dayLimit);
  if(!snapshot.active)return SIGNALS.map(id=>signal(id,"disabled"));
  const q=snapshot.queries??{};
  return [
    safe("minute_budget",()=>budgets("minute_budget",q.minute,clock,minuteLimit,true)),
    safe("day_budget",()=>budgets("day_budget",q.day,clock,dayLimit,false)),
    safe("edge_responses",()=>{
      const list=unique(rows(q.results,clock,16),"blob1");
      if(!list.length)return signal("edge_responses","unknown");
      for(const r of list)if(!RESULTS.has(r.blob1)||typeof r.estimated_count!=="number"||
        !Number.isFinite(r.estimated_count)||r.estimated_count<=0)throw Error("invalid result");
      const adverse=list.filter(r=>BAD.has(r.blob1)).length;
      return signal("edge_responses",adverse?"warning":"observed_below",adverse);
    }),
    safe("new_rotation",()=>{
      const list=rows(q.rotation,clock,2);
      if(list.length!==1||list[0].blob2!=="accepted")return signal("new_rotation","unknown");
      const t=utc(list[0].last_new_rotation);
      if(t>utc(q.rotation.read_at))throw Error("future rotation");
      const age=Math.floor((clock-t)/MINUTE);
      return signal("new_rotation",age>=40?"critical":"ok",age);
    }),
    safe("scheduler",()=>{
      const s=snapshot.scheduler;
      if(!s||s.ok!==true)throw Error("scheduler unavailable");
      fresh(s.read_at,clock,5*MINUTE);
      if(!Array.isArray(s.data)||!s.data.length||s.data.length>=20||!dense(s.data))throw Error("scheduler incomplete");
      const attempts=s.data.map(r=>{
        const t=utc(r.finished_at);
        if(t>utc(s.read_at)||!bounded(r.http_status,100,599))throw Error("invalid attempt");
        return {t,status:r.http_status};
      }).sort((a,b)=>b.t-a.t);
      if(attempts.length>1&&attempts[0].t===attempts[1].t)throw Error("ambiguous latest attempt");
      if(clock-attempts[0].t>30*MINUTE)return signal("scheduler","unknown");
      return signal("scheduler",attempts[0].status===204?"ok":"critical",attempts[0].status);
    }),
    safe("health",()=>{
      const h=snapshot.health;
      fresh(h?.checked_at,clock,5*MINUTE);
      if(!bounded(h.status,100,599)||typeof h.body_ok!=="boolean")throw Error("invalid health evidence");
      return signal("health",h.status===200&&h.body_ok?"ok":"critical",h.status);
    })
  ];
}
// Caller-supplied state; production persistence and delivery are separate.
export function planTransitions(findings,prior={}){
  if(!Array.isArray(findings)||findings.length!==SIGNALS.length||!dense(findings))throw Error("invalid findings");
  const seen=new Set();
  for(const f of findings){
    if(!f||typeof f!=="object"||!SIGNALS.includes(f.id)||!STATES.has(f.status)||seen.has(f.id))throw Error("invalid findings");
    seen.add(f.id);
  }
  if(!prior||typeof prior!=="object"||Array.isArray(prior)||Object.keys(prior).some(k=>!SIGNALS.includes(k)))throw Error("invalid prior state");
  const state={},events=[];
  for(const f of findings){
    const prev=prior[f.id]??null;
    if(prev!==null&&!PROBLEM.has(prev))throw Error("invalid prior status");
    let next=prev;
    if(PROBLEM.has(f.status)){
      if(prev!==f.status)events.push({id:f.id,kind:f.status});
      next=f.status;
    }else if(f.status==="ok"&&prev!==null){
      events.push({id:f.id,kind:"recovery"});next=null;
    }
    // Disabled and sampled-below evidence never claim recovery.
    if(next!==null)state[f.id]=next;
  }
  return {events,state};
}
export function renderTestDigest(events){
  if(!Array.isArray(events)||events.length>6||new Set(events.map(e=>e?.id)).size!==events.length||!events.every(e=>SIGNALS.includes(e?.id)&&
    (PROBLEM.has(e.kind)||e.kind==="recovery")))throw Error("invalid test events");
  return {subject:"TEST - Watchtower edge monitoring",body:"SYNTHETIC TEST - no live incident or production change.\n"+
    events.map(e=>e.id+": "+e.kind).join("\n")};
}

// Rehearsal only: an injected test receiver acknowledges a synthetic digest.
// No built-in external transport, retry, scheduling, or state persistence.
export async function rehearseTestDelivery(events,{confirmTest=false,receiver}={}){
  const digest=renderTestDigest(events);
  if(confirmTest!==true)return {status:"not_requested"};
  if(!events.length)return {status:"nothing_to_send"};
  if(typeof receiver!=="function")throw Error("test receiver required");
  try{
    const receipt=await receiver(digest);
    return {status:receipt===true?"accepted_by_test_receiver":"unconfirmed"};
  }catch{return {status:"unconfirmed"};}
}
