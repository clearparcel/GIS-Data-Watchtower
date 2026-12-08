import copy
import datetime as dt
import json
from pathlib import Path
import unittest

from clearparcel.datawatch.county_profiles import FreshnessPolicy, compose_county_profiles, county_profile_counts
from clearparcel.datawatch.parcel_access import INVENTORY_CATEGORIES, load_parcel_access, validate_parcel_access

NOW = dt.datetime(2026, 10, 6, 12, tzinfo=dt.timezone.utc)
STAMP = NOW.isoformat()
COUNTIES = json.loads((Path(__file__).parents[1] / 'clearparcel/datawatch/minnesota_counties.json').read_text())['counties']


def coverage_state():
    sources = {'statewide': {'id': 'statewide', 'category': 'Parcels', 'status': 'ok', 'checked_at': STAMP,
        'last_success_at': STAMP, 'feature_count': 999999, 'mngac_completeness': {
            'fields': {'PIN': {}}, 'counties': {c['name']: {'record_count': 1000 + i} for i, c in enumerate(COUNTIES[:59])}}}}
    for i, c in enumerate(COUNTIES[46:70]):
        sources[c['slug']] = {'id': c['slug'], 'county_slug': c['slug'], 'category': 'Parcels',
            'adapter': 'arcgis_layer', 'name': c['name'] + ' parcels', 'status': 'ok', 'checked_at': STAMP,
            'last_success_at': STAMP, 'feature_count': 2000 + i}
    return {'generated_at': STAMP, 'sources': sources}


def compose(state=None, research=None):
    return compose_county_profiles(state or {}, research if research is not None else load_parcel_access(), now=NOW, freshness_policy=FreshnessPolicy())


