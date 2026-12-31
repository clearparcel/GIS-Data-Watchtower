"""Regression tests for Phase 2 UI, private directory parity, and CI hardening (v0.7.2)."""
from __future__ import annotations

import base64
import datetime as dt
import http.client
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from clearparcel.datawatch import dashboard, public_dashboard
from clearparcel.datawatch.county_admin import create_county_admin_server
from clearparcel.datawatch.county_directory_store import CountyDirectoryStore
from clearparcel.datawatch.county_profiles import county_identities
from clearparcel.datawatch.dashboard_counties import render_counties, render_county
from clearparcel.datawatch.dashboard_gac import render_mngac
from clearparcel.datawatch.dashboard_source import render_source
from clearparcel.datawatch.dashboard_templates import _layout
from clearparcel.datawatch.private_dashboard import DirectorySync, prepare_private_dashboard
from clearparcel.datawatch.storage import LocalStorage
from tests.county_storage_fixtures import seed_county_objects

ROOT = Path(__file__).resolve().parents[1]
NODE_AVAILABLE = bool(shutil.which("node")) or os.environ.get("WATCHTOWER_REQUIRE_NODE") == "1"


def _aggregate(stamp: str | None = None) -> dict:
    stamp = stamp or dt.datetime.now(dt.timezone.utc).isoformat()
    return {
        "schema_version": 2,
        "generated_at": stamp,
        "overall": "ok",
        "counts": {"ok": 1, "warn": 0, "error": 0},
        "workers": {"cloud": {"overall": "ok", "last_report_at": stamp, "source_count": 1}},
        "sources": {
            "sample": {
                "id": "sample",
                "name": "Sample Parcels",
                "status": "ok",
                "worker": "cloud",
                "checked_at": stamp,
                "last_report_at": stamp,
            }
        },
    }


