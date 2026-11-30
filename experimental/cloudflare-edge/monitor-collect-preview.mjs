// Explicit one-shot collection. No scheduling, notification or persistence.
import {collect} from "./monitor-collector.mjs";
import {evaluate,planTransitions,renderTestDigest} from "./monitor.mjs";
try{
  let bytes=0;
  const chunks=[];
  for await(const chunk of process.stdin){
    bytes+=chunk.length;
    if(bytes>65536)throw Error("configuration bound");
    chunks.push(chunk);
  }
  const input=JSON.parse(Buffer.concat(chunks).toString("utf8"));
  // Tokens are supplied explicitly by an authorized operator or service.
  // Never inspect other credential stores, write tokens or include raw errors.
  const snapshot=await collect(input.scope,{cfToken:process.env.WATCHTOWER_EDGE_CF_ANALYTICS_TOKEN,
    googleToken:process.env.WATCHTOWER_EDGE_LOGGING_ACCESS_TOKEN});
  const config={now:new Date().toISOString(),minuteLimit:input.minuteLimit,dayLimit:input.dayLimit};
  const findings=evaluate(snapshot,config),plan=planTransitions(findings,input.prior??{});
  process.stdout.write(JSON.stringify({mode:"read_only_collection_preview",findings,...plan,
    test_digest:renderTestDigest(plan.events)})+"\n");
}catch{
  process.stderr.write("Invalid or unavailable edge collection configuration.\n");
  process.exitCode=1;
}
