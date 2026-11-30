// PRIVATE OFFLINE PROPOSAL ONLY. No network, credentials, scheduler, or write API.
// Native Monitoring is proposed instead of a production SQLite notification ledger.
import {planTransitions} from "./monitor.mjs";
const signals=["minute_budget","day_budget","edge_responses","new_rotation","scheduler","health"];
const stateCodes={ok:0,warning:1,critical:2,unknown:3,observed_below:4,disabled:5};
const problem=new Set(["warning","critical","unknown"]);
function projectId(x){if(typeof x!=="string"||!/^[a-z][a-z0-9-]{4,28}[a-z0-9]$/.test(x))throw Error("explicit project required");return x;}
function namespace(x){
  if(x==="isolated")return "custom.googleapis.com/watchtower/edge_monitor_test_v1/";
  if(x==="proposed-production")return "custom.googleapis.com/watchtower/edge_monitor_v1/";
  throw Error("explicit separate metric namespace required");
}
function timestamp(x){
  if(typeof x!=="string"||!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,3})?Z$/.test(x))throw Error("UTC timestamp required");
  const t=Date.parse(x);
  if(!Number.isFinite(t)||new Date(t).toISOString().slice(0,19)!==x.slice(0,19))throw Error("invalid UTC timestamp");
  return new Date(t).toISOString();
}
function point(project,type,labels,value,now){
  return {metric:{type,labels},resource:{type:"global",labels:{project_id:project}},
    points:[{interval:{endTime:now},value:{int64Value:String(value)}}]};
}
export function renderMetrics(findings,{project,scope,now}={}){
  project=projectId(project);const prefix=namespace(scope);now=timestamp(now);
  planTransitions(findings); // validate exactly the six fixed signal IDs and states
  const disabled=findings.filter(f=>f.status==="disabled").length;
  if(disabled===signals.length)return {stateBatch:{timeSeries:[]},heartbeatBatch:{timeSeries:[]}};
  if(disabled!==0)throw Error("mixed active and disabled observations");
  const state=[];
  for(const id of signals){
    const f=findings.find(x=>x.id===id);
    // Fixed dimensions only; never include observed values or source payloads.
    state.push(point(project,prefix+"state",{signal:id},stateCodes[f.status],now));
    // Lower-bound below-threshold evidence does NOT clear a prior issue.
    if(problem.has(f.status)||f.status==="ok"){
      state.push(point(project,prefix+"issue",{signal:id},problem.has(f.status)?1:0,now));
    }
  }
  // Send the heartbeat only AFTER the state batch has been definitively accepted
  // by Monitoring. Neither batch is sent by this offline renderer.
  return {stateBatch:{timeSeries:state},
    heartbeatBatch:{timeSeries:[point(project,prefix+"heartbeat",{},1,now)]}};
}
export function renderPolicyDraft({project,scope,channel}={}){
  project=projectId(project);const prefix=namespace(scope);
  if(typeof channel!=="string"||!new RegExp("^projects/"+project+"/notificationChannels/[0-9]+$").test(channel))throw Error("explicit existing project channel required");
  const descriptor=(suffix,labeled,description)=>({type:prefix+suffix,metricKind:"GAUGE",valueType:"INT64",unit:"1",
    labels:labeled?[{key:"signal",valueType:"STRING",description:"One of six fixed monitor signal IDs."}]:[],
    displayName:"Watchtower edge "+suffix,description});
  const filter=suffix=>'metric.type = "'+prefix+suffix+'" AND resource.type = "global" AND resource.labels.project_id = "'+project+'"';
  const base=(name,condition,documentation)=>({displayName:name,enabled:false,combiner:"OR",notificationChannels:[channel],
    documentation:{mimeType:"text/markdown",content:documentation},conditions:[condition],
    alertStrategy:{notificationPrompts:["OPENED"],autoClose:"604800s"}});
  return {mode:"DRAFT_NOT_APPLIED",descriptors:[
    descriptor("state",true,"0 confirmed ok, 1 warning, 2 critical, 3 unknown, 4 observed below threshold only. No disabled points."),
    descriptor("issue",true,"1 observed problem or unknown; 0 confirmed ok only. No point on sampled-below evidence."),
    descriptor("heartbeat",false,"Collector completed state metric submission; does not imply every signal is healthy.")
  ],policies:[
    base("Watchtower edge monitor issue ("+scope+")",
      {displayName:"One or more fixed signals reports a problem",conditionThreshold:{
        filter:filter("issue"),aggregations:[{alignmentPeriod:"300s",perSeriesAligner:"ALIGN_MAX"}],
        comparison:"COMPARISON_GT",thresholdValue:0,duration:"60s",evaluationMissingData:"EVALUATION_MISSING_DATA_NO_OP",trigger:{count:1}}},
      "Inspect the state series for the affected fixed signal. Unknown is not healthy. Missing or sampled-below evidence does not establish recovery. Only opening notifications are requested. Automatic incident expiry is not evidence of recovery."),
    base("Watchtower edge monitor heartbeat missing ("+scope+")",
      {displayName:"No completed monitoring sample for 15 minutes",conditionAbsent:{filter:filter("heartbeat"),duration:"900s",trigger:{count:1}}},
      "Inspect the dedicated collector and its schedule. A heartbeat means metrics were accepted, not that all signals were healthy. Seed the series after policy creation before relying on absence detection.")
  ]};
}
