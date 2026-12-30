"""County editor feedback, edit protection and public/private review boundaries."""
import json
import os
import shutil
import subprocess
import unittest
from pathlib import Path

from clearparcel.datawatch.county_admin_validation import editor_validation_errors


class CountyEditorUiTests(unittest.TestCase):
    def test_validation_hints_identify_fields_without_echoing_private_values(self):
        draft = {"contacts": [{"name": "Invented", "email": "PRIVATE_SENTINEL"}],
                 "access": {"parcel_polygons": {"classification": "open", "methods": [
                     {"kind": "direct_rest", "url": "https://example.org", "scope": "County data"}]}},
                 "policy": {"url": "javascript:PRIVATE_SENTINEL"}}
        errors = editor_validation_errors(draft)
        paths = {e.get("field") for e in errors}
        self.assertIn("contacts.0.email", paths)
        self.assertIn("access.parcel_polygons.methods.0.evidence_date", paths)
        self.assertIn("policy.url", paths)
        self.assertNotIn("PRIVATE_SENTINEL", json.dumps(errors))

    def test_private_time_hint_points_to_the_corresponding_control(self):
        errors = editor_validation_errors({"correspondence": [{"sent_at": "2026-03-08T02:30-06:00"}]})
        self.assertEqual(errors[0]["field"], "correspondence.0.sent_at.time")

    def run_ui(self, scenario):
        if not shutil.which("node") and os.environ.get("WATCHTOWER_REQUIRE_NODE") != "1":
            self.skipTest("Node required for executable county-editor regression")
        source = (Path(__file__).resolve().parents[1] / "clearparcel/datawatch/county_admin.js").read_text(encoding="utf-8")
        harness = r'''
const assert=require('node:assert/strict'),vm=require('node:vm');
const nodes=new Map(),listeners=new Map(),calls=[];let confirmResult=false,failList=false,failSave=false,saveResult={status:'published',revision:2};
function node(){return {key:'',disabled:false,hidden:false,value:'',textContent:'',children:[],dataset:{},files:[],scrollTop:0,handlers:{},
 append(c){this.children.push(c)},replaceChildren(){this.children=[]},querySelectorAll(){return[]},
 setAttribute(){},removeAttribute(){},focus(){},scrollIntoView(){},
 addEventListener(type,fn){this.handlers[type]=fn;listeners.set(this.key+':'+type,fn)}}}
for(const key of ['#editor','#fields','#counties','#county-search','#status','#save-status','#retry','#apply','#discard','#errors','.editor-scroll','#review','#change-summary','#county-results','#clear-search','#refresh-directory','.county-search']){const n=node();n.key=key;nodes.set(key,n)}
const sandbox={document:{querySelector:key=>nodes.get(key),querySelectorAll:()=>[],createElement:()=>node(),getElementById:()=>null},
 window:{addEventListener(){}},matchMedia:()=>({matches:false,addEventListener(){}}),Intl,Map,Set,URL,URLSearchParams,structuredClone,queueMicrotask,
 crypto:{randomUUID:()=>String(calls.length)},setTimeout(){},clearTimeout(){},confirm(){return confirmResult},
 fetch:async(path,options)=>{calls.push({path,method:options?.method||'GET',payload:options?.body&&JSON.parse(options.body)});
 if(options?.method==='POST'){if(failSave){failSave=false;throw Error('Ambiguous write')}return {status:200,json:async()=>saveResult}}
 if(failList)throw Error('County list refresh failed');
 return {status:200,json:async()=>({counties:[],csrf_token:'synthetic-csrf'})};}};
vm.createContext(sandbox);vm.runInContext(SOURCE,sandbox);
(async()=>{await new Promise(resolve=>setImmediate(resolve));
vm.runInContext("selected='invented';draft={contacts:[],access:{},policy:{},correspondence:[]};baseline=structuredClone(draft);revision=1;dirty=true;",sandbox);
const submit=()=>listeners.get('#editor:submit')({preventDefault(){}});
'''
        ending = "\nconsole.log('OK');})().catch(error=>{console.error(error);process.exitCode=1});"
        # Keep the fixture off argv: Windows limits the complete command line.
        script = "const SOURCE=" + json.dumps(source) + ";\n" + harness + scenario + ending
        result = subprocess.run(["node"], input=script, capture_output=True, encoding="utf-8")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "OK")

    def test_confirmed_save_is_not_replaced_by_directory_refresh_failure(self):
        self.run_ui(r'''
failList=true;await submit();
assert.match(nodes.get('#save-status').textContent,/saved and published/);
assert.match(nodes.get('#county-results').textContent,/list could not refresh/);
assert.equal(vm.runInContext('dirty',sandbox),false);
assert.equal(vm.runInContext('pendingRequest',sandbox),null);
''')

    def test_ambiguous_save_retries_the_identical_request(self):
        self.run_ui(r'''
failSave=true;await submit();assert.equal(nodes.get('#apply').textContent,'Retry save');
const first=calls.find(c=>c.method==='POST').payload;
assert.equal(vm.runInContext('dirty',sandbox),true);await submit();
const posts=calls.filter(c=>c.method==='POST');assert.equal(posts.length,2);
assert.deepEqual(posts[1].payload,first);assert.equal(vm.runInContext('pendingRequest',sandbox),null);
''')

    def test_discard_requires_confirmation_when_dirty(self):
        self.run_ui(r'''
vm.runInContext('loadCounty=async slug=>{selected="loaded:"+slug}',sandbox);
listeners.get('#discard:click')();assert.equal(vm.runInContext('selected',sandbox),'invented');
confirmResult=true;listeners.get('#discard:click')();assert.equal(vm.runInContext('selected',sandbox),'loaded:invented');
''')

    def test_review_excludes_unknown_fields_and_marks_private_values(self):
        self.run_ui(r'''
vm.runInContext(`draft={contacts:[{id:'contact-id',name:'Invented',secret:'NEVER_DISPLAY'}],policy:{text:'Public',attachment_id:'PRIVATE_FILE_ID'},
 correspondence:[{id:'event-id',notes:'PRIVATE_NOTE',crm_reference:'NEVER_DISPLAY'}],private_registry:'NEVER_DISPLAY'};`,sandbox);
const rows=JSON.parse(vm.runInContext('JSON.stringify([...reviewRows(draft).values()])',sandbox));
assert.ok(rows.some(r=>r.value==='PRIVATE_NOTE'&&r.private));
assert.ok(rows.some(r=>r.value==='Public'&&!r.private));
assert.ok(!JSON.stringify(rows.map(r=>({label:r.label,value:r.value}))).includes('PRIVATE_FILE_ID'));
assert.ok(!JSON.stringify(rows).includes('NEVER_DISPLAY'));
''')

    def test_direct_source_controls_render_and_keep_permission_review_private(self):
        self.run_ui(r'''
vm.runInContext(`draft.access={parcel_polygons:{classification:'open',restrictions:{status:'reviewed_none'},methods:[{
 kind:'direct_rest',url:'https://example.gov/rest/services/Parcels/FeatureServer/0',scope:'County',evidence_date:'2026-11-07',
update_frequency:'Annually',monitoring:{enabled:true,execution_profile:'cloud',terms_url:'',terms_reviewed_on:'2026-11-07',terms_confirmed:true,
county_permission:{reply:'none',scope:'none',received_on:'',reference:''}}}]} };access();`,sandbox);
function walk(n){return [n,...(n.children||[]).filter(c=>typeof c==='object').flatMap(walk)]}
const controls=walk(nodes.get('#fields'));
assert.ok(controls.some(c=>c.dataset.field==='access.parcel_polygons.methods.0.monitoring.enabled'));
assert.ok(controls.some(c=>c.dataset.field==='access.parcel_polygons.methods.0.monitoring.county_permission.reply'));
assert.ok(controls.some(c=>c.dataset.field==='access.parcel_polygons.methods.0.monitoring.terms_url'&&!c.required));
assert.ok(controls.some(c=>c.dataset.field==='access.parcel_polygons.methods.0.monitoring.county_permission.received_on'&&!c.required));
assert.ok(controls.some(c=>c.dataset.field==='access.parcel_polygons.methods.0.update_frequency'));
assert.ok(controls.some(c=>c.dataset.field==='access.parcel_polygons.methods.0.monitoring.county_permission.stop_requested'));
assert.ok(!controls.some(c=>c.dataset.field==='access.parcel_polygons.methods.0.monitoring.execution_profile'));
vm.runInContext("monitoringProfiles=['cloud','local'];fields.replaceChildren();access();",sandbox);
assert.ok(walk(nodes.get('#fields')).some(c=>c.dataset.field==='access.parcel_polygons.methods.0.monitoring.execution_profile'));
const rows=JSON.parse(vm.runInContext('JSON.stringify([...reviewRows(draft).values()])',sandbox));
assert.ok(!JSON.stringify(rows).includes('PRIVATE_PERMISSION'));
assert.match(vm.runInContext("resultLabel({status:'published',monitoring_status:'pending'})",sandbox),/check setup is pending/);
''')

    def test_manual_retry_warns_when_a_newer_revision_was_published(self):
        self.run_ui(r'''
nodes.set('#conflict',node());
for (const edited of [false,true]) {
  vm.runInContext("publicationState({status:'pending'}); dirty="+edited,sandbox);
  if (edited) vm.runInContext("draft.policy.text='My unsaved change'",sandbox);
  const before=vm.runInContext('JSON.stringify({draft,baseline,revision,dirty})',sandbox);
  const start=calls.length;
  saveResult={status:'published',revision:2,monitoring_status:'current'};
  await nodes.get('#retry').handlers.click();
  assert.deepEqual(calls.slice(start),[{method:'POST',path:'/api/counties/invented/publication',payload:{}}]);
  assert.equal(vm.runInContext('JSON.stringify({draft,baseline,revision,dirty})',sandbox),before);
  for (const key of ['#status','#save-status']) {
    const message=nodes.get(key).textContent;
    assert.match(message,/county changed/i);
    assert.doesNotMatch(message,/Published \(no unsaved changes\)/);
    assert.match(message,edited ? /unsaved edits/i : /reopen/i);
  }
  assert.equal(nodes.get('#retry').hidden,true);
  assert.equal(nodes.get('#apply').disabled,!edited);
  assert.equal(nodes.get('#discard').disabled,!edited);
  if (edited) assert.ok(nodes.get('#conflict').children.length);
}
''')

    def test_manual_retry_with_unverified_revision_keeps_monitoring_recovery(self):
        self.run_ui(r'''
vm.runInContext("dirty=false; publicationState({status:'pending'})",sandbox);
saveResult={status:'published',monitoring_status:'pending'};
await nodes.get('#retry').handlers.click();
assert.match(nodes.get('#status').textContent,/verify the version shown/);
assert.doesNotMatch(nodes.get('#save-status').textContent,/no unsaved changes/);
assert.equal(nodes.get('#retry').hidden,false);
assert.equal(nodes.get('#retry').textContent,'Retry updates');
''')

    def test_private_only_save_keeps_earlier_publication_action_until_confirmed(self):
        self.run_ui(r'''
saveResult={status:'saved_private',revision:2,monitoring_status:'current',publication_status:'pending'};
await submit();
assert.equal(nodes.get('#retry').hidden,false);
assert.equal(nodes.get('#retry').textContent,'Retry publication');
assert.match(nodes.get('#save-status').textContent,/earlier publication is still pending/);
assert.equal(calls.filter(c=>c.method==='POST').length,1);
saveResult={status:'published',monitoring_status:'current'};
await nodes.get('#retry').handlers.click();
assert.equal(nodes.get('#retry').hidden,true);
assert.equal(calls.filter(c=>c.method==='POST').length,2);
''')

    def test_incomplete_save_explains_recovery_without_offering_a_monitoring_retry(self):
        self.run_ui(r'''
saveResult={status:'published',revision:2,monitoring_status:'save_required'};
await submit();
assert.equal(nodes.get('#retry').hidden,true);
assert.match(nodes.get('#save-status').textContent,/Retry save/);
assert.match(nodes.get('#save-status').textContent,/resubmit/);
assert.doesNotMatch(nodes.get('#save-status').textContent,/Retry updates/);
vm.runInContext("publicationState({status:'pending',monitoring_status:'save_required'})",sandbox);
assert.equal(nodes.get('#retry').hidden,false);
assert.equal(nodes.get('#retry').textContent,'Retry publication');
''')

    def test_private_enrollment_save_exposes_pending_setup_retry(self):
        self.run_ui(r'''
saveResult={status:'saved_private',revision:2,monitoring_status:'pending'};await submit();
assert.equal(nodes.get('#retry').hidden,false);
assert.equal(nodes.get('#retry').textContent,'Retry updates');
assert.match(nodes.get('#save-status').textContent,/Private changes saved/);
assert.match(nodes.get('#save-status').textContent,/check setup is pending/);
''')


if __name__ == "__main__":
    unittest.main()