class CountyProfilesTests(unittest.TestCase):
    def test_roseau_candidate_does_not_inherit_failed_observation(self):
        research = load_parcel_access()
        record = research['Roseau']
        self.assertFalse(record['research_complete'])
        self.assertIsNone(record['county_direct_classification'])
        self.assertTrue(record['download_or_service_url'].endswith('/Public_Data_Layers/MapServer/0'))
        self.assertEqual(record['monitoring']['decision'], 'candidate-low-frequency')
        inventory = record['source_inventory']['county_arcgis_rest']['sources']
        self.assertEqual(len(inventory), 2)
        self.assertTrue(all(x['monitoring_decision'] == 'not-assessed' and not x.get('monitored_source_id') for x in inventory))
        source_id = 'mn-roseau-parcels-direct'
        saved = {'sources': {source_id: {'id': source_id, 'category': 'Parcels', 'county_slug': 'roseau', 'name': 'Former source', 'adapter': 'arcgis_layer', 'status': 'error', 'checked_at': STAMP, 'feature_count': 16011}}}
        profile = compose(saved, research)['roseau']
        rows = profile['county_arcgis_rest']['sources']
        candidates = [x for x in rows if x['inventory_id']]
        self.assertEqual(len(candidates), 2)
        self.assertTrue(all(x['feature_count'] is None and x['monitored_source_id'] is None for x in candidates))
        old = next(x for x in rows if x['monitored_source_id'] == source_id)
        self.assertIsNone(old['inventory_id'])
        self.assertEqual(old['feature_count'], 16011)
        self.assertFalse(old['approved_public_links'])
        self.assertFalse(compose({}, research)['roseau']['monitoring']['active'])

    def test_all_exact_official_statewide_products_join_one_identity(self):
        research = load_parcel_access()
        official = 'https://www.arcgis.com/sharing/rest/content/items/69148d3959194a05a23964cc60f6517b?f=pjson'
        matching = {name: item for name, record in research.items()
            for item in record['source_inventory']['mngac_public_parcels']['sources']
            if official in item.get('evidence', [])}
        expected = {name for name, record in research.items()
                    if record['statewide_open_coverage']['available'] is True}
        self.assertEqual(set(matching), expected)
        self.assertIn('Dodge', matching)
        members = {name: {'record_count': i} for i, name in enumerate(matching)}
        members[next(iter(matching))]['record_count'] = None
        state = {'sources': {'mn-state-parcels': {'category': 'Parcels', 'status': 'ok',
            'checked_at': STAMP, 'feature_count': 999999,
            'mngac_completeness': {'fields': {'PIN': {}}, 'counties': members}}}}
        profiles = compose(state, research)
        for name, item in matching.items():
            slug = next(c['slug'] for c in COUNTIES if c['name'] == name)
            rows = profiles[slug]['mngac_public_parcels']['sources']
            self.assertEqual(len(rows), 1, name)
            self.assertEqual(rows[0]['inventory_id'], item['inventory_id'])
            self.assertEqual(rows[0]['monitored_source_id'], 'mn-state-parcels')
            self.assertEqual(rows[0]['name'], 'MnGeo Plan Parcels Open')
            self.assertEqual(rows[0]['approved_public_links'], item['approved_public_links'])
            self.assertEqual(rows[0]['feature_count'], members[name]['record_count'])
        # A genuine zero stays zero; missing current membership stays unobserved.
        zero_name = list(matching)[1]
        members[zero_name]['record_count'] = 0
        removed = list(matching)[2]
        del members[removed]
        profiles = compose(state, research)
        slug = next(c['slug'] for c in COUNTIES if c['name'] == removed)
        self.assertEqual(profiles[slug]['mngac_public_parcels']['availability'], 'no')
        self.assertIsNone(profiles[slug]['mngac_public_parcels']['sources'][0]['feature_count'])
        self.assertFalse(profiles[slug]['monitoring']['active'])
        missing = compose({}, research)
        self.assertIsNone(missing[slug]['mngac_public_parcels']['sources'][0]['feature_count'])
        self.assertEqual(missing[slug]['mngac_public_parcels']['availability'], 'unknown')
        slug = next(c['slug'] for c in COUNTIES if c['name'] == zero_name)
        self.assertEqual(profiles[slug]['mngac_public_parcels']['sources'][0]['feature_count'], 0)
        # A different vetted inventory product is kept, with no borrowed facts.
        extra = copy.deepcopy(matching[zero_name])
        extra.update(inventory_id='different-product', monitored_source_id='different-source', name='Other statewide product')
        research[zero_name]['source_inventory']['mngac_public_parcels']['sources'].append(extra)
        rows = compose(state, research)[slug]['mngac_public_parcels']['sources']
        self.assertEqual(len(rows), 2)
        self.assertIsNone(next(row for row in rows if row['inventory_id'] == 'different-product')['feature_count'])

    def test_final_inventory_batch_preserves_policy_and_exact_observation_identity(self):
        research = load_parcel_access()
        empty = compose(research=research)
        self.assertEqual(empty['swift']['access']['public_classification'], 'FEE BASED')
        self.assertEqual(empty['wilkin']['access']['public_classification'], 'OPEN')
        for slug in ('swift', 'wilkin'):
            self.assertEqual(empty[slug]['access']['monitoring_decision'], 'hold-for-terms')
            self.assertFalse(empty[slug]['monitoring']['active'])
        self.assertFalse(empty['swift']['research']['complete'])
        self.assertFalse(empty['traverse']['research']['complete'])
        self.assertTrue(empty['washington']['research']['complete'])
        ids = {'wabasha': 'mn-wabasha-parcels', 'waseca': 'mn-waseca-parcels-direct', 'swift': 'mn-swift-parcels-direct'}
        state = {'sources': {source_id: {'id': source_id, 'county_slug': slug, 'category': 'Parcels',
            'adapter': 'arcgis_layer', 'status': 'ok', 'checked_at': STAMP, 'feature_count': 17}
            for slug, source_id in ids.items()}}
        profiles = compose(state, research)
        for slug, source_id in ids.items():
            self.assertEqual(profiles[slug]['county_arcgis_rest']['sources'][0]['monitored_source_id'], source_id)
            self.assertEqual(profiles[slug]['county_arcgis_rest']['sources'][0]['feature_count'], 17)
            # Swift is hold-for-terms: its stored observation is not active coverage.
            self.assertEqual(profiles[slug]['monitoring']['active_parcel_source_count'], 0 if slug == 'swift' else 1)
        for category in ('mngeo_public_repository', 'county_download'):
            self.assertEqual(profiles['wabasha'][category]['sources'][0]['feature_count'], 17)
        self.assertIsNone(profiles['washington']['county_arcgis_rest']['sources'][0]['feature_count'])

    def test_st_louis_native_product_identity_and_inventory_completion(self):
        research = load_parcel_access()
        profiles = compose(research=research)
        for name, slug in (('Sherburne', 'sherburne'), ('St. Louis', 'st-louis'),
                           ('Stearns', 'stearns'), ('Stevens', 'stevens')):
            self.assertFalse(profiles[slug]['research']['complete'])
        self.assertTrue(profiles['steele']['research']['complete'])
        for category in ('county_arcgis_rest', 'county_download'):
            source = research['St. Louis']['source_inventory'][category]['sources'][0]
            self.assertEqual(source['monitored_source_id'], 'mn-st-louis-parcels-direct')
            self.assertEqual(source['layer_id'], 7)
        self.assertFalse(profiles['st-louis']['monitoring']['active'])

    def test_olmsted_scott_inventory_keeps_blocks_products_and_observations_separate(self):
        research = load_parcel_access()
        names = ('Olmsted', 'Otter Tail', 'Pipestone', 'Polk', 'Pope',
                 'Ramsey', 'Renville', 'Rice', 'Scott')
        profiles = compose(research=research)
        for name in names:
            record = research[name]
            self.assertTrue(record['statewide_open_coverage']['available'])
            self.assertTrue(all(c['review_status'] != 'pending'
                                for c in record['source_inventory'].values()))
            self.assertEqual(record['monitoring']['decision'], 'not-assessed')
            self.assertIsNone(record['parcel_dataset_fee'])
            self.assertEqual(profiles[name.lower().replace(' ', '-')]['research']['complete'], name == 'Scott')
        for name in ('Olmsted', 'Ramsey'):
            self.assertEqual(research[name]['source_inventory']['county_arcgis_rest']['review_status'], 'blocked')
            self.assertEqual(research[name]['source_inventory']['county_arcgis_rest']['availability'], 'unknown')
            self.assertEqual(research[name]['source_inventory']['county_download']['availability'], 'yes')
        self.assertFalse(research['Rice']['research_complete'])
        self.assertFalse(research['Rice']['usable_direct_machine_readable_source'])
        self.assertIsNone(research['Rice']['county_direct_classification'])
        self.assertEqual(research['Rice']['source_inventory']['county_download']['availability'], 'unknown')
        for category in ('mngeo_public_repository', 'county_arcgis_rest'):
            self.assertEqual(research['Rice']['source_inventory'][category]['availability'], 'yes')
        state = {'sources': {f'mn-{slug}-parcels-direct': {
            'id': f'mn-{slug}-parcels-direct', 'county_slug': slug, 'category': 'Parcels',
            'adapter': 'arcgis_layer', 'status': 'ok', 'checked_at': STAMP,
            'last_success_at': STAMP, 'feature_count': 42}
            for slug in ('pipestone', 'rice', 'ramsey', 'scott', 'olmsted')}}
        profiles = compose(state)
        for slug, categories in (
            ('pipestone', ('county_arcgis_rest', 'county_download')),
            ('rice', ('mngeo_public_repository', 'county_arcgis_rest')),
            ('ramsey', ('county_download',)),
            ('scott', ('county_arcgis_rest', 'county_download')),
        ):
            for category in categories:
                source = profiles[slug][category]['sources'][0]
                self.assertEqual(source['monitored_source_id'], f'mn-{slug}-parcels-direct')
                self.assertEqual(source['feature_count'], 42)
        source = profiles['olmsted']['county_download']['sources'][0]
        self.assertIsNone(source['monitored_source_id'])
        self.assertIsNone(source['feature_count'])
        self.assertEqual(profiles['ramsey']['county_arcgis_rest']['availability'], 'unknown')
        self.assertFalse(profiles['rice']['research']['complete'])

    def test_isanti_mower_inventory_preserves_delegation_terms_and_identity(self):
        research = load_parcel_access()
        names = ('Isanti', 'Itasca', 'Koochiching', 'Lake', 'Lyon', 'McLeod',
                 'Mille Lacs', 'Morrison', 'Mower')
        for name in names:
            self.assertTrue(research[name]['statewide_open_coverage']['available'])
            self.assertTrue(all(c['review_status'] != 'pending'
                                for c in research[name]['source_inventory'].values()))
        for name in ('Lake', 'Lyon', 'McLeod'):
            self.assertEqual(research[name]['county_direct_classification'], 'free-parcel-data')
            self.assertEqual(research[name]['monitoring']['decision'], 'hold-for-terms')
            self.assertTrue(research[name]['monitoring']['terms_urls'])
        for name in ('Itasca', 'Lake', 'Morrison'):
            self.assertEqual(research[name]['source_inventory']['mngeo_public_repository']['availability'], 'yes')
        self.assertEqual(research['Koochiching']['source_inventory']['county_download']['availability'], 'unknown')
        self.assertEqual(research['McLeod']['source_inventory']['county_arcgis_rest']['availability'], 'unknown')
        mille = research['Mille Lacs']['source_inventory']
        self.assertIsNone(mille['county_download']['sources'][0]['layer_id'])
        self.assertEqual(mille['county_download']['sources'][0]['dataset_type'], 'File Geodatabase parcel download')
        self.assertEqual(mille['county_arcgis_rest']['sources'][0]['layer_id'], 3)
        state = {'sources': {'mn-morrison-parcels-direct': {
            'id': 'mn-morrison-parcels-direct', 'county_slug': 'morrison', 'category': 'Parcels',
            'adapter': 'arcgis_service', 'status': 'ok', 'checked_at': STAMP,
            'last_success_at': STAMP, 'feature_count': 42}, 'mn-koochiching-parcels-direct': {
            'id': 'mn-koochiching-parcels-direct', 'county_slug': 'koochiching', 'category': 'Parcels',
            'adapter': 'arcgis_layer', 'status': 'ok', 'checked_at': STAMP,
            'last_success_at': STAMP, 'feature_count': 99}}}
        profiles = compose(state)
        for category in ('mngeo_public_repository', 'county_arcgis_rest', 'county_download'):
            source = profiles['morrison'][category]['sources'][0]
            self.assertEqual(source['monitored_source_id'], 'mn-morrison-parcels-direct')
            self.assertEqual(source['feature_count'], 42)
        source = profiles['koochiching']['county_arcgis_rest']['sources'][0]
        self.assertIsNone(source['monitored_source_id'])
        self.assertIsNone(source['feature_count'])
        for category in ('mngeo_public_repository', 'county_arcgis_rest', 'county_download'):
            self.assertTrue(all(s['monitored_source_id'] is None
                                for s in profiles['itasca'][category]['sources']))

    def test_clearwater_houston_inventory_preserves_product_identity_and_policy(self):
        research = load_parcel_access()
        names = ('Clearwater', 'Cook', 'Crow Wing', 'Dakota', 'Douglas',
                 'Fillmore', 'Grant', 'Hennepin', 'Houston')
        for name in names:
            record = research[name]
            self.assertEqual(record['county_direct_classification'], 'free-parcel-data')
            self.assertTrue(record['research_complete'])
            self.assertTrue(record['statewide_open_coverage']['available'])
            self.assertEqual(record['monitoring']['decision'], 'not-assessed')
            self.assertTrue(all(c['review_status'] != 'pending'
                                for c in record['source_inventory'].values()))
        self.assertEqual(research['Clearwater']['source_inventory']['county_arcgis_rest']['availability'], 'unknown')
        for name in ('Dakota', 'Hennepin', 'Fillmore', 'Houston'):
            self.assertEqual(research[name]['source_inventory']['mngeo_public_repository']['availability'], 'yes')
        state = {'sources': {'mn-dakota-parcels-direct': {
            'id': 'mn-dakota-parcels-direct', 'county_slug': 'dakota', 'category': 'Parcels',
            'adapter': 'arcgis_layer', 'status': 'ok', 'checked_at': STAMP,
            'last_success_at': STAMP, 'feature_count': 42}, 'mn-douglas-parcels-direct': {
            'id': 'mn-douglas-parcels-direct', 'county_slug': 'douglas', 'category': 'Parcels',
            'adapter': 'arcgis_layer', 'status': 'ok', 'checked_at': STAMP,
            'last_success_at': STAMP, 'feature_count': 99}}}
        profiles = compose(state)
        for category in ('county_arcgis_rest', 'county_download'):
            source = profiles['dakota'][category]['sources'][0]
            self.assertEqual(source['feature_count'], 42)
            self.assertEqual(source['monitored_source_id'], 'mn-dakota-parcels-direct')
            source = profiles['douglas'][category]['sources'][0]
            self.assertIsNone(source['feature_count'])
            self.assertIsNone(source['monitored_source_id'])
        self.assertTrue(all(s['monitored_source_id'] is None
                            for s in profiles['dakota']['mngeo_public_repository']['sources']))

    def test_aitkin_clay_batch_reviews_keep_policy_and_runtime_independent(self):
        names = ('Aitkin', 'Anoka', 'Becker', 'Beltrami', 'Benton', 'Big Stone',
                 'Carlton', 'Carver', 'Cass', 'Chippewa', 'Chisago', 'Clay')
        research = load_parcel_access()
        profiles = compose(research=research)
        for name in names:
            record = research[name]
            profile = profiles[name.lower().replace(' ', '-')]
            self.assertFalse(profile['monitoring']['active'])
            self.assertEqual(record['monitoring']['decision'], 'not-assessed')
            self.assertIsNone(record['parcel_dataset_fee'])
            for category in record['source_inventory'].values():
                self.assertNotEqual(category['review_status'], 'pending')
                self.assertTrue(category['evidence'])
        self.assertFalse(research['Beltrami']['statewide_open_coverage']['available'])
        self.assertEqual(research['Beltrami']['county_direct_classification'], 'free-parcel-data')
        self.assertEqual(profiles['beltrami']['county_download']['availability'], 'yes')
        self.assertEqual(profiles['benton']['county_download']['availability'], 'unknown')
        self.assertEqual(profiles['benton']['county_arcgis_rest']['availability'], 'yes')
        for name, layer in (('Anoka', 0), ('Carver', 1)):
            source = research[name]['source_inventory']['mngeo_public_repository']['sources'][0]
            self.assertEqual(source['layer_id'], layer)
            self.assertTrue(any('arcgis.metc.state.mn.us' in link['href'] for link in source['approved_public_links']))
            self.assertNotIn('monitored_source_id', source)
        for name in ('Aitkin', 'Big Stone'):
            self.assertIsNone(research[name]['county_direct_classification'])
            self.assertFalse(profiles[name.lower().replace(' ', '-')]['research']['complete'])
        # Owner-approved 2026-10-14 update: the county page states shapefiles are free.
        cass = research['Cass']
        self.assertEqual(cass['county_direct_classification'], 'free-parcel-data')
        self.assertTrue(cass['research_complete'])
        self.assertIsNone(cass['parcel_dataset_fee'])
        self.assertEqual(cass['monitoring']['decision'], 'not-assessed')
        # The profile stays incomplete: two inventory categories are still blocked.
        self.assertFalse(profiles['cass']['research']['complete'])

    def test_aitkin_beltrami_exact_dataset_joins_share_observation(self):
        for name, layer in (('Aitkin', 0), ('Beltrami', 2)):
            slug = name.lower()
            source_id = 'mn-' + slug + '-parcels-direct'
            state = {'sources': {source_id: {'id': source_id, 'county_slug': slug,
                'category': 'Parcels', 'adapter': 'arcgis_layer', 'status': 'ok',
                'checked_at': STAMP, 'last_success_at': STAMP, 'feature_count': 42}}}
            profile = compose(state)[slug]
            for category in ('county_arcgis_rest', 'county_download'):
                source = profile[category]['sources'][0]
                self.assertEqual(source['monitored_source_id'], source_id)
                self.assertEqual(source['layer_id'], layer)
                self.assertEqual(source['feature_count'], 42)
            self.assertEqual(profile['monitoring']['active_parcel_source_count'], 1)

    def test_inventory_completion_requires_all_four_evidence_reviews(self):
        raw = json.loads((Path(__file__).parents[1] / 'clearparcel/datawatch/minnesota_county_parcel_access.json').read_text(encoding='utf-8'))
        # Anoka is an actually evidenced four-category reviewed positive fixture.
        validate_parcel_access(raw)
        research = {record['county']: record for record in raw['counties']}
        record = research['Anoka']
        self.assertTrue(record['research_complete'])
        self.assertTrue(all(category['review_status'] == 'reviewed' and category['availability'] == 'yes'
            and category['review_date'] and category['evidence'] and category['sources']
            for category in record['source_inventory'].values()))
        self.assertTrue(compose(research=research)['anoka']['research']['complete'])
        for category in INVENTORY_CATEGORIES:
            for status in ('pending', 'blocked'):
                with self.subTest(category=category, status=status):
                    record['source_inventory'][category]['review_status'] = status
                    self.assertFalse(compose(research=research)['anoka']['research']['complete'])
                    record['source_inventory'][category]['review_status'] = 'reviewed'

    def test_original_inventory_batch_preserves_fee_viewer_and_holds(self):
        research = load_parcel_access()
        self.assertEqual(research['Winona']['county_direct_classification'], 'fee-based-parcel-data')
        self.assertIsNone(research['Cottonwood']['county_direct_classification'])
        self.assertFalse(research['Cottonwood']['research_complete'])
        self.assertEqual(research['Cottonwood']['monitoring']['decision'], 'not-appropriate')
        brown = research['Brown']
        self.assertEqual(brown['county_direct_classification'], 'fee-based-parcel-data')
        self.assertEqual(brown['parcel_dataset_fee'], '$697')
        self.assertEqual(brown['monitoring']['decision'], 'hold-for-terms')
        self.assertIn('shapefile', brown['fee_product'].lower())
        for name in ('Blue Earth', 'Faribault', 'Kandiyohi', 'Lincoln'):
            self.assertEqual(research[name]['monitoring']['decision'], 'hold-for-terms')
        for name in ('Brown', 'Dodge'):
            for category in INVENTORY_CATEGORIES:
                self.assertNotEqual(research[name]['source_inventory'][category]['review_status'], 'pending')

    def test_brown_refusal_withdraws_approved_source_link_and_keeps_hold(self):
        source_id = 'mn-brown-parcels-direct'
        state = {'sources': {source_id: {'id': source_id, 'county_slug': 'brown',
            'category': 'Parcels', 'adapter': 'arcgis_layer', 'status': 'ok',
            'checked_at': STAMP, 'last_success_at': STAMP, 'feature_count': 42}}}
        research = load_parcel_access()
        profile = compose(state)['brown']
        self.assertEqual(profile['access']['public_classification'], 'FEE BASED')
        self.assertEqual(profile['access']['monitoring_decision'], 'hold-for-terms')
        self.assertEqual(profile['county_arcgis_rest']['availability'], 'unknown')
        self.assertEqual(research['Brown']['source_inventory']['county_arcgis_rest']['sources'], [])
        for source in profile['county_arcgis_rest']['sources']:
            self.assertEqual(source['approved_public_links'], [])
            self.assertIsNone(source['inventory_id'])
        self.assertEqual(research['Brown']['monitoring']['contacted_date'], '2026-10-23')
        self.assertEqual(research['Brown']['monitoring']['reply'], 'declined')
        self.assertEqual(research['Brown']['monitoring']['scope'], 'none')
        self.assertFalse(research['Brown']['monitoring'].get('stop_requested', False))
        self.assertFalse(profile['monitoring']['active'])
        self.assertNotIn('county-direct', profile['monitoring']['paths'])
        self.assertFalse(profile['research']['complete'])

    def test_december_review_keeps_unresolved_classifications_open(self):
        research = load_parcel_access()
        for name in ('Cottonwood', 'Kittson', 'Roseau'):
            self.assertFalse(research[name]['research_complete'])
            self.assertIsNone(research[name]['county_direct_classification'])
        # Reopening Roseau research does not itself change runtime eligibility.
        self.assertEqual(research['Roseau']['monitoring']['decision'], 'candidate-low-frequency')
        self.assertEqual(research['Douglas']['monitoring']['decision'], 'not-assessed')
        self.assertTrue(research['Douglas']['research_complete'])
        self.assertIsNone(research['Douglas']['source_inventory']['county_arcgis_rest']['sources'][0].get('monitored_source_id'))

    def test_hub_download_and_rest_share_one_observation(self):
        source_id = 'mn-hubbard-parcels-direct'
        state = {'sources': {source_id: {'id': source_id, 'county_slug': 'hubbard',
            'category': 'Parcels', 'adapter': 'arcgis_layer', 'status': 'ok',
            'checked_at': STAMP, 'last_success_at': STAMP, 'feature_count': 42}}}
        profile = compose(state)['hubbard']
        self.assertEqual(profile['county_download']['availability'], 'yes')
        self.assertEqual(profile['county_download']['sources'][0]['feature_count'], 42)
        self.assertEqual(profile['county_arcgis_rest']['sources'][0]['feature_count'], 42)
        self.assertEqual(profile['monitoring']['active_parcel_source_count'], 1)


    def test_composes_all_87_profiles_from_empty_state(self):
        profiles = compose(research={})
        self.assertEqual(list(profiles), [c['slug'] for c in COUNTIES])
        self.assertEqual(profiles['aitkin']['county']['fips'], '27001')
        self.assertEqual(profiles['yellow-medicine']['county']['fips'], '27173')
        self.assertEqual(profiles['st-louis']['county']['fips'], '27137')
        self.assertEqual(profiles['scott']['county']['fips'], '27139')
        for p in profiles.values():
            self.assertFalse(p['monitoring']['active'])
            self.assertIsNone(p['monitoring']['last_checked_at'])
            self.assertFalse(p['research']['complete'])
            for category in INVENTORY_CATEGORIES:
                self.assertEqual(p[category]['availability'], 'unknown')
                self.assertEqual(p[category]['sources'], [])

    def test_current_coverage_overrides_static_membership(self):
        research = load_parcel_access()
        research['Aitkin']['statewide_open_coverage']['available'] = False
        p = compose(coverage_state(), research)
        self.assertEqual(p['aitkin']['mngac_public_parcels']['availability'], 'yes')
        self.assertEqual(p['yellow-medicine']['mngac_public_parcels']['availability'], 'no')
        source = next(s for s in p['aitkin']['mngac_public_parcels']['sources'] if s['monitored_source_id'] == 'statewide')
        self.assertEqual(source['feature_count'], 1000)
        self.assertNotEqual(source['feature_count'], 999999)

    def test_no_observation_means_unknown(self):
        self.assertEqual(compose()['winona']['mngac_public_parcels']['availability'], 'unknown')
        state = coverage_state()
        state['sources']['statewide']['mngac_completeness']['counties']['Aitkin']['record_count'] = None
        observed = lambda: next(s for s in compose(state)['aitkin']['mngac_public_parcels']['sources'] if s['monitored_source_id'] == 'statewide')
        self.assertIsNone(observed()['feature_count'])
        state['sources']['statewide']['mngac_completeness']['counties']['Aitkin']['record_count'] = 0
        self.assertEqual(observed()['feature_count'], 0)

    def test_70_county_union_and_source_identity(self):
        state = coverage_state()
        research = load_parcel_access()
        county = COUNTIES[46]
        item = {'inventory_id': 'shared', 'monitored_source_id': county['slug'], 'name': 'Shared parcel data',
            'authority': 'county', 'dataset_type': 'parcels', 'layer_id': 0, 'approved_public_links': [],
            'monitoring_decision': 'candidate-low-frequency'}
        for key in ('county_arcgis_rest', 'county_download'):
            research[county['name']]['source_inventory'][key].update(availability='yes', sources=[copy.deepcopy(item)])
        p = compose(state, research)
        # The fixture's 24 direct observations include 7 counties whose research
        # decision blocks county-direct checks; those do not count as active paths.
        self.assertEqual(county_profile_counts(p), {'total': 87, 'active': 68, 'county_direct': 17, 'mngeo_open': 59, 'both': 8})
        self.assertEqual(p[county['slug']]['monitoring']['active_parcel_source_count'], 2)
        self.assertEqual(p[county['slug']]['county_download']['sources'][0]['feature_count'], 2000)

    def test_nonparcel_slug_alias_and_failed_observation(self):
        state = {'sources': {'image': {'county_slug': 'aitkin', 'category': 'Imagery', 'status': 'ok'},
            'alias': {'county_slug': 'lake-extra', 'category': 'Parcels'},
            'parcel': {'county_slug': 'anoka', 'category': 'Parcels', 'adapter': 'arcgis_layer', 'status': 'error',
                'checked_at': STAMP, 'last_success_at': '2026-10-01T00:00:00+00:00', 'feature_count': 42},
            'undated': {'county_slug': 'becker', 'category': 'Parcels', 'adapter': 'arcgis_layer', 'status': 'ok'}}}
        p = compose(state)
        self.assertFalse(p['aitkin']['monitoring']['active'])
        self.assertFalse(p['lake']['monitoring']['active'])
        source = next(s for s in p['anoka']['county_arcgis_rest']['sources'] if s['monitored_source_id'] == 'parcel')
        self.assertEqual(source['health'], 'error')
        self.assertEqual(source['reporting'], 'current')
        self.assertEqual(source['feature_count'], 42)
        self.assertEqual(source['last_success_at'], '2026-10-01T00:00:00+00:00')
        # A fresh report without a fresh provider check does not make the check current.
        state['sources']['parcel'].update(checked_at='2026-10-01T00:00:00+00:00', last_report_at=STAMP)
        self.assertEqual(compose(state)['anoka']['monitoring']['reporting'], 'overdue')
        state['sources']['parcel']['last_report_at'] = '2026-10-01T00:00:00+00:00'
        self.assertEqual(compose(state)['anoka']['monitoring']['reporting'], 'overdue')
        self.assertEqual(p['becker']['monitoring']['health'], 'unknown')
        self.assertEqual(p['becker']['monitoring']['reporting'], 'unknown')

    def test_future_check_or_worker_report_is_not_current(self):
        """Audit WT-A05: a time beyond the clock-skew tolerance proves no current check."""
        future = (NOW + dt.timedelta(days=2)).isoformat()
        near = (NOW + dt.timedelta(minutes=4)).isoformat()
        def reporting(checked_at, report_at=STAMP):
            state = {'workers': {'cloud': {'last_report_at': report_at}},
                     'sources': {'parcel': {'county_slug': 'anoka', 'category': 'Parcels', 'adapter': 'arcgis_layer',
                                            'status': 'ok', 'worker': 'cloud', 'checked_at': checked_at}}}
            profile = compose(state)['anoka']
            source = next(s for s in profile['county_arcgis_rest']['sources'] if s['monitored_source_id'] == 'parcel')
            return source['reporting'], profile['monitoring']['active']
        self.assertEqual(reporting(future), ('unknown', True))  # the monitoring path is kept
        self.assertEqual(reporting(STAMP, future), ('unknown', True))
        self.assertEqual(reporting(near), ('current', True))

    def test_repository_requires_distinct_parcel_evidence(self):
        state = {'sources': {'mn-parcel-county-catalog': {'status': 'ok', 'checked_at': STAMP,
            'county_records': {'Aitkin': {'data_url': 'https://example.com/parcels.zip', 'acqdate': 1760000000000}}}}}
        p = compose(state, research={})['aitkin']
        self.assertFalse(p['monitoring']['active'])
        self.assertEqual(p['mngeo_public_repository']['sources'], [])

    def test_repository_exact_dataset_identity_retains_observation(self):
        research = load_parcel_access()
        dataset = {'inventory_id': 'repo-dataset', 'monitored_source_id': 'parcel-data', 'name': 'Repository parcels',
            'authority': 'statewide', 'dataset_type': 'parcels', 'approved_public_links': []}
        catalog = {**dataset, 'inventory_id': 'repo-catalog', 'monitored_source_id': 'mn-parcel-county-catalog'}
        research['Aitkin']['source_inventory']['mngeo_public_repository'].update(availability='yes', sources=[dataset, catalog])
        research['Aitkin']['source_inventory']['county_arcgis_rest'].update(availability='yes', sources=[copy.deepcopy(dataset)])
        state = {'sources': {'parcel-data': {'county_slug': 'aitkin', 'category': 'Parcels', 'adapter': 'arcgis_layer',
            'feature_count': 1234, 'checked_at': STAMP, 'last_success_at': STAMP, 'status': 'ok',
            'geometry_type': 'esriGeometryPolygon', 'editing_info': {'lastEditDate': 1735689600000}},
            'mn-parcel-county-catalog': {'county_slug': 'aitkin', 'category': 'Parcels', 'feature_count': 87,
                'checked_at': STAMP, 'status': 'ok', 'county_records': {'Aitkin': {'acqdate': 1735689600000}}}}}
        p = compose(state, research)['aitkin']
        observed, catalog_only = p['mngeo_public_repository']['sources']
        self.assertEqual(observed['feature_count'], 1234)
        self.assertEqual(observed['checked_at'], STAMP)
        self.assertEqual(observed['last_success_at'], STAMP)
        self.assertEqual(observed['health'], 'ok')
        self.assertEqual(observed['reporting'], 'current')
        self.assertEqual(observed['geometry_type'], 'esriGeometryPolygon')
        self.assertEqual(observed['provider_updated_at'], '2025-01-01T00:00:00+00:00')
        self.assertIsNone(catalog_only['feature_count'])
        self.assertIsNone(catalog_only['checked_at'])
        self.assertEqual(catalog_only['health'], 'unknown')
        self.assertIsNone(catalog_only['county_acquired_at'])
        self.assertEqual(p['monitoring']['active_parcel_source_count'], 1)
        self.assertEqual(p['county_arcgis_rest']['sources'][0]['monitored_source_id'], observed['monitored_source_id'])
        del state['sources']['parcel-data']
        p = compose(state, research)['aitkin']
        self.assertFalse(p['monitoring']['active'])
        self.assertIsNone(p['mngeo_public_repository']['sources'][0]['feature_count'])

    def test_stable_evidence_fallback_live_precedence_and_unknown_operations(self):
        research = load_parcel_access()
        item = research['Dodge']['source_inventory']['county_download']['sources'][0]
        item.update(geometry_type='esriGeometryPolygon', file_type='application/zip')
        source = compose(research=research)['dodge']['county_download']['sources'][0]
        self.assertEqual(source['geometry_type'], 'esriGeometryPolygon')
        self.assertEqual(source['file']['type'], 'application/zip')
        for key in ('feature_count', 'checked_at', 'last_success_at', 'provider_updated_at'):
            self.assertIsNone(source[key])
        self.assertEqual(source['health'], 'unknown')
        for key in ('size_bytes', 'etag', 'last_modified'):
            self.assertIsNone(source['file'][key])
        state = {'sources': {item['monitored_source_id']: {'county_slug': 'dodge', 'category': 'Parcels',
            'geometry_type': 'esriGeometryPolyline', 'content_type': 'application/octet-stream'}}}
        source = compose(state, research)['dodge']['county_download']['sources'][0]
        self.assertEqual(source['geometry_type'], 'esriGeometryPolyline')
        self.assertEqual(source['file']['type'], 'application/octet-stream')
        state['sources'][item['monitored_source_id']].update(geometry_type={'raw': 'Polygon'}, content_type=['application/zip'])
        source = compose(state, research)['dodge']['county_download']['sources'][0]
        self.assertEqual(source['geometry_type'], 'esriGeometryPolygon')
        self.assertEqual(source['file']['type'], 'application/zip')
        item.update(geometry_type='Polygon', file_type={'type': 'application/zip'})
        source = compose(research=research)['dodge']['county_download']['sources'][0]
        self.assertIsNone(source['geometry_type'])
        self.assertIsNone(source['file']['type'])

    def test_persisted_stable_facts_preserve_unknown_and_separate_product_geometry(self):
        profiles = compose()
        self.assertEqual(profiles['clearwater']['county_download']['sources'][0]['file']['type'],
                         'application/x-zip-compressed')
        self.assertIsNone(profiles['clearwater']['county_download']['sources'][0]['geometry_type'])
        self.assertEqual(profiles['itasca']['mngeo_public_repository']['sources'][0]['geometry_type'],
                         'esriGeometryPolygon')
        self.assertEqual(profiles['itasca']['county_download']['sources'][0]['file']['type'], 'application/zip')
        self.assertIsNone(profiles['mille-lacs']['county_download']['sources'][0]['geometry_type'])
        self.assertIsNone(profiles['mille-lacs']['county_download']['sources'][0]['file']['type'])
        self.assertIsNone(profiles['washington']['county_download']['sources'][0]['geometry_type'])
        for county in ('Todd', 'Mahnomen', 'Marshall', 'Hubbard'):
            self.assertIsNone(profiles[county.lower()]['county_arcgis_rest']['sources'][0]['geometry_type'])
        self.assertFalse(any(p['monitoring']['active'] for p in profiles.values()))

    def test_repository_catalog_dates_require_unique_vetted_product_reference(self):
        research = load_parcel_access()
        first = research['Aitkin']['source_inventory']['mngeo_public_repository']['sources'][0]
        product = 'https://gis.data.mn.gov/datasets/0123456789abcdef0123456789abcdef_0/about'
        other = 'https://gis.data.mn.gov/datasets/fedcba9876543210fedcba9876543210_0/about'
        first.update(evidence=[product], approved_public_links=[{'label': 'Product', 'href': product}])
        second = {**copy.deepcopy(first), 'inventory_id': 'aitkin:second-product',
            'monitored_source_id': None, 'evidence': [other], 'approved_public_links': [{'label': 'Other', 'href': other}]}
        research['Aitkin']['source_inventory']['mngeo_public_repository']['sources'].append(second)
        state = coverage_state()
        state['sources']['mn-parcel-county-catalog'] = {'status': 'ok', 'checked_at': STAMP, 'feature_count': 87,
            'county_records': {'Aitkin': {'data_url': product, 'acqdate': 1735689600000, 'rundate': 1735776000000}}}
        profile = compose(state, research)['aitkin']
        matched, unmatched = profile['mngeo_public_repository']['sources']
        self.assertEqual(matched['county_acquired_at'], '2025-01-01')
        self.assertEqual(matched['catalog_refreshed_at'], '2025-01-02')
        self.assertIsNone(unmatched['county_acquired_at'])
        self.assertIsNone(unmatched['catalog_refreshed_at'])
        for source in (matched, unmatched):
            self.assertIsNone(source['feature_count'])
            self.assertIsNone(source['checked_at'])
            self.assertEqual(source['health'], 'unknown')
        statewide = next(s for s in profile['mngac_public_parcels']['sources'] if s['monitored_source_id'] == 'statewide')
        self.assertEqual(statewide['county_acquired_at'], matched['county_acquired_at'])
        self.assertEqual(statewide['catalog_refreshed_at'], matched['catalog_refreshed_at'])
        for generic in ('https://county.example/gis', 'https://county.hub.arcgis.com/',
                        'https://gis.data.mn.gov/search?tags=parcel'):
            with self.subTest(generic=generic):
                state['sources']['mn-parcel-county-catalog']['county_records']['Aitkin']['data_url'] = generic
                for item in (first, second):
                    item.update(evidence=[generic], approved_public_links=[{'label': 'Landing', 'href': generic}])
                for source in compose(state, research)['aitkin']['mngeo_public_repository']['sources']:
                    self.assertIsNone(source['county_acquired_at'])
                    self.assertIsNone(source['catalog_refreshed_at'])
        # Even a product URL is ambiguous when both distinct records claim it.
        state['sources']['mn-parcel-county-catalog']['county_records']['Aitkin']['data_url'] = product
        for item in (first, second):
            item.update(evidence=[product], approved_public_links=[{'label': 'Shared', 'href': product}])
        for source in compose(state, research)['aitkin']['mngeo_public_repository']['sources']:
            self.assertIsNone(source['county_acquired_at'])

    def test_repository_dates_reject_shared_regional_item_and_require_selected_layer(self):
        research = load_parcel_access()
        shared = 'https://gis.data.mn.gov/maps/136b28bd0d874076b702ca55b9aafffc/about'
        item_url = 'https://www.arcgis.com/sharing/rest/content/items/136b28bd0d874076b702ca55b9aafffc?f=pjson'
        service = 'https://arcgis.metc.state.mn.us/data1/rest/services/parcels/Parcels/FeatureServer/'
        state = {'sources': {'statewide': {'category': 'Parcels', 'mngac_completeness': {
            'fields': {'PIN': {}}, 'counties': {'Ramsey': {'record_count': 20}, 'Scott': {'record_count': 30}}}},
            'mn-parcel-county-catalog': {'county_records': {
                name: {'data_url': shared, 'acqdate': 1735689600000, 'rundate': 1735776000000}
                for name in ('Ramsey', 'Scott')}}}}
        # Actual inventory sources both approve the same regional About reference.
        for source in (compose(state, research)['ramsey']['mngeo_public_repository']['sources'][0],
                       compose(state, research)['scott']['mngeo_public_repository']['sources'][0]):
            self.assertIsNone(source['county_acquired_at'])
            self.assertIsNone(source['catalog_refreshed_at'])
        for name, layer in (('Ramsey', 4), ('Scott', 5)):
            source = research[name]['source_inventory']['mngeo_public_repository']['sources'][0]
            catalog = state['sources']['mn-parcel-county-catalog']['county_records'][name]
            for url, qualifies in ((item_url, False), (service + str(layer), True),
                                   (service + str(layer + 1), False),
                                   ('https://gis.data.mn.gov/datasets/136b28bd0d874076b702ca55b9aafffc_' + str(layer) + '/about', True),
                                   ('https://gis.data.mn.gov/datasets/136b28bd0d874076b702ca55b9aafffc/about', False)):
                with self.subTest(county=name, reference=url):
                    source['approved_public_links'] = [{'label': 'Vetted reference', 'href': url}]
                    source['evidence'] = [url]
                    catalog['data_url'] = url
                    profile = compose(state, research)[name.lower()]
                    projected = profile['mngeo_public_repository']['sources'][0]
                    self.assertEqual(projected['county_acquired_at'], '2025-01-01' if qualifies else None)
                    self.assertEqual(projected['catalog_refreshed_at'], '2025-01-02' if qualifies else None)
                    self.assertIsNone(projected['feature_count'])
                    self.assertEqual(projected['health'], 'unknown')
                    statewide = next(s for s in profile['mngac_public_parcels']['sources'] if s['monitored_source_id'] == 'statewide')
                    self.assertEqual(statewide['county_acquired_at'], '2025-01-01')
                    self.assertEqual(statewide['catalog_refreshed_at'], '2025-01-02')
        # A product without a selected layer still supports exact file/dataset matches.
        source['layer_id'] = None
        for url in ('https://county.example/data/scott-parcels.zip',
                    'https://gis.data.mn.gov/dataset/scott-parcels'):
            source.update(evidence=[url], approved_public_links=[{'label': 'Product', 'href': url}])
            catalog['data_url'] = url
            self.assertEqual(compose(state, research)['scott']['mngeo_public_repository']['sources'][0]['county_acquired_at'],
                             '2025-01-01')

    def test_seven_metro_county_repository_layers_remain_distinct_from_native(self):
        research = load_parcel_access()
        for name, layer in (('Anoka', 0), ('Carver', 1), ('Dakota', 2), ('Hennepin', 3),
                            ('Ramsey', 4), ('Scott', 5), ('Washington', 6)):
            with self.subTest(county=name):
                category = research[name]['source_inventory']['mngeo_public_repository']
                self.assertEqual(category['review_status'], 'reviewed')
                self.assertEqual(category['availability'], 'yes')
                self.assertEqual(category['sources'][0]['layer_id'], layer)
                self.assertEqual(category['sources'][0]['geometry_type'], 'esriGeometryPolygon')
        for name in ('Ramsey', 'Scott'):
            slug = name.lower()
            native = research[name]['source_inventory']['county_download']['sources'][0]
            sid = native['monitored_source_id']
            state = {'sources': {sid: {'county_slug': slug, 'category': 'Parcels', 'status': 'ok',
                'checked_at': STAMP, 'feature_count': 42, 'editing_info': {'lastEditDate': 1735689600000}}}}
            profile = compose(state, research)[slug]
            self.assertEqual(profile['county_download']['sources'][0]['feature_count'], 42)
            regional = profile['mngeo_public_repository']['sources'][0]
            for key in ('monitored_source_id', 'feature_count', 'checked_at', 'provider_updated_at', 'county_acquired_at'):
                self.assertIsNone(regional[key])
            self.assertEqual(regional['health'], 'unknown')

    def test_research_change_propagates_without_observation_change(self):
        research = load_parcel_access()
        before = compose(coverage_state(), research)
        research['Aitkin']['comments'] = 'New official evidence'
        after = compose(coverage_state(), research)
        self.assertEqual(after['aitkin']['comments'], ['New official evidence'])
        self.assertEqual(before['aitkin']['monitoring'], after['aitkin']['monitoring'])

    def test_fee_holds_and_viewer_remain_separate(self):
        p = compose(coverage_state())
        self.assertEqual(p['winona']['access']['public_classification'], 'FEE BASED')
        for slug in ('blue-earth', 'faribault', 'kandiyohi', 'lincoln'):
            self.assertEqual(p[slug]['access']['monitoring_decision'], 'hold-for-terms')
        self.assertEqual(p['aitkin']['access']['public_classification'], 'AMBIGUOUS')

    def test_missing_adapter_does_not_invent_category(self):
        p = compose({'sources': {'parcel': {'county_slug': 'aitkin', 'category': 'Parcels', 'checked_at': STAMP}}}, research={})['aitkin']
        self.assertTrue(p['monitoring']['active'])
        self.assertEqual(p['county_arcgis_rest']['sources'], [])
        self.assertEqual(p['county_download']['sources'], [])

    def test_inventory_identity_does_not_join_imagery_health(self):
        research = load_parcel_access()
        research['Aitkin']['source_inventory']['county_arcgis_rest'].update(availability='yes', sources=[{
            'inventory_id': 'parcel', 'monitored_source_id': 'parcel', 'name': 'Parcels', 'authority': 'county',
            'dataset_type': 'parcels', 'approved_public_links': [], 'monitoring_decision': 'candidate-low-frequency'}])
        p = compose({'sources': {'image': {'county_slug': 'aitkin', 'category': 'Imagery', 'checked_at': STAMP, 'status': 'error'}}}, research)['aitkin']
        self.assertEqual(p['county_arcgis_rest']['sources'][0]['health'], 'unknown')
        self.assertFalse(p['monitoring']['active'])

    def test_statewide_inventory_retained_without_wrong_identity_health(self):
        research = load_parcel_access()
        research['Aitkin']['source_inventory']['mngac_public_parcels'].update(availability='yes', sources=[{
            'inventory_id': 'other-statewide', 'monitored_source_id': 'other-statewide', 'name': 'Other parcel dataset',
            'authority': 'statewide', 'dataset_type': 'parcels', 'approved_public_links': []}])
        unknown = compose({}, research)['aitkin']['mngac_public_parcels']
        self.assertEqual(unknown['availability'], 'unknown')
        self.assertEqual(unknown['sources'][0]['inventory_id'], 'other-statewide')
        live = compose(coverage_state(), research)['aitkin']['mngac_public_parcels']
        self.assertEqual(live['sources'][0]['health'], 'unknown')
        self.assertIsNone(live['sources'][0]['feature_count'])
        self.assertEqual(live['sources'][1]['feature_count'], 1000)
