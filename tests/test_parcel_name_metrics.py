"""Aggregate-only owner/taxpayer and standardized identifier reporting."""
import csv
import io
import unittest
from unittest.mock import patch
from clearparcel.datawatch.parcel_name_metrics import normalized_direct_profiles, standard_parcel_metrics
from clearparcel.datawatch.public_projection import sanitize_public_render_state
from clearparcel.datawatch.dashboard_exports import _snapshot_csv, _gac_xlsx_sheets
from clearparcel.datawatch.dashboard_gac import _gac_county_payload
from clearparcel.datawatch.dashboard import render_mngac


def synthetic():
    counts = {"STATE_PIN": 10, "COUNTY_PIN": 9, "OWNER_NAME": 8, "TAX_NAME": 0}
    county = {"record_count": 10, "fields": {k: {"populated": v, "record_count": 10, "percent": v*10, "population_scanned": True} for k,v in counts.items()}}
    return {"standard_key": "parcel", "covered_counties": 1, "record_count": 10, "fields": {k: {"population_scanned": True, "record_count": 10, "populated": v} for k,v in counts.items()}, "counties": {"Murray": county}, "observed_at": "2026-12-07T11:02:05+00:00"}

class ParcelNameMetricTests(unittest.TestCase):
    def test_legacy_tax_name_is_reclassified_not_duplicated(self):
        original = {"owner": {"field": "TAX_NAME", "missing": 2, "populated": 8, "complete_percent": 80.0}}
        projected = normalized_direct_profiles(original)
        self.assertIn("owner", original)
        self.assertNotIn("owner", projected)
        self.assertEqual(projected["taxpayer"]["populated"], 8)
        public = sanitize_public_render_state({"sources": {"x": {"category": "Parcels", "completeness_profiles": original}}})
        self.assertEqual(public["sources"]["x"]["completeness_profiles"], projected)
        self.assertEqual(sanitize_public_render_state(public), public)
        self.assertEqual(normalized_direct_profiles({"owner":{"field":"OWNER_ID","populated":10}}), {})

    def test_measured_zero_and_unknown_stay_distinct(self):
        data = synthetic(); county = data["counties"]["Murray"]
        m = standard_parcel_metrics(county, data["fields"])
        self.assertEqual(m["TAX_NAME"]["populated"], 0)
        self.assertEqual(m["TAX_NAME"]["percent"], 0.0)
        self.assertIsNone(m["EXP_DATE"]["populated"])
        self.assertIsNone(standard_parcel_metrics({}, data["fields"])["OWNER_NAME"]["populated"])
        county["fields"]["OWNER_NAME"]["record_count"] = 9
        self.assertIsNone(standard_parcel_metrics(county, data["fields"])["OWNER_NAME"]["percent"])

    def test_json_csv_workbook_and_county_view_agree(self):
        data = synthetic(); payload = _gac_county_payload({}, "parcel", "Murray", data=data)
        self.assertEqual(payload["parcel_field_population"]["OWNER_NAME"]["populated"], 8)
        self.assertEqual(payload["parcel_field_population"]["TAX_NAME"]["populated"], 0)
        snapshot = {"county":"Murray", "gac":{"parcel":payload}}
        row = next(csv.DictReader(io.StringIO(_snapshot_csv(snapshot))))
        self.assertEqual(row["parcel_owner_name_populated"], "8")
        self.assertEqual(row["parcel_tax_name_populated"], "0")
        self.assertEqual(row["parcel_exp_date_populated"], "")
        rows = dict(_gac_xlsx_sheets({"gac":{"parcel":data}}))["Parcel PIN and name coverage"]
        by_field = {r[1]:r for r in rows[1:]}
        self.assertEqual(by_field["OWNER_NAME"][2:5], [8,10,80.0])
        self.assertEqual(by_field["TAX_NAME"][2:5], [0,10,0.0])
        state = {"sources":{"mn-state-parcels":{"category":"Parcels","status":"ok","gac_completeness":data}}}
        with patch("clearparcel.datawatch.dashboard._dashboard_state", return_value=state):
            page = render_mngac({"_public_mode":True}, "parcel", county="murray")
        self.assertIn("Identifier, owner and taxpayer field population",page)
        self.assertIn("TAX_NAME</th><td>0</td><td>10</td><td>0.00%",page)
