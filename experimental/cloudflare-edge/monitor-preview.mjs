// Local stdin/stdout preview. Never sends a notification or queries a platform.
import {evaluate,planTransitions,renderTestDigest} from "./monitor.mjs";
try{
  let bytes=0;
  const chunks=[];
  for await(const chunk of process.stdin){
    bytes+=chunk.length;
    if(bytes>262144)throw Error("input exceeds preview bound");
    chunks.push(chunk);
  }
  const input=JSON.parse(Buffer.concat(chunks).toString("utf8"));
  const findings=evaluate(input.snapshot,input.config);
  const plan=planTransitions(findings,input.prior??{});
  process.stdout.write(JSON.stringify({mode:"preview_only",findings,...plan,
    test_digest:renderTestDigest(plan.events)})+"\n");
}catch{
  process.stderr.write("Invalid or unavailable monitor preview input.\n");
  process.exitCode=1;
}
