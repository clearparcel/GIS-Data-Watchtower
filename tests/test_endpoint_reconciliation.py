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

    def test_known_wrong_endpoint_invalidates_other_historical_schema(self):
        sid = 'mn-wabasha-parcels'
        row = {'county_slug':'wabasha', 'category':'Parcels', 'url': DOUGLAS}
        self.assertEqual(direct_schema_assessment(sid,row)['status'], 'not-assessed')
