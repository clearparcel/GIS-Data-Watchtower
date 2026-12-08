"""Synthetic-only checks for the separate MnGeo participation source."""
import copy
import datetime as dt
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from clearparcel.datawatch import county_participation as p
from clearparcel.datawatch import watch

def fixture():
    return [{"attributes": {"County_Name": county, "FIPS": fips, "County_FIPS": int(fips),
                              **{key: "Yes" for key in p.FLAGS}}}
            for county, fips in p.identities().items()]

class ParticipationTests(unittest.TestCase):
    def setUp(self):
        self.features = fixture()
        self.source = {"id": p.SOURCE_ID, "url": p.SOURCE_URL, "kind": "arcgis_county_catalog"}
        self.observed = dt.datetime.now(dt.timezone.utc).isoformat()

    def test_complete_and_allowlist(self):
        self.features[0]["attributes"]["Enterprise_db_Status"] = "MESB"
        self.features[0]["attributes"]["RCL_Opt_In"] = "On Hold"
        self.features[0]["attributes"]["untrusted"] = "not projected"
        result = p.parse_rows(self.features)
        self.assertEqual(len(result), 87)
        self.assertNotIn("untrusted", next(iter(result.values())))
        self.assertEqual(p.public_records(result), result)

    def test_secondary_fips_conflict_is_not_a_join_key(self):
        row = next(f["attributes"] for f in self.features if f["attributes"]["County_Name"] == "Lake of the Woods")
        row["County_FIPS"] = 81
        records = p.parse_rows(self.features)
        self.assertEqual(records["Lake of the Woods"]["FIPS"], "077")
        self.assertEqual(p.secondary_fips_mismatches(records), [{"county":"Lake of the Woods","primary_fips":"077","secondary_fips":"081"}])
        with patch.object(watch, "_json_request", return_value=({"features":self.features},{"status":200})):
            result = watch._arcgis_county_catalog(self.source,10)
        self.assertTrue(result["quality_warnings"])
        summary = p.summarize({"sources":{p.SOURCE_ID:{"county_records":records,"status":"warn",
                                                         "catalog_observed_at":self.observed}}})
        self.assertFalse(summary["retained_or_overdue"])
        self.assertIn("Lake of the Woods",p.render_summary(summary))

    def test_fail_closed(self):
        variants = [self.features[:-1], self.features[:-1]+[self.features[0]]]
        for field, value in (("FIPS","999"), ("County_FIPS",True), ("County_Name","unknown"),
                             ("Parcel_Opt_In",None), ("ADP_Opt_In","MESB"),
                             ("Enterprise_db_Status","On Hold")):
            rows = copy.deepcopy(self.features)
            rows[0]["attributes"][field] = value
            variants.append(rows)
        for rows in variants:
            with self.subTest(rows=len(rows)), self.assertRaises(ValueError):
                p.parse_rows(rows)

    def test_transport_fixed_bounded_query(self):
        with patch.object(watch, "_json_request", return_value=({"features":self.features},{"status":200})) as query:
            record = watch._arcgis_county_catalog({**self.source,"where":"1=0","out_fields":["*"]}, 10)
        query.assert_called_once()
        params = parse_qs(urlsplit(query.call_args.args[0]).query)
        self.assertEqual(params["where"], ["1=1"])
        self.assertEqual(params["returnGeometry"], ["false"])
        self.assertEqual(params["outFields"], [",".join(p.OUT_FIELDS)])
        self.assertEqual(record["county_record_count"], 87)
        self.assertEqual(len(record["tracked_values"]),87*(len(p.FLAGS)+1))

    def test_truncation_and_invalid_values(self):
        for response in ({"features":self.features,"exceededTransferLimit":True},
                         {"features":self.features[:-1]}):
            with patch.object(watch,"_json_request",return_value=(response,{"status":200})):
                with self.assertRaises(watch.PermanentProviderError):
                    watch._arcgis_county_catalog(self.source,10)
        with patch.object(watch,"_json_request") as query:
            with self.assertRaises(watch.PermanentProviderError):
                watch._arcgis_county_catalog({**self.source,"url":"https://example.com"},10)
            query.assert_not_called()

    def test_summary_is_not_publication(self):
        records = p.parse_rows(self.features)
        records["Aitkin"]["Parcel_Opt_In"] = "No"
        state = {"sources":{p.SOURCE_ID:{"county_records":records,"status":"error","catalog_retained":True,
                                        "catalog_observed_at":self.observed}}}
        summary = p.summarize(state, ["Aitkin","Anoka"], published_observed_at=self.observed)
        self.assertEqual(summary["counts"]["Parcels"]["Yes"],86)
        self.assertEqual(summary["published_parcel_count"],2)
        self.assertEqual(summary["published_not_opted_in"],["Aitkin"])
        self.assertTrue(summary["retained_or_overdue"])
        self.assertIn("Last saved observation",p.render_summary(summary))
        self.assertIsNone(p.summarize(state)["published_parcel_count"])
        self.assertIsNone(p.summarize({})["counts"])
        del records["Anoka"]
        self.assertIsNone(p.summarize(state)["counts"])

    def test_check_runner_retains_observation_and_detects_changes_after_error(self):
        cfg = {"state_file": "unused.json", "history_file": "unused.jsonl",
               "retries": 0, "sources": [{**self.source, "name":"County participation","category":"Reference"}]}
        def run(prior, rows):
            with patch.object(watch, "load_state", return_value=prior), patch.object(watch, "_json_request",
                       return_value=({"features":rows}, {"status":200})):
                return watch.check_sources(cfg, save=False)
        good = run({}, self.features)
        first = good["sources"][p.SOURCE_ID]
        self.assertEqual(first["status"], "ok")
        self.assertEqual(first["catalog_observed_at"], first["checked_at"])
        bad = run(good, self.features[:-1])
        retained = bad["sources"][p.SOURCE_ID]
        self.assertEqual(retained["status"], "error")
        self.assertTrue(retained["catalog_retained"])
        self.assertEqual(retained["catalog_observed_at"], first["catalog_observed_at"])
        self.assertEqual(retained["county_records"], first["county_records"])
        changed = copy.deepcopy(self.features)
        next(f["attributes"] for f in changed if f["attributes"]["County_Name"] == "Aitkin")["Parcel_Opt_In"] = "No"
        recovered = run(bad, changed)["sources"][p.SOURCE_ID]
        self.assertFalse(recovered["catalog_retained"])
        self.assertTrue(any(c.get("key") == "Aitkin: Parcel_Opt_In" and c["current"] == "No" for c in recovered["changes"]))
        self.assertEqual(recovered["county_records"]["Aitkin"]["Parcel_Opt_In"], "No")

    def test_no_direct_feed_can_supply_published_count(self):
        from clearparcel.datawatch import dashboard
        with patch.object(dashboard, "_mngac_source", return_value=("county-direct",{})), \
             patch.object(dashboard, "_snapshot_gac_view") as projection:
            summary = dashboard._participation_summary({"sources":{"county-direct":{}}})
            self.assertIsNone(summary["published_parcel_count"])
            projection.assert_not_called()

    def test_public_projection_revalidates(self):
        from clearparcel.datawatch.public_projection import sanitize_public_render_state
        records = p.parse_rows(self.features)
        records["Aitkin"]["secret"] = "DO NOT PUBLISH"
        state = {"sources":{p.SOURCE_ID:{"id":p.SOURCE_ID,"status":"ok","county_records":records,
                                        "catalog_observed_at":self.observed}}}
        projected = sanitize_public_render_state(state)["sources"][p.SOURCE_ID]
        self.assertNotIn("secret", projected["county_records"]["Aitkin"])
        self.assertEqual(len(projected["county_records"]),87)
        records["Aitkin"]["FIPS"] = "999"
        self.assertNotIn("county_records",sanitize_public_render_state(state)["sources"][p.SOURCE_ID])
