"""Endpoint and permission presentation regressions; no network access."""
import datetime as dt
import json
import unittest
from clearparcel.datawatch.parcel_access import CountyPermission, load_parcel_access
from clearparcel.datawatch.county_profiles import compose_county_profiles, FreshnessPolicy
from clearparcel.datawatch.direct_gac_schema import direct_schema_assessment, load_direct_schema_assessments
from clearparcel.datawatch.public_projection import sanitize_public_render_state
from clearparcel.datawatch.source_identity import endpoint_match

NOW = dt.datetime(2026, 12, 6, 12, tzinfo=dt.timezone.utc)
DOUGLAS = 'https://services2.arcgis.com/8iQOd6RvhPL17pJd/arcgis/rest/services/Douglas_County_MN_Open_Data_Parcels/FeatureServer/0'
KOOCH = 'https://services3.arcgis.com/8mdusDCY0WncdJVw/arcgis/rest/services/KoochichingCountyParcelDataPublish/FeatureServer/0'

def state(slug, url=None, **extra):
    sid = 'mn-' + slug + '-parcels-direct'
    row = {'id': sid, 'name': slug + ' parcels', 'county_slug': slug, 'category': 'Parcels',
           'adapter': 'arcgis_layer', 'status': 'ok', 'feature_count': 42, 'checked_at': NOW.isoformat(), **extra}
    if url is not None: row['url'] = url
    return sid, {'sources': {sid: row}, 'generated_at': NOW.isoformat()}

