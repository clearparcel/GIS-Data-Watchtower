import io
import json
import sys
import unittest
import urllib.parse
import zipfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import clearparcel.datawatch.watch as watch
from clearparcel.datawatch.dashboard import _snapshot_csv, _snapshot_xlsx, render_mngac
from clearparcel.datawatch.gac_standards import gac_defaults, load_gac_standard
from clearparcel.datawatch.public_dashboard import sanitize_public_render_state
from clearparcel.datawatch.public_publish import _snapshot_is_superseded


class GACStandardsTests(unittest.TestCase):
    def test_official_address_and_road_schema_inventory(self):
        address = load_gac_standard("address")
        road = load_gac_standard("road")
        self.assertEqual(address["standard"]["version"], "1.3.2")
        self.assertEqual(address["standard"]["field_count"], 53)
        self.assertEqual(len(address["fields"]), 53)
        self.assertEqual(sum(x["inclusion"] == "Mandatory" for x in address["fields"]), 18)
        self.assertIn("ADD_ID", {x["field"] for x in address["fields"]})
        self.assertIn("GIS911POC", {x["field"] for x in address["fields"]})

        self.assertEqual(road["standard"]["version"], "1.1.1")
        self.assertEqual(road["standard"]["field_count"], 73)
        self.assertEqual(len(road["fields"]), 73)
        self.assertEqual(sum(x["inclusion"] == "Mandatory" for x in road["fields"]), 34)
        self.assertIn("ROADSEG_ID", {x["field"] for x in road["fields"]})
        self.assertIn("CO_NAME_L", {x["field"] for x in road["fields"]})
        self.assertIn("CO_NAME_R", {x["field"] for x in road["fields"]})

    def test_routine_defaults_are_provider_tuned(self):
        self.assertEqual(gac_defaults("parcel")["routine_batch_size"], 12)
        self.assertEqual(gac_defaults("parcel")["routine_population_scope"], "all")
        self.assertEqual(gac_defaults("address")["routine_batch_size"], 12)
        self.assertEqual(gac_defaults("address")["routine_population_scope"], "mandatory")
        self.assertEqual(gac_defaults("address")["routine_text_population_mode"], "nonblank")
        self.assertEqual(gac_defaults("road")["routine_batch_size"], 12)
        self.assertEqual(gac_defaults("road")["routine_population_scope"], "mandatory")
        self.assertEqual(gac_defaults("road")["routine_text_population_mode"], "nonblank")

    def test_generic_address_and_road_statistics_support_routine_and_nonblank_modes(self):
        self.assertEqual(
            watch._gac_statistic(
                {"data_type": "Text", "field": "ST_NAME"}, "st_name", "address",
                text_population_mode="non_null",
            ),
            ("count", "st_name"),
        )
        self.assertEqual(
            watch._gac_statistic(
                {"data_type": "Text", "field": "ST_NAME"}, "st_name", "address",
                text_population_mode="nonblank",
            ),
            ("count", "NULLIF(st_name, '')"),
        )
        self.assertEqual(
            watch._gac_statistic({"data_type": "Integer", "field": "ANUMBER"}, "anumber", "address"),
            ("count", "anumber"),
        )
        self.assertEqual(
            watch._gac_statistic(
                {"data_type": "Text", "field": "ST_NAME"}, "st_name", "road",
                text_population_mode="non_null",
            ),
            ("count", "st_name"),
        )
        self.assertEqual(
            watch._gac_statistic({"data_type": "Text", "field": "OWNER_NAME"}, "OWNER_NAME", "parcel")[0],
            "sum",
        )

    def test_address_completeness_uses_generic_bounded_grouped_statistics(self):
        response = {"features": [{
            "attributes": {
                "CO_NAME": "Aitkin", "CO_CODE": "27001", "record_count": 10,
                "p0": 10, "p1": 9, "p2": 8, "p3": 10, "p4": 10,
            }
        }]}
        fields = ["OBJECTID", "CO_NAME", "CO_CODE", "ADD_ID", "ANUMBER", "ST_NAME"]
        with patch.object(watch, "_json_request", return_value=(response, {"status": 200})) as request:
            result = watch._arcgis_gac_completeness(
                "https://example.invalid/FeatureServer/0",
                fields,
                "OBJECTID",
                30,
                standard_key="address",
            )
        self.assertEqual(request.call_count, 1)
        self.assertIn("groupByFieldsForStatistics=CO_NAME&outFields=CO_NAME", request.call_args.args[0])
        self.assertNotIn("groupByFieldsForStatistics=CO_NAME%2CCO_CODE", request.call_args.args[0])
        self.assertEqual(result["standard_key"], "address")
        self.assertEqual(result["field_count"], 53)
        self.assertEqual(result["mandatory_field_count"], 18)
        self.assertEqual(result["covered_counties"], 1)
        self.assertEqual(result["counties"]["Aitkin"]["fields"]["ADD_ID"]["percent"], 100.0)

    def test_road_completeness_uses_both_sides_and_unique_statewide_totals(self):
        schema = {"standard": {"key": "road"}, "fields": [
            {"field": "ROADSEG_ID", "inclusion": "Mandatory", "data_type": "Text"},
            {"field": "ROUTESPEED", "inclusion": "Mandatory", "data_type": "Integer"},
        ]}
        # A county can appear on either side, or on both. Raw aliases must
        # canonicalize before deduplication. Neither recognized side -> excluded.
        rows = [
            ("Olmsted", "Olmsted", 10, 10, 8),
            ("Olmsted", "Winona", 3, 3, 1),
            ("Winona", "Olmsted", 2, 2, 2),
            (None, "Pine", 4, 4, 2),
            ("Out of Jurisdiction", "Winona", 1, 1, 0),
            ("Saint Louis", "St. Louis", 5, 4, 3),
            ("Howard", None, 2, 2, 1),
            (None, None, 1, 1, 0),
        ]
        def response(index):
            return {"features": [{"attributes": {"CO_NAME_L": l, "CO_NAME_R": r,
                "record_count": n, "p0": values[index]}} for l, r, n, *values in rows]}
        fields = ["OBJECTID", "CO_NAME_L", "CO_NAME_R", "ROADSEG_ID", "ROUTESPEED"]
        with patch.object(watch, "load_gac_standard", return_value=schema), \
             patch.object(watch, "_json_request", side_effect=[(response(0), {}), (response(1), {})]) as request:
            result = watch._arcgis_gac_completeness("https://example.invalid/FeatureServer/1", fields,
                "OBJECTID", 30, standard_key="road", batch_size=1)
        self.assertEqual(request.call_count, 2)
        for call in request.call_args_list:
            query = urllib.parse.parse_qs(urllib.parse.urlsplit(call.args[0]).query)
            self.assertEqual(query["groupByFieldsForStatistics"], ["CO_NAME_L,CO_NAME_R"])
            self.assertEqual(query["returnGeometry"], ["false"])
        self.assertEqual(result["road_attribution_basis"], "either-side")
        self.assertEqual(result["record_count"], 25)
        self.assertEqual(result["county_association_count"], 30)
        self.assertEqual(result["unrepresented_group_record_count"], 3)
        self.assertEqual(result["covered_counties"], 4)
        self.assertEqual(result["fields"]["ROADSEG_ID"]["populated"], 24)
        self.assertEqual(result["fields"]["ROUTESPEED"]["populated"], 16)
        self.assertEqual(result["mandatory_population_percent"], 80.0)
        counts = {name: tuple(row[k] for k in ("record_count", "left_association_count", "right_association_count", "both_association_count"))
                  for name, row in result["counties"].items()}
        self.assertEqual(counts, {"Olmsted": (15, 13, 12, 10), "Winona": (6, 2, 4, 0),
                                  "Pine": (4, 0, 4, 0), "St. Louis": (5, 5, 5, 5)})
        self.assertEqual(result["counties"]["Pine"]["fields"]["ROUTESPEED"]["percent"], 50.0)
        self.assertEqual(result["counties"]["Olmsted"]["fields"]["ROUTESPEED"]["record_count"], 15)
        self.assertEqual(result["counties"]["Olmsted"]["fields"]["ROUTESPEED"]["populated"], 11)

    def test_road_pair_response_fails_closed_on_truncation_duplicate_or_missing_side(self):
        fields = ["OBJECTID", "CO_NAME_L", "CO_NAME_R", "ROADSEG_ID"]
        attrs = {"CO_NAME_L": "Pine", "CO_NAME_R": "Pine", "record_count": 10,
                 "p0": 10, "p1": 10, "p2": 10}
        for response, message in [
            ({"exceededTransferLimit": True, "features": []}, "transfer limit"),
            ({"features": [{"attributes": attrs}, {"attributes": attrs}]}, "Duplicate road GAC"),
            ({"features": [{"attributes": {k: v for k, v in attrs.items() if k != "CO_NAME_R"}}]}, "right county-name"),
        ]:
            with self.subTest(message=message), patch.object(watch, "_json_request", return_value=(response, {})):
                with self.assertRaisesRegex(RuntimeError, message):
                    watch._arcgis_gac_completeness("https://example.invalid/FeatureServer/1", fields, "OBJECTID", 30, standard_key="road")
        with self.assertRaisesRegex(RuntimeError, "right county-name"):
            watch._arcgis_gac_completeness("https://example.invalid/FeatureServer/1", ["OBJECTID", "CO_NAME_L", "ROADSEG_ID"], "OBJECTID", 30, standard_key="road")

    def test_road_pair_batches_reject_changed_pair_identity_even_if_county_totals_match(self):
        schema = {"standard": {"key": "road"}, "fields": [
            {"field": "ROADSEG_ID", "inclusion": "Mandatory", "data_type": "Text"},
            {"field": "ROUTESPEED", "inclusion": "Mandatory", "data_type": "Integer"},
        ]}
        def response(left, right):
            return {"features": [{"attributes": {"CO_NAME_L": left, "CO_NAME_R": right, "record_count": 5, "p0": 5}}]}
        with patch.object(watch, "load_gac_standard", return_value=schema), \
             patch.object(watch, "_json_request", side_effect=[(response("Olmsted", "Winona"), {}), (response("Winona", "Olmsted"), {})]):
            with self.assertRaisesRegex(RuntimeError, "inconsistent county pairs"):
                watch._arcgis_gac_completeness("https://example.invalid/FeatureServer/1", ["OBJECTID", "CO_NAME_L", "CO_NAME_R", "ROADSEG_ID", "ROUTESPEED"], "OBJECTID", 30, standard_key="road", batch_size=1)

    def test_road_layer_reconciles_unique_counts_and_participation(self):
        layer = {"name": "Roads", "fields": [], "geometryType": "esriGeometryPolyline"}
        result = {"standard_key": "road", "road_attribution_basis": "either-side",
                  "record_count": 25, "unrepresented_group_record_count": 3,
                  "county_association_count": 30,
                  "counties": {"Olmsted": {}, "Pine": {}, "Winona": {}, "St. Louis": {}}}
        metadata = {"Olmsted": {"gac_open": True, "ng911_upload": True},
                    "Pine": {"gac_open": False, "ng911_upload": True},
                    "Winona": {"gac_open": None, "ng911_upload": True}}
        source = {"id": "s", "name": "Roads", "adapter": "arcgis_layer",
                  "url": "https://example.invalid/FeatureServer/0", "count": True,
                  "gac_completeness": {"standard": "road", "metadata_url": "https://example.invalid/FeatureServer/1"}}
        import copy
        for layer_count in (27, 28, 29):
            with self.subTest(layer_count=layer_count), \
                 patch.object(watch, "_json_request", return_value=(layer, {"status": 200, "elapsed_ms": 1, "headers": {}})), \
                 patch.object(watch, "_arcgis_count_query", return_value=layer_count), \
                 patch.object(watch, "_arcgis_gac_completeness", return_value=copy.deepcopy(result)), \
                 patch.object(watch, "_arcgis_gac_metadata", return_value=metadata):
                checked = watch._arcgis_layer(source, 5)
                if layer_count == 28:
                    data = checked["gac_completeness"]
                    self.assertEqual(data["record_count"], 25)
                    self.assertEqual(data["ungrouped_record_count"], 3)
                    self.assertEqual(data["metadata_summary"]["associated_non_opt_in_counties"], 1)
                    self.assertEqual(data["metadata_summary"]["associated_unknown_opt_in_counties"], 2)
                else:
                    self.assertEqual(checked["gac_check_status"], "error")
                    self.assertIsNone(checked["gac_completeness"])

    def test_public_road_projection_distinguishes_legacy_and_either_side(self):
        from clearparcel.datawatch.public_projection import _sanitize_gac
        from clearparcel.datawatch.gac_projection import project_gac
        from clearparcel.datawatch.dashboard_gac import _gac_county_payload
        from clearparcel.datawatch.gac_standards import observation_grouping_note
        import copy
        legacy = {"standard_key": "road", "fields": {"ROADSEG_ID": {"record_count": 19, "populated": 19}},
                  "counties": {"Pine": {"record_count": 19, "fields": {"ROADSEG_ID": {"record_count": 19, "populated": 19}}}},
                  "county_metadata": {"Pine": {"gac_open": False, "ng911_upload": True}}}
        old = project_gac(_sanitize_gac(legacy))
        self.assertEqual(old["road_attribution_basis"], "left-side-only (legacy)")
        self.assertNotIn("road_attribution_basis", legacy)
        self.assertNotIn("right_association_count", old["counties"]["Pine"])
        self.assertIn("Legacy road observation", observation_grouping_note("road", old))
        new = copy.deepcopy(legacy)
        new.update(road_attribution_basis="either-side", county_association_count=32, record_count=32)
        new["counties"]["Pine"].update(record_count=32, left_association_count=19,
                                        right_association_count=13, both_association_count=0)
        projected = project_gac(_sanitize_gac(new))
        county = _gac_county_payload({}, "road", "Pine", data=projected)
        self.assertEqual(projected["county_association_count"], 32)
        self.assertEqual(county["road_attribution_basis"], "either-side")
        self.assertEqual(county["road_countywide_coverage"], "not-established")
        self.assertEqual(county["county"]["both_association_count"], 0)
        self.assertEqual(county["county"]["record_count"], 32)
        self.assertIs(county["metadata"]["gac_open"], False)
        self.assertIs(county["metadata"]["ng911_upload"], True)
        new["road_attribution_basis"] = "unexpected-method"
        self.assertEqual(project_gac(_sanitize_gac(new))["road_attribution_basis"], "unknown")
        address = copy.deepcopy(legacy)
        address["standard_key"] = "address"
        self.assertNotIn("road_attribution_basis", project_gac(_sanitize_gac(address)))
        malformed = copy.deepcopy(address)
        malformed.pop("standard_key")
        malformed["standard"] = "malformed standard metadata"
        self.assertNotIn("road_attribution_basis", project_gac(_sanitize_gac(malformed)))

    def test_nonparcel_text_population_uses_nullif_count_without_second_pass(self):
        fields = ["OBJECTID", "CO_NAME", "ADD_ID", "ST_NAME"]
        response = {"features": [{
            "attributes": {"CO_NAME": "Aitkin", "record_count": 10, "p0": 8, "p1": 9, "p2": 10}
        }]}
        with patch.object(
            watch, "_json_request", return_value=(response, {"status": 200})
        ) as request:
            result = watch._arcgis_gac_completeness(
                "https://example.invalid/FeatureServer/0",
                fields,
                "OBJECTID",
                30,
                standard_key="address",
                text_population_mode="nonblank",
            )
        self.assertEqual(request.call_count, 1)
        add_id = result["counties"]["Aitkin"]["fields"]["ADD_ID"]
        self.assertEqual(add_id["populated"], 8)
        self.assertEqual(add_id["percent"], 80.0)
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(request.call_args.args[0]).query)
        statistics = json.loads(query["outStatistics"][0])
        self.assertTrue(any(
            stat["statisticType"] == "count" and "NULLIF(ADD_ID, '')" == stat["onStatisticField"]
            for stat in statistics
        ))

    def test_statistics_truncation_fails_closed(self):
        fields = ["OBJECTID", "CO_NAME", "ADD_ID"]
        response = {"exceededTransferLimit": True, "features": [{
            "attributes": {"CO_NAME": "Aitkin", "record_count": 100, "p0": 100}
        }]}
        with patch.object(watch, "_json_request", return_value=(response, {"status": 200})):
            with self.assertRaisesRegex(RuntimeError, "exceeded the provider transfer limit"):
                watch._arcgis_gac_completeness(
                    "https://example.invalid/FeatureServer/0", fields, "OBJECTID", 30,
                    standard_key="address",
                )

    def test_statistics_batches_must_agree_on_counties_and_denominators(self):
        schema = {"standard": {"key": "address"}, "fields": [
            {"field": "ADD_ID", "inclusion": "Mandatory", "data_type": "Integer"},
            {"field": "ANUMBER", "inclusion": "Mandatory", "data_type": "Integer"},
        ]}
        defaults = {"routine_batch_size": 1, "routine_population_scope": "mandatory",
                    "routine_text_population_mode": "nonblank", "county_name_field": "CO_NAME",
                    "county_code_field": None, "grouping_note": "test"}
        responses = [
            {"features": [{"attributes": {"CO_NAME": "Aitkin", "record_count": 100, "p0": 100}}]},
            {"features": [{"attributes": {"CO_NAME": "Aitkin", "record_count": 101, "p0": 100}}]},
        ]
        with patch.object(watch, "load_gac_standard", return_value=schema), \
             patch.object(watch, "gac_defaults", return_value=defaults), \
             patch.object(watch, "_json_request", side_effect=[(x, {"status": 200}) for x in responses]):
            with self.assertRaisesRegex(RuntimeError, "inconsistent county groups or record counts"):
                watch._arcgis_gac_completeness(
                    "https://example.invalid/FeatureServer/0", ["OBJECTID", "CO_NAME", "ADD_ID", "ANUMBER"],
                    "OBJECTID", 30, standard_key="address", batch_size=1,
                )

    def test_mandatory_full_uses_exact_counts_not_rounded_percentages(self):
        schema = {"standard": {"key": "address"}, "fields": [
            {"field": "ADD_ID", "inclusion": "Mandatory", "data_type": "Integer"},
        ]}
        defaults = {"routine_batch_size": 1, "routine_population_scope": "mandatory",
                    "routine_text_population_mode": "nonblank", "county_name_field": "CO_NAME",
                    "county_code_field": None, "grouping_note": "test"}
        response = {"features": [{"attributes": {
            "CO_NAME": "Aitkin", "record_count": 100000, "p0": 99999,
        }}]}
        with patch.object(watch, "load_gac_standard", return_value=schema), \
             patch.object(watch, "gac_defaults", return_value=defaults), \
             patch.object(watch, "_json_request", return_value=(response, {"status": 200})):
            result = watch._arcgis_gac_completeness(
                "https://example.invalid/FeatureServer/0", ["OBJECTID", "CO_NAME", "ADD_ID"],
                "OBJECTID", 30, standard_key="address",
            )
        county = result["counties"]["Aitkin"]
        self.assertEqual(county["fields"]["ADD_ID"]["percent"], 100.0)
        self.assertEqual(county["mandatory_fields_full"], 0)

    def test_gac_metadata_separates_ng911_open_opt_in_and_submission(self):
        response = {"features": [{
            "attributes": {
                "agency_county": "Olmsted", "county_name": "Olmsted",
                "county_code": "109", "county_fips": "27109",
                "gac_open": "Yes", "ng911_upload": "true",
                "s2e_date_adp": 1790899200000,
            }
        }]}
        with patch.object(watch, "_json_request", return_value=(response, {"status": 200})):
            result = watch._arcgis_gac_metadata(
                "https://example.invalid/FeatureServer/0",
                30,
                standard_key="address",
            )
        row = result["Olmsted"]
        self.assertIs(row["gac_open"], True)
        self.assertIs(row["ng911_upload"], True)
        self.assertTrue(row["submitted_at"].startswith("2026-10-02"))

    def test_public_projection_allowlists_gac_metadata_and_retirement(self):
        state = {
            "schema_version": 3,
            "generated_at": "2026-10-07T15:00:00+00:00",
            "overall": "ok",
            "counts": {"ok": 1, "warn": 0, "error": 0},
            "workers": {},
            "retired_sources": {
                "old-road": {"worker": "cloud", "retired_at": "2026-10-07T14:00:00+00:00", "secret": "DROP"}
            },
            "sources": {
                "addresses": {
                    "id": "addresses", "name": "Addresses", "status": "ok",
                    "gac_completeness": {
                        "standard_key": "address",
                        "standard": {
                            "key": "address", "name": "Address", "short_name": "Address",
                            "version": "1.3.2", "published": "2024-10-25",
                            "source_url": "https://example.com/standard",
                        },
                        "method": "grouped",
                        "record_count": 1, "field_count": 53, "covered_counties": 1,
                        "mandatory_field_count": 18,
                        "source_feature_count": 2, "ungrouped_record_count": 1,
                        "field_population_percent": 90.0, "mandatory_population_percent": 99.0,
                        "fields": {
                            "ADD_ID": {
                                "label": "Address Unique Identifier", "section": 1,
                                "section_name": "Identification Elements", "inclusion": "Mandatory",
                                "data_type": "Text", "present_in_source_schema": True,
                                "populated": 1, "record_count": 1, "percent": 100.0,
                                "counties_with_values": 1, "counties_covered": 1,
                            }
                        },
                        "counties": {
                            "Olmsted": {
                                "record_count": 1, "fields_with_values": 1, "field_count": 53,
                                "mandatory_fields_full": 1, "mandatory_field_count": 18,
                                "field_population_percent": 90.0, "mandatory_population_percent": 99.0,
                                "fields": {"ADD_ID": {"populated": 1, "record_count": 1, "percent": 100.0}},
                            }
                        },
                        "county_metadata": {
                            "Olmsted": {
                                "county_name": "Olmsted", "county_code": "109", "county_fips": "27109",
                                "gac_open": True, "ng911_upload": True,
                                "submitted_at": "2026-10-02T00:00:00+00:00",
                                "secret": "DROP",
                            }
                        },
                        "metadata_summary": {
                            "metadata_counties": 87, "ng911_participants": 85,
                            "gac_open_counties": 56, "represented_without_gac_open": 0,
                            "gac_open_without_representation": 55, "secret": 99,
                        },
                        "statistics_queries": 5,
                    },
                }
            },
        }
        public = sanitize_public_render_state(state)
        self.assertEqual(public["retired_sources"]["old-road"], {
            "worker": "cloud", "retired_at": "2026-10-07T14:00:00+00:00"
        })
        gac = public["sources"]["addresses"]["gac_completeness"]
        self.assertEqual(gac["standard"]["version"], "1.3.2")
        self.assertEqual(gac["source_feature_count"], 2)
        self.assertEqual(gac["ungrouped_record_count"], 1)
        self.assertEqual(gac["metadata_summary"]["ng911_participants"], 85)
        self.assertEqual(gac["metadata_summary"]["gac_open_counties"], 56)
        self.assertNotIn("secret", gac["metadata_summary"])
        self.assertTrue(gac["county_metadata"]["Olmsted"]["gac_open"])
        self.assertNotIn("secret", gac["county_metadata"]["Olmsted"])
        self.assertNotIn("statistics_queries", gac)

    def test_public_snapshot_requires_explicit_newer_retirement_for_omission(self):
        current = {
            "generated_at": "2026-10-07T14:00:00+00:00",
            "workers": {},
            "sources": {"roads": {"checked_at": "2026-10-07T14:00:00+00:00"}},
        }
        candidate = {
            "generated_at": "2026-10-07T15:00:00+00:00",
            "workers": {}, "sources": {}, "retired_sources": {},
        }
        self.assertTrue(_snapshot_is_superseded(candidate, current))
        candidate["retired_sources"]["roads"] = {
            "worker": "cloud", "retired_at": "2026-10-07T15:00:00+00:00"
        }
        self.assertFalse(_snapshot_is_superseded(candidate, current))

        current_retired = {
            "generated_at": "2026-10-07T15:00:00+00:00",
            "workers": {}, "sources": {},
            "retired_sources": {
                "roads": {"worker": "cloud", "retired_at": "2026-10-07T15:00:00+00:00"}
            },
        }
        dropped_tombstone = {
            "generated_at": "2026-10-07T16:00:00+00:00",
            "workers": {}, "sources": {}, "retired_sources": {},
        }
        self.assertTrue(_snapshot_is_superseded(dropped_tombstone, current_retired))

    def test_address_and_road_dashboard_surface_from_generic_state(self):
        def state_for(key, county_fields):
            schema = load_gac_standard(key)
            first = schema["fields"][0]
            return {
                "generated_at": "2026-10-07T15:00:00+00:00",
                "sources": {
                    key: {
                        "checked_at": "2026-10-07T15:00:00+00:00",
                        "gac_completeness": {
                            "standard_key": key,
                            "standard": schema["standard"],
                            "record_count": 10, "field_count": len(schema["fields"]),
                            "covered_counties": 1,
                            "mandatory_field_count": sum(x["inclusion"] == "Mandatory" for x in schema["fields"]),
                            "field_population_percent": 50.0, "mandatory_population_percent": 80.0,
                            "fields": {
                                first["field"]: {
                                    "label": first["label"], "section": first["section"],
                                    "section_name": first["section_name"], "inclusion": first["inclusion"],
                                    "data_type": first["data_type"], "populated": 10,
                                    "record_count": 10, "percent": 100.0,
                                    "counties_with_values": 1, "counties_covered": 1,
                                }
                            },
                            "counties": {
                                "Olmsted": {
                                    "record_count": 10, "fields_with_values": 1,
                                    "field_count": len(schema["fields"]),
                                    "mandatory_population_percent": 80.0,
                                    "field_population_percent": 50.0,
                                    "fields": {first["field"]: {"populated": 10, "record_count": 10, "percent": 100.0}},
                                }
                            },
                            "county_metadata": {
                                "Olmsted": {
                                    "gac_open": True, "ng911_upload": True,
                                    "submitted_at": "2026-10-02T00:00:00+00:00",
                                }
                            },
                        },
                    }
                },
            }

        for key, text in (("address", "Address Point"), ("road", "Road Centerline")):
            with self.subTest(key=key):
                state = state_for(key, {})
                with patch("clearparcel.datawatch.dashboard._dashboard_state", return_value=state):
                    page = render_mngac({"_public_mode": True}, key, view="statewide")
                self.assertIn(text, page)
                self.assertIn("NG911 participants", page)
                self.assertIn(f"standard={key}", page)
                if key == "road":
                    self.assertIn("Legacy road observation", page)
                    self.assertIn("not countywide network coverage", page)
                    state["sources"][key]["gac_completeness"]["road_attribution_basis"] = "either-side"
                    with patch("clearparcel.datawatch.dashboard._dashboard_state", return_value=state):
                        corrected = render_mngac({"_public_mode": True}, key, view="statewide")
                    self.assertIn("either side (CO_NAME_L or CO_NAME_R)", corrected)
                    self.assertNotIn("Legacy road observation", corrected)


    def test_county_exports_include_generic_address_and_road_gac_data(self):
        def payload(key, records, pct, open_flag):
            schema = load_gac_standard(key)
            first = next(x for x in schema["fields"] if x["inclusion"] == "Mandatory")
            field_stats = {
                "populated": records, "record_count": records, "percent": 100.0,
            }
            return {
                "standard_key": key,
                "standard": schema["standard"],
                "population_scope": "mandatory",
                "covered_counties": 1,
                "record_count": records,
                "field_count": len(schema["fields"]),
                "mandatory_field_count": sum(x["inclusion"] == "Mandatory" for x in schema["fields"]),
                "mandatory_population_percent": pct,
                "fields": {
                    first["field"]: {
                        "label": first["label"], "section_name": first["section_name"],
                        "inclusion": first["inclusion"], "data_type": first["data_type"],
                        "present_in_source_schema": True, "population_scanned": True,
                        "populated": records, "record_count": records, "percent": 100.0,
                        "counties_with_values": 1, "counties_covered": 1,
                    }
                },
                "county": {
                    "record_count": records,
                    "field_count": len(schema["fields"]),
                    "mandatory_population_percent": pct,
                    "fields": {first["field"]: field_stats},
                },
                "metadata": {
                    "ng911_upload": True, "gac_open": open_flag,
                    "submitted_at": "2026-05-20T00:00:00+00:00",
                },
            }

        snapshot = {
            "county": "Olmsted",
            "status": "ok",
            "actively_monitored": False,
            "monitoring_path_label": "None",
            "parcel_access": {},
            "direct_sources": [],
            "contacts": [],
            "mngac": None,
            "gac": {
                "address": payload("address", 100, 97.21, True),
                "road": payload("road", 50, 95.94, False),
            },
        }
        csv_text = _snapshot_csv(snapshot)
        self.assertIn("address_record_count", csv_text)
        self.assertIn("road_mandatory_population_percent", csv_text)
        self.assertIn("97.21", csv_text)
        self.assertIn("95.94", csv_text)
        self.assertIn("left-side-only (legacy)", csv_text)
        from clearparcel.datawatch.dashboard_exports import _gac_xlsx_sheets, _mngac_csv
        road = snapshot["gac"]["road"]
        road["road_attribution_basis"] = "either-side"
        road["county"].update(left_association_count=40, right_association_count=20, both_association_count=10)
        csv_text = _snapshot_csv(snapshot)
        import csv
        row = next(csv.DictReader(io.StringIO(csv_text)))
        self.assertEqual(row["road_attribution_basis"], "either-side")
        self.assertEqual(row["road_right_association_count"], "20")
        headers, *rows = dict(_gac_xlsx_sheets(snapshot))["GAC Counties"]
        row = next(dict(zip(headers, r)) for r in rows if r[0] == "road")
        self.assertEqual(row["Road attribution basis"], "either-side")
        self.assertEqual(row["Road right associations"], 20)
        self.assertIn("either-side", _mngac_csv(road, standard_key="road"))

        xlsx = _snapshot_xlsx(snapshot)
        with zipfile.ZipFile(io.BytesIO(xlsx)) as archive:
            workbook = archive.read("xl/workbook.xml").decode("utf-8")
        for sheet in ("GAC Standards", "GAC Counties", "GAC Fields", "GAC Detail"):
            self.assertIn(sheet, workbook)


if __name__ == "__main__":
    unittest.main()