class PrivateDirectorySyncTests(unittest.TestCase):
    def test_private_dashboard_syncs_published_county_directory_and_renders_it(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "state").mkdir()
            (root / "state" / "aggregate-state.json").write_text(json.dumps(_aggregate()), encoding="utf-8")
            registry = root / "registry.json"
            registry.write_text(json.dumps({"state_file": "/unused/state.json", "sources": []}), encoding="utf-8")

            private_dir = LocalStorage(root / "county-private")
            public_dir = LocalStorage(root / "county-public")
            seed_county_objects(public=public_dir.root)
            store = CountyDirectoryStore(private_dir, public_dir)
            aitkin = county_identities()["aitkin"]
            store.save(
                aitkin,
                {
                    "fips": aitkin["fips"],
                    "contacts": [{"id": "c1", "name": "Synced County Contact", "email": "gis@aitkin.example"}],
                    "policy": {"text": "Synced private-parity county policy"},
                },
                expected_revision=0,
                request_id="req-sync-1",
            )
            store.publish(aitkin)

            config, _, _ = prepare_private_dashboard(
                {"WATCHTOWER_CONFIG": str(registry), "WATCHTOWER_PRIVATE_SYNC_SECONDS": "10"},
                storage=LocalStorage(root / "state"),
                directory_storage=public_dir,
                workdir=root / "work",
            )
            self.assertIn(aitkin["fips"], config["_county_directory"])
            page = render_county(config, "aitkin")
            self.assertIn("Synced County Contact", page)
            self.assertIn("Synced private-parity county policy", page)

    def test_directory_sync_keeps_last_good_copy_on_storage_error(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            private_dir = LocalStorage(root / "private")
            public_dir = LocalStorage(root / "public")
            seed_county_objects(public=public_dir.root)
            store = CountyDirectoryStore(private_dir, public_dir)
            aitkin = county_identities()["aitkin"]
            store.save(aitkin, {"fips": aitkin["fips"], "policy": {"text": "Good policy"}},
                       expected_revision=0, request_id="req-good")
            store.publish(aitkin)

            config: dict = {}
            now = [0.0]
            sync = DirectorySync(public_dir, config, interval=30, clock=lambda: now[0])
            sync.sync()
            self.assertEqual(config["_county_directory"][aitkin["fips"]]["policy"]["text"], "Good policy")

            def broken(*args, **kwargs):
                raise OSError("transient storage failure")

            download = public_dir.download_versioned
            public_dir.download_versioned = broken
            now[0] = 35.0
            with self.assertRaises(OSError):
                sync.sync()
            self.assertTrue(sync.status["refresh_failed"])
            self.assertEqual(config["_county_directory"][aitkin["fips"]]["policy"]["text"], "Good policy")
            public_dir.download_versioned = download
            path = public_dir.root / "county-directory/v1/directory.json"
            last = sync.status["last_success_at"]
            for bad, error in ((None, FileNotFoundError), ("{}", ValueError), ("{bad", ValueError)):
                if bad is None:
                    path.unlink()
                else:
                    path.write_text(bad, encoding="utf-8")
                now[0] += 31
                with self.assertRaises(error):
                    sync.maybe_sync()
                self.assertEqual(sync.status, {"refresh_failed": True, "last_success_at": last})
                self.assertEqual(config["_county_directory"]["27001"]["policy"]["text"], "Good policy")
            path.write_text('{"schema_version":1,"counties":{}}', encoding="utf-8")
            now[0] += 31
            sync.maybe_sync()
            self.assertFalse(sync.status["refresh_failed"])
            self.assertEqual(config["_county_directory"], {})


class PublicAndPrivateUiFixesTests(unittest.TestCase):
    def test_roseau_packaged_research_has_no_mojibake_question_marks(self):
        text = (ROOT / "clearparcel/datawatch/minnesota_county_parcel_access.json").read_text(encoding="utf-8")
        self.assertNotIn(" ? ", text)
        self.assertIn("Roseau TaxParcels — public Atlas (preferred candidate)", text)
        self.assertIn("Roseau TaxParcels — ParcelPolygons (secondary candidate)", text)

    def test_public_overview_layout_footer_and_attention_filter(self):
        now = dt.datetime.now(dt.timezone.utc).isoformat()
        state = {
            "generated_at": now,
            "public_published_at": now,
            "overall": "error",
            "counts": {"ok": 1, "warn": 0, "error": 1},
            "sources": {
                "good": {"id": "good", "name": "Good Source", "status": "ok", "checked_at": now},
                "roseau": {"id": "roseau", "name": "Roseau Parcels", "status": "error", "county_slug": "roseau",
                           "category": "Parcels", "checked_at": now},
            },
            "workers": {"cloud": {"overall": "error", "last_report_at": now, "source_count": 2}},
        }
        page = public_dashboard.render_public_dashboard({"_public_mode": True, "_render_state": state})
        self.assertIn(".hero-panel{display:grid;grid-template-columns:minmax(0,1.25fr) minmax(300px,.75fr);gap:14px;margin-bottom:26px;align-items:start}", page)
        self.assertIn(".overview-county-explorer{align-items:start}", page)
        self.assertIn("position:sticky;top:148px", page)
        self.assertIn('<option value="attention">Needs attention (warnings &amp; failures)</option>', page)
        self.assertIn(".public-footer-meta{display:inline-flex;align-items:center;gap:6px", page)
        self.assertIn("background:#eef4ff", page)

    @unittest.skipUnless(NODE_AVAILABLE, "Node required for filter behavior test")
    def test_counties_attention_filter_matches_warnings_and_failures_and_chart_label(self):
        now = dt.datetime.now(dt.timezone.utc).isoformat()
        state = {
            "generated_at": now,
            "sources": {
                "s1": {"id": "s1", "county_slug": "rice", "category": "Parcels", "status": "ok", "checked_at": now},
                "s2": {"id": "s2", "county_slug": "wabasha", "category": "Parcels", "status": "warn", "checked_at": now},
                "s3": {"id": "s3", "county_slug": "roseau", "category": "Parcels", "status": "error", "checked_at": now},
            },
        }
        page = render_counties({"_render_state": state, "_public_mode": True, "state_file": "unused.json"})
        self.assertIn('<option value="attention">Needs attention (warnings &amp; failures)</option>', page)
        self.assertIn("<span>Checks passing</span>", page)
        script = re.search(r"(function filterCounties\(\)\{.*?\})document\.getElementById\('cq'\)", page).group(1)
        rows = [{"name": slug, "status": status, "reporting": reporting}
                for slug, status, reporting in re.findall(
                    r'<tr data-name="([^"]+)" data-status="([^"]+)" data-reporting="([^"]+)">', page)]
        harness = f"""
const rows={json.dumps(rows)}.map(d=>({{dataset:d,hidden:false}}));
const controls={{cq:{{value:''}},cs:{{value:'attention'}},'counties-no-results':{{hidden:true}}}};
const document={{getElementById:id=>controls[id],querySelectorAll:()=>rows}};
{script}
filterCounties();
console.log(JSON.stringify(rows.filter(r=>!r.hidden).map(r=>r.dataset.name).sort()));
"""
        shown = json.loads(subprocess.run(["node", "-e", harness], capture_output=True, encoding="utf-8", check=True).stdout)
        self.assertEqual(shown, ["roseau", "wabasha"])

    def test_county_page_omits_self_referential_dashboard_link(self):
        state = {"generated_at": dt.datetime.now(dt.timezone.utc).isoformat(), "sources": {}}
        for public_mode in (True, False):
            page = render_county({"_render_state": state, "_public_mode": public_mode, "state_file": "unused.json"}, "aitkin")
            self.assertNotIn("Open county dashboard", page)

    def test_address_and_road_unrepresented_heading_and_private_mngac_theme_and_timestamp(self):
        from tests.test_gac_county_view import county_state
        for key, label in (("address", "Address Points"), ("road", "Road Centerlines")):
            state, _, _ = county_state(key)
            state["generated_at"] = "2026-12-30T11:02:00+00:00"
            with patch("clearparcel.datawatch.dashboard._dashboard_state", return_value=state):
                page = render_mngac({"_public_mode": False}, key, county="roseau")
            self.assertIn(f"Not in statewide open {label}", page)
            self.assertNotIn("Statewide results unavailable", page)
            self.assertIn("--gac-btn-bg:#f6f8fa", page)
            self.assertIn("2026-12-30 05:02 CST", page)
            self.assertNotIn("Dashboard updated: Not available", page)

    def test_private_mobile_counties_css_labels_match_four_columns(self):
        page = _layout("Counties", "<p>x</p>", static=False)
        self.assertIn('#counties td:nth-child(2)::before{content:"Data from the county: "', page)
        self.assertIn('#counties td:nth-child(3)::before{content:"Free statewide copy: "', page)
        self.assertIn('#counties td:nth-child(4)::before{content:"Check status: "', page)
        self.assertNotIn('#counties td:nth-child(5)::before', page)

    def test_private_source_retains_last_known_count_from_history_and_formats_numbers(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            history_path = root / "history.jsonl"
            ok_time = "2026-12-21T11:02:00+00:00"
            fail_time = "2026-12-30T11:02:00+00:00"
            history_rows = [
                {"generated_at": ok_time, "sources": {"roseau": {"status": "ok", "feature_count": 16011, "checked_at": ok_time, "elapsed_ms": 1200}}},
                {"generated_at": ok_time, "sources": {"roseau": {"status": "ok", "feature_count": 16011, "checked_at": ok_time, "elapsed_ms": 1300}}},
                {"generated_at": fail_time, "sources": {"roseau": {"status": "error", "feature_count": None, "error": "Connection reset", "checked_at": fail_time}}},
            ]
            history_path.write_text("\n".join(json.dumps(r) for r in history_rows) + "\n", encoding="utf-8")
            state = {
                "generated_at": fail_time,
                "sources": {
                    "roseau": {
                        "id": "roseau",
                        "name": "Roseau County Parcels",
                        "category": "Parcels",
                        "status": "error",
                        "feature_count": None,
                        "error": "Connection reset",
                        "checked_at": fail_time,
                        "last_success_at": ok_time,
                    }
                },
            }
            config = {"_render_state": state, "state_file": str(root / "unused.json"),
                      "history_file": str(history_path), "sources": []}
            page = render_source(config, "roseau")
            self.assertIn('<div class="muted">Last known record count</div><div class="metric">16,011</div>', page)
            self.assertIn("16,011 records", page)
            self.assertNotIn("16011.0", page)
            self.assertIn('<div class="muted">Last change detected</div><div class="metric"', page)
            observed = page.split("<dt>Record count observed</dt><dd>", 1)[1].split("</dd>", 1)[0]
            self.assertIn("2026-12-21", observed)

        bar = dashboard._bar_chart([("Slow Source", 33321)], title="Latency", suffix=" ms")
        self.assertIn("<strong>33,321 ms</strong>", bar)
        empty_bar = dashboard._bar_chart([], title="Empty metric")
        self.assertIn("<h3>Empty metric</h3>", empty_bar)


class CountyEditorAndCiHardeningTests(unittest.TestCase):
    def test_county_admin_back_url_and_version_footer(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            store = CountyDirectoryStore(LocalStorage(root / "priv"), LocalStorage(root / "pub"))
            server = create_county_admin_server(
                store, port=0, username="editor", password="pw",
                back_url="https://private-watchtower.example.com/",
            )
            worker = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
            worker.start()
            try:
                conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)
                headers = {"Authorization": "Basic " + base64.b64encode(b"editor:pw").decode()}
                conn.request("GET", "/", headers=headers)
                resp = conn.getresponse()
                body = resp.read().decode("utf-8")
                conn.close()
                self.assertEqual(resp.status, 200)
                self.assertIn('href="https://private-watchtower.example.com/"', body)
                self.assertIn('class="admin-footer"', body)
                self.assertIn("County information editor", body)
                self.assertNotIn("{{BACK_URL}}", body)
                self.assertNotIn("{{FOOTER_IDENTITY}}", body)
                self.assertIn('placeholder="Search county, contact, or email…"', body)
            finally:
                server.shutdown()
                server.server_close()
                worker.join(3)

    @unittest.skipUnless(NODE_AVAILABLE, "Node required for county editor JS behavior test")
    def test_county_editor_steady_state_label_and_clean_button_states(self):
        source = (ROOT / "clearparcel/datawatch/county_admin.js").read_text(encoding="utf-8")
        script = r"""
const assert = require('node:assert/strict'), vm = require('node:vm');
const nodes = new Map(), timers = [], posts = [];
let publication = {status: 'published', revision: 1, monitoring_source_count: 1};
function makeNode(key = '') {
  return {
    key, disabled: false, hidden: false, value: '', textContent: '', children: [], dataset: {}, files: [], scrollTop: 0,
    classList: { add() {}, toggle() {} },
    append(c) { this.children.push(c); }, replaceChildren() { this.children = []; }, querySelectorAll() { return []; },
    setAttribute() {}, removeAttribute() {}, focus() {}, scrollIntoView() {},
    addEventListener(event, handler) { this[event] = handler; },
  };
}
for (const key of ['#editor','#fields','#counties','#county-search','#status','#save-status','#retry','#apply','#discard','#errors','.editor-scroll','#review','#change-summary','#county-results','#clear-search','#refresh-directory','.county-search','#county-title','#public-page','#sections','#conflict','#change-review']) {
  nodes.set(key, makeNode(key));
}
const sandbox = {
  document: { querySelector: k => nodes.get(k), querySelectorAll: () => [], createElement: () => makeNode(), getElementById: () => null },
  window: { addEventListener() {} }, matchMedia: () => ({ matches: false, addEventListener() {} }),
  Intl, Map, Set, URL, URLSearchParams, structuredClone, queueMicrotask,
  crypto: { randomUUID: () => 'id-1' }, setTimeout(fn) { timers.push(fn); }, clearTimeout() {}, confirm: () => true,
  fetch: async (path, options) => {
    if (options?.method === 'POST') posts.push(path);
    if (path.endsWith('/publication')) return { status: publication.http || 200, json: async () => publication };
    if (path.startsWith('/api/counties/')) return { status: 200, json: async () => ({ county: { name: 'Aitkin' }, revision: 1, draft: { contacts: [], access: {}, policy: {}, correspondence: [] } }) };
    return { status: 200, json: async () => ({ counties: [{ slug: 'aitkin', name: 'Aitkin', contact_count: 1, search_terms: [] }], csrf_token: 'tok' }) };
  },
};
vm.createContext(sandbox);
vm.runInContext(SOURCE, sandbox);
(async () => {
  await new Promise(r => setImmediate(r));
  assert.equal(nodes.get('#clear-search').disabled, true);
  nodes.get('#county-search').value = 'ait';
  vm.runInContext('list()', sandbox);
  assert.equal(nodes.get('#clear-search').disabled, false);
  await vm.runInContext("loadCounty('aitkin')", sandbox);
  assert.match(nodes.get('#status').textContent, /Published \(no unsaved changes\)\./);
  assert.doesNotMatch(nodes.get('#status').textContent, /Changes saved and published/);
  assert.equal(nodes.get('#apply').disabled, true);
  assert.equal(nodes.get('#discard').disabled, true);
  for (const pending of [{status: 'pending'}, {status: 'published', monitoring_status: 'pending'}]) {
    publication = pending;
    await vm.runInContext("loadCounty('aitkin')", sandbox);
    for (const run of timers.splice(0)) await run();
    assert.equal(posts.length, 0);
    assert.equal(nodes.get('#retry').hidden, false);
    publication = {status: 'published', revision: 1, monitoring_status: 'current'};
    await nodes.get('#retry').click();
    assert.match(nodes.get('#status').textContent, /Published \(no unsaved changes\)/);
    assert.deepEqual(posts.splice(0), ['/api/counties/aitkin/publication']);
    assert.equal(nodes.get('#retry').hidden, true);
  }
  publication = {revision: 2, status: 'published', monitoring_status: 'current'};
  await vm.runInContext("loadCounty('aitkin')", sandbox);
  assert.match(nodes.get('#status').textContent, /changed during loading/);
  assert.equal(nodes.get('#retry').hidden, true);
  publication = {http: 503, status: 'storage_unavailable'};
  await vm.runInContext("loadCounty('aitkin')", sandbox);
  assert.match(nodes.get('#status').textContent, /could not be checked/);
  assert.equal(nodes.get('#retry').hidden, true);
  assert.equal(posts.length, 0);
  publication = {status: 'pending'};
  await vm.runInContext("loadCounty('aitkin')", sandbox);
  vm.runInContext('changed()', sandbox);
  publication = {http: 503, status: 'storage_unavailable'};
  await nodes.get('#retry').click();
  assert.equal(nodes.get('#retry').hidden, false);
  assert.match(nodes.get('#status').textContent, /unavailable/);
  publication = {status: 'published'};
  await nodes.get('#retry').click();
  assert.match(nodes.get('#status').textContent, /edits are still unsaved/);
  assert.equal(nodes.get('#apply').disabled, false);
  assert.equal(nodes.get('#discard').disabled, false);
  console.log('OK');
})().catch(e => { console.error(e); process.exitCode = 1; });
"""
        result = subprocess.run(["node"], input="const SOURCE=" + json.dumps(source) + ";\n" + script,
                                capture_output=True, encoding="utf-8")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "OK")

    def test_ci_workflow_has_weekly_schedule_and_javascript_codeql(self):
        workflow = (ROOT / ".github/workflows/watchtower-ci.yml").read_text(encoding="utf-8")
        self.assertIn("schedule:", workflow)
        self.assertRegex(workflow, r'cron:\s*"[0-9]+ [0-9]+ \* \* [0-6]"')
        self.assertIn("languages: python, javascript-typescript", workflow)


if __name__ == "__main__":
    unittest.main()