class EndpointReconciliationTests(unittest.TestCase):
    def profile(self, saved, slug):
        return compose_county_profiles(saved, load_parcel_access(), now=NOW, freshness_policy=FreshnessPolicy())[slug]

    def test_exact_endpoint_only_format_query_ignored(self):
        self.assertIs(endpoint_match({'url': DOUGLAS + '?f=pjson'}, [DOUGLAS]), True)
        for url in (DOUGLAS[:-1]+'1', DOUGLAS+'?token=PRIVATE', DOUGLAS.replace('FeatureServer','MapServer'), DOUGLAS.replace('https','http')):
            self.assertIs(endpoint_match({'url': url}, [DOUGLAS]), False)
        self.assertIsNone(endpoint_match({}, [DOUGLAS]))
        self.assertIs(endpoint_match({'url': DOUGLAS, 'provenance': {'source_url': KOOCH}}, [DOUGLAS]), False)
        self.assertIs(endpoint_match({'url': DOUGLAS, 'rate_limited': True}, [DOUGLAS]), False)

    def test_douglas_exact_join_survives_public_projection(self):
        sid, saved = state('douglas', DOUGLAS+'?f=json')
        public = sanitize_public_render_state(saved)
        self.assertEqual(public, sanitize_public_render_state(public))
        self.assertNotIn('url', public['sources'][sid])
        self.assertIs(public['sources'][sid]['public_audit_endpoint_match'], True)
        for version in (saved, public):
            profile = self.profile(version, 'douglas')
            row = profile['county_arcgis_rest']['sources'][0]
            self.assertEqual((row['monitored_source_id'], row['feature_count']), (sid, 42))
            self.assertIsNone(profile['county_download']['sources'][0]['feature_count'])
            self.assertIn('ArcGIS Online hosted', profile['monitoring']['permission_note'])
            self.assertNotIn('Awaiting county permission', profile['monitoring']['permission_note'])

    def test_koochiching_hosted_source_not_county_server_audit(self):
        sid, saved = state('koochiching', KOOCH)
        public = sanitize_public_render_state(saved)
        self.assertIs(public['sources'][sid]['public_audit_endpoint_match'], False)
        self.assertNotIn(KOOCH, json.dumps(public))
        for version in (saved, public):
            p = self.profile(version, 'koochiching')
            rows = p['county_arcgis_rest']['sources']
            self.assertIsNone(rows[0]['feature_count'])
            self.assertEqual([row['feature_count'] for row in rows if row['inventory_id'] and row['monitored_source_id']==sid], [42])
            self.assertEqual(p['direct_gac_schema'][0]['status'], 'not-assessed')
            self.assertNotIn('standard_fields_present', p['direct_gac_schema'][0])
            self.assertIn('ArcGIS Online', p['monitoring']['permission_note'])

    def test_legacy_unknown_endpoint_does_not_inherit_schema_or_product(self):
        for slug in ('douglas','koochiching'):
            sid, saved = state(slug)
            p = self.profile(sanitize_public_render_state(saved), slug)
            self.assertIn('unverified', p['monitoring']['permission_note'])
            self.assertEqual(p['direct_gac_schema'][0]['status'], 'not-assessed')
            self.assertTrue(all(row['feature_count'] is None for row in p['county_arcgis_rest']['sources'] if row['inventory_id']))

    def test_host_gate_survives_sanitization_and_is_display_only(self):
        sid, saved = state('koochiching', 'https://secret.invalid/private?token=PRIVATE')
        public = sanitize_public_render_state(saved)
        src = public['sources'][sid]
        self.assertNotIn('secret.invalid', json.dumps(public))
        self.assertEqual(src['public_endpoint_host_class'], 'county-server')
        perm = CountyPermission.from_record(load_parcel_access()['Koochiching'])
        self.assertEqual(CountyPermission.skip_reason(src, perm, presentation=True), 'awaiting-permission')
        self.assertIsNone(CountyPermission.skip_reason(src, perm))  # projection never changes worker rules
        self.assertFalse(self.profile(public,'koochiching')['monitoring']['active'])
        self.assertEqual(CountyPermission.display(src, perm)[0], 'awaiting-permission')
        # A raw endpoint always takes precedence over an injected projection flag.
        raw = saved['sources'][sid] | {'public_endpoint_host_class': 'arcgis-online-service'}
        self.assertEqual(CountyPermission.skip_reason(raw, perm), 'awaiting-permission')
        self.assertEqual(CountyPermission.skip_reason(raw, perm, presentation=True), 'awaiting-permission')
        stopped = {'stop_requested': True, 'terms_decision': 'not-assessed'}
        sid, hosted = state('koochiching', KOOCH)
        self.assertEqual(CountyPermission.display(sanitize_public_render_state(hosted)['sources'][sid], stopped)[0], 'paused')

    def test_roseau_new_source_attaches_to_atlas_only_after_exact_match(self):
        from clearparcel.datawatch.county_monitoring import build_county_monitoring_sources
        from clearparcel.datawatch.county_profiles import county_identities
        from clearparcel.datawatch.aggregate import merge_states
        from tests.test_county_monitoring import draft
        from clearparcel.datawatch import watch
        from unittest.mock import patch
        county = county_identities()['roseau']
        research = load_parcel_access()
        preferred, secondary = research['Roseau']['source_inventory']['county_arcgis_rest']['sources']
        url = preferred['approved_public_links'][0]['href']
        value = draft('roseau')  # synthetic, not a production approval or persisted editor record
        method = value['access']['parcel_polygons']['methods'][0]
        method['url'] = url
        method['monitoring']['county_permission'] = {'reply': 'none'}
        method['monitoring']['terms_reviewed_on'] = '2026-12-07'
        method['monitoring']['terms_url'] = research['Roseau']['fee_policy_url']
        new, = build_county_monitoring_sources(county, value)
        self.assertTrue(new['id'].startswith('county-roseau-'))
        self.assertNotEqual(new['id'], 'mn-roseau-parcels-direct')
        self.assertIsNone(CountyPermission.skip_reason(new, CountyPermission.from_record(research['Roseau'])))
        self.assertEqual(new['monitoring_approval']['county_permission']['reply'], 'none')
        self.assertFalse(set(new).intersection(CountyPermission.EXTRA_QUERIES))
        limited = CountyPermission.constrain(new, CountyPermission.from_record(research['Roseau']))
        meta = {'name': 'Synthetic parcels', 'geometryType': 'esriGeometryPolygon', 'fields': [{'name': 'PIN', 'type': 'esriFieldTypeString'}]}
        with patch.object(watch, '_json_request', return_value=(meta, {'status': 200})) as metadata, patch.object(watch, '_arcgis_count_query', return_value=17) as count, patch.object(watch, '_request', side_effect=AssertionError('No live provider calls')):
            result = watch._arcgis_layer(limited, 5)
        metadata.assert_called_once()
        count.assert_called_once()
        self.assertEqual(count.call_args.args[1], '1=1')
        self.assertEqual(result['feature_count'], 17)
        old_id = 'mn-roseau-parcels-direct'
        t0 = dt.datetime(2026, 12, 7, 11, 3, tzinfo=dt.timezone.utc)
        t1 = t0 + dt.timedelta(days=1)
        old = {'id': old_id, 'name': 'Former layer', 'county_slug': 'roseau', 'category': 'Parcels', 'adapter': 'arcgis_layer', 'url': 'https://gis.co.roseau.mn.us/arcgis/rest/services/TaxParcels/FeatureServer/0', 'status': 'error', 'feature_count': 42, 'checked_at': t0.isoformat()}
        incoming = {**new, 'adapter': 'arcgis_layer', 'status': 'ok', 'feature_count': 17, 'checked_at': t1.isoformat(), 'monitoring_review': CountyPermission.public_review(new)}
        base = merge_states({}, {'generated_at': t0.isoformat(), 'scope': {'type': 'fleet'}, 'sources': {old_id: old}}, 'cloud', now=t0)
        merged = merge_states(base, {'generated_at': t1.isoformat(), 'scope': {'type': 'fleet'}, 'sources': {new['id']: incoming}, 'skipped_sources': {old_id: 'disabled'}}, 'cloud', now=t1)
        self.assertNotIn(old_id, merged['sources'])
        self.assertIn(old_id, merged['retired_sources'])
        self.assertEqual(merge_states(merged, {'generated_at': t0.isoformat(), 'scope': {'type': 'fleet'}, 'sources': {old_id: old}}, 'cloud', now=t1), merged)
        public = sanitize_public_render_state(merged)
        self.assertNotIn(url, json.dumps(public))
        self.assertEqual(public['sources'][new['id']]['public_inventory_matches'], [preferred['inventory_id']])
        for version in (merged, public):
            profile = compose_county_profiles(version, research, now=t1, freshness_policy=FreshnessPolicy())['roseau']
            rows = profile['county_arcgis_rest']['sources']
            self.assertEqual(len(rows), 2)
            self.assertEqual((rows[0]['monitored_source_id'], rows[0]['feature_count']), (new['id'], 17))
            self.assertIsNone(rows[1]['feature_count'])
            self.assertEqual(profile['monitoring']['active_parcel_source_count'], 1)
            self.assertEqual(profile['direct_gac_schema'][0]['status'], 'not-assessed')
        value['access']['parcel_polygons']['restrictions']['status'] = 'unreviewed'
        with self.assertRaises(ValueError):
            build_county_monitoring_sources(county, value)

    def test_known_wrong_endpoint_invalidates_other_historical_schema(self):
        sid = 'mn-wabasha-parcels'
        row = {'county_slug':'wabasha', 'category':'Parcels', 'url': DOUGLAS}
        self.assertEqual(direct_schema_assessment(sid,row)['status'], 'not-assessed')
