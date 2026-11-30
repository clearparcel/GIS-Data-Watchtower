// Separate local SQLite outbox for an isolated notification rehearsal.
// Never opens the GIS-provider ledger or chooses a real notification recipient.
import {DatabaseSync} from "node:sqlite";
import {randomUUID} from "node:crypto";
import {evaluate,planTransitions,renderTestDigest} from "./monitor.mjs";
const MAX_BATCHES=1000,MAX_AGE=86400000;
function instant(value){
  if(typeof value!=="string"||!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,3})?Z$/.test(value))throw Error("explicit UTC time required");
  const t=Date.parse(value);
  if(!Number.isFinite(t)||new Date(t).toISOString().slice(0,19)!==value.slice(0,19))throw Error("invalid UTC time");
  return t;
}
function validateScope(scope){if(typeof scope!=="string"||!/^test-[a-z0-9-]{1,64}$/.test(scope))throw Error("isolated test scope required");}
export class TestLedger{
  constructor(path,scope){
    validateScope(scope);
    if(typeof path!=="string"||!path.endsWith(".sqlite")||path===":memory:")throw Error("explicit isolated SQLite file required");
    this.db=new DatabaseSync(path);
    try{
      this.db.exec("PRAGMA busy_timeout=5000; PRAGMA synchronous=FULL;");
      this.tx(()=>{
        const tables=this.db.prepare("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name").all().map(x=>x.name);
        const applicationId=this.db.prepare("PRAGMA application_id").get().application_id;
        if(!tables.length&&applicationId===0){
          if(this.db.prepare("SELECT name FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' LIMIT 1").get())throw Error("unexpected database objects");
          this.db.exec("PRAGMA application_id=1465141059; CREATE TABLE meta (id INTEGER PRIMARY KEY CHECK(id=1), scope TEXT NOT NULL, version INTEGER NOT NULL, last_ms INTEGER, active INTEGER NOT NULL CHECK(active IN (0,1)), state TEXT NOT NULL); CREATE TABLE batches (id INTEGER PRIMARY KEY, created_ms INTEGER NOT NULL, events TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN ('queued','sending','sent','ambiguous','acknowledged','discarded')), claim TEXT, claimed_ms INTEGER, resolved_ms INTEGER)");
          this.db.prepare("INSERT INTO meta VALUES (1,?,1,NULL,0,'{}')").run(scope);
        }else if(applicationId!==1465141059||JSON.stringify(tables)!==JSON.stringify(["batches","meta"]))throw Error("unexpected database schema");
        const m=this.meta();
        if(m.scope!==scope||m.version!==1)throw Error("ledger scope or version mismatch");
        // Validate existing state with the same fixed-ID transition contract.
        planTransitions(evaluate({active:false},{now:"2026-01-01T00:00:00Z"}),JSON.parse(m.state));
      });
    }catch(e){this.db.close();throw e;}
  }
  close(){this.db.close();}
  tx(fn){
    this.db.exec("BEGIN IMMEDIATE");
    try{const r=fn();this.db.exec("COMMIT");return r;}
    catch(e){this.db.exec("ROLLBACK");throw e;}
  }
  meta(){
    const m=this.db.prepare("SELECT * FROM meta WHERE id=1").get();
    if(!m||![0,1].includes(m.active)||(m.last_ms!==null&&!Number.isSafeInteger(m.last_ms)))throw Error("invalid ledger metadata");
    return m;
  }
  enqueue(snapshot,config){
    const t=instant(config?.now),findings=evaluate(snapshot,config);
    return this.tx(()=>{
      const m=this.meta();
      if(m.last_ms!==null&&t<m.last_ms)throw Error("out-of-order observation");
      if(t===m.last_ms)return {status:"replayed",events:[]};
      const plan=planTransitions(findings,JSON.parse(m.state));
      if(plan.events.length){
        if(this.db.prepare("SELECT count(*) AS n FROM batches").get().n>=MAX_BATCHES)throw Error("ledger capacity; reconcile and archive explicitly");
        // Fixed events only. State and queue insertion commit together, so
        // restarting cannot lose an incident or enqueue it twice.
        this.db.prepare("INSERT INTO batches(created_ms,events,status) VALUES (?,?,'queued')").run(t,JSON.stringify(plan.events));
      }
      this.db.prepare("UPDATE meta SET last_ms=?,active=?,state=? WHERE id=1").run(t,snapshot.active?1:0,JSON.stringify(plan.state));
      return {status:"recorded",events:plan.events};
    });
  }
  list(){
    return this.db.prepare("SELECT id,created_ms,events,status FROM batches ORDER BY id").all()
      .map(r=>{
        const events=JSON.parse(r.events);
        renderTestDigest(events);
        return {id:r.id,created_at:new Date(r.created_ms).toISOString(),events:events.map(e=>({id:e.id,kind:e.kind})),status:r.status};
      });
  }
  claim(now,{confirmTest=false}={}){
    if(confirmTest!==true)return {status:"not_requested"};
    const t=instant(now);
    return this.tx(()=>{
      const m=this.meta();
      if(!m.active)return {status:"disabled"};
      if(m.last_ms===null||t<m.last_ms)throw Error("delivery time predates observation");
      if(this.db.prepare("SELECT id FROM batches WHERE status IN ('sending','ambiguous') LIMIT 1").get())return {status:"held"};
      const b=this.db.prepare("SELECT * FROM batches WHERE status='queued' ORDER BY id LIMIT 1").get();
      if(!b)return {status:"empty"};
      if(t-b.created_ms>MAX_AGE)return {status:"stale_held",id:b.id};
      const events=JSON.parse(b.events);
      const digest=renderTestDigest(events); // validate before claiming
      const claim=randomUUID();
      this.db.prepare("UPDATE batches SET status='sending',claim=?,claimed_ms=? WHERE id=?").run(claim,t,b.id);
      return {status:"claimed",id:b.id,claim,digest};
    });
  }
  settle(id,claim,{confirmed,now}){
    if(typeof confirmed!=="boolean")throw Error("explicit outcome required");
    const t=instant(now);
    return this.tx(()=>{
      const b=this.db.prepare("SELECT * FROM batches WHERE id=?").get(id);
      if(!b||b.status!=="sending"||b.claim!==claim||t<b.claimed_ms)throw Error("invalid or stale claim");
      const status=confirmed?"sent":"ambiguous";
      this.db.prepare("UPDATE batches SET status=?,resolved_ms=? WHERE id=?").run(status,t,id);
      return {status,id};
    });
  }
  // Operator action only; no automatic retry of uncertain delivery.
  reconcile(id,{confirmedDelivered,confirmOperator=false,now}={}){
    if(confirmOperator!==true||typeof confirmedDelivered!=="boolean")throw Error("explicit reconciliation required");
    const t=instant(now);
    return this.tx(()=>{
      const b=this.db.prepare("SELECT * FROM batches WHERE id=?").get(id);
      if(!b||!["sending","ambiguous"].includes(b.status)||t<b.claimed_ms||(b.resolved_ms!==null&&t<b.resolved_ms))throw Error("invalid reconciliation");
      const status=confirmedDelivered?"sent":"discarded";
      this.db.prepare("UPDATE batches SET status=?,resolved_ms=? WHERE id=?").run(status,t,id);
      return {status,id};
    });
  }
  discardStale(id,{confirmOperator=false,now}={}){
    if(confirmOperator!==true)throw Error("explicit stale-batch discard required");
    const t=instant(now);
    return this.tx(()=>{
      const b=this.db.prepare("SELECT * FROM batches WHERE id=?").get(id);
      if(!b||b.status!=="queued"||t-b.created_ms<=MAX_AGE)throw Error("not an expired queued batch");
      this.db.prepare("UPDATE batches SET status='discarded',resolved_ms=? WHERE id=?").run(t,id);
      return {status:"discarded",id};
    });
  }
  acknowledge(id,{confirmOperator=false,now}={}){
    if(confirmOperator!==true)throw Error("explicit acknowledgement required");
    const t=instant(now);
    return this.tx(()=>{
      const b=this.db.prepare("SELECT * FROM batches WHERE id=?").get(id);
      if(!b||b.status!=="sent"||t<b.resolved_ms)throw Error("unconfirmed handoff");
      this.db.prepare("UPDATE batches SET status='acknowledged',resolved_ms=? WHERE id=?").run(t,id);
      return {status:"acknowledged",id};
    });
  }
}
export async function deliverTest(ledger,{now,confirmTest=false,receiver}={}){
  if(confirmTest!==true)return {status:"not_requested"};
  if(typeof receiver!=="function"||typeof now!=="function")throw Error("explicit test receiver and clock required");
  const claim=ledger.claim(now(),{confirmTest});
  if(claim.status!=="claimed")return claim;
  let confirmed=false;
  try{confirmed=(await receiver(claim.digest))===true;}catch{/* uncertain, held */}
  // A crash before this commit leaves sending held, not retried.
  return ledger.settle(claim.id,claim.claim,{confirmed,now:now()});
}
