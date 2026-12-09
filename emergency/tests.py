"""Tests for utils.py, the AI answer checks and the report flow. Run: python manage.py test emergency"""
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .hazard_ai import check_ai_answer
from .models import Incident, Resource, Shelter
from .utils import (AWAITING_RESOURCE, approx_eta_minutes, city_status, assign_resource, auto_dispatch_resources, auto_severity,
                    busy_resources_for, change_incident_status, command_centre_data, find_possible_duplicates,
                    haversine_km, is_lower_priority, nearest_area, nearest_shelters, reallocate_resource,
                    resource_kinds_for, resources_by_kind, responder_update, suggest_resources, threat_level,
                    uncovered_incidents)


class HaversineTests(TestCase):
    def test_same_point_is_zero(self):
        self.assertEqual(haversine_km(18.5, 73.8, 18.5, 73.8), 0)

    def test_kothrud_to_shivajinagar(self):
        # Real distance is about 5 km
        distance = haversine_km(18.5074, 73.8077, 18.5308, 73.8475)
        self.assertTrue(4.5 < distance < 5.5)


class AutoSeverityTests(TestCase):
    def test_trapped_is_critical(self):
        self.assertEqual(auto_severity('Flood', 'Family TRAPPED on roof'), 'Critical')

    def test_injured_is_high(self):
        self.assertEqual(auto_severity('Road Accident', 'two people injured'), 'High')

    def test_fire_is_at_least_high(self):
        self.assertEqual(auto_severity('Fire', 'small fire in a dustbin'), 'High')

    def test_plain_report_is_medium(self):
        self.assertEqual(auto_severity('Medical', 'feeling dizzy'), 'Medium')

    def test_other_without_keywords_is_low(self):
        self.assertEqual(auto_severity('Other', 'tree branch on road'), 'Low')


class DuplicateTests(TestCase):
    def make(self, category='Fire', lat=18.5074, lon=73.8077):
        return Incident.objects.create(category=category, description='test', latitude=lat,
                                       longitude=lon, location_text='Kothrud')

    def test_nearby_same_category_is_duplicate(self):
        first = self.make()
        second = self.make(lat=18.5080)  # about 70 m away
        self.assertEqual(find_possible_duplicates(second), [first])

    def test_different_category_is_not_duplicate(self):
        self.make(category='Flood')
        self.assertEqual(find_possible_duplicates(self.make()), [])

    def test_far_away_is_not_duplicate(self):
        self.make(lat=18.5308, lon=73.8475)  # Shivajinagar, about 5 km away
        self.assertEqual(find_possible_duplicates(self.make()), [])

    def test_old_report_is_not_duplicate(self):
        old = self.make()
        Incident.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(hours=2))
        self.assertEqual(find_possible_duplicates(self.make()), [])

    def test_duplicates_compared_to_report_time_not_now(self):
        # Two reports 10 minutes apart, both 3 hours ago -> still duplicates of each other
        first, second = self.make(), self.make(lat=18.5080)
        three_hours_ago = timezone.now() - timedelta(hours=3)
        Incident.objects.filter(pk=first.pk).update(created_at=three_hours_ago)
        Incident.objects.filter(pk=second.pk).update(created_at=three_hours_ago + timedelta(minutes=10))
        second.refresh_from_db()
        self.assertEqual(find_possible_duplicates(second), [first])


class EtaAndKindsTests(TestCase):
    def test_eta_15_km_at_30_kmh_is_30_min(self):
        self.assertEqual(approx_eta_minutes(15), 30)

    def test_eta_is_never_zero(self):
        self.assertEqual(approx_eta_minutes(0.01), 1)

    def test_fire_needs_fire_truck_first(self):
        self.assertEqual(resource_kinds_for('Fire')[0], 'Fire Truck')

    def test_cyclone_recommends_rescue_and_boat_teams(self):
        self.assertEqual(resource_kinds_for('Cyclone')[:2], ['Rescue Team', 'Boat Team'])


class ResourceFlowTests(TestCase):
    def setUp(self):
        self.user = User.objects.create(username='control')
        self.incident = Incident.objects.create(category='Fire', description='test', latitude=18.5074,
                                                longitude=73.8077, location_text='Kothrud')
        # near (about 0.5 km), far (about 5 km), busy, and wrong kind
        self.near = Resource.objects.create(code='FT-1', kind='Fire Truck', station_name='A', latitude=18.5110, longitude=73.8077)
        self.far = Resource.objects.create(code='FT-2', kind='Fire Truck', station_name='B', latitude=18.5308, longitude=73.8475)
        Resource.objects.create(code='FT-3', kind='Fire Truck', station_name='C', latitude=18.5074, longitude=73.8077, status='Busy')
        Resource.objects.create(code='BOAT-1', kind='Boat Team', station_name='D', latitude=18.5074, longitude=73.8077)

    def test_suggestions_are_available_right_kind_nearest_first(self):
        codes = [s['resource'].code for s in suggest_resources(self.incident)]
        self.assertEqual(codes, ['FT-1', 'FT-2'])

    def test_assign_updates_resource_incident_and_timeline(self):
        assign_resource(self.incident, self.near, self.user)
        self.near.refresh_from_db()
        self.assertEqual(self.near.status, 'Assigned')
        self.assertEqual(self.incident.status, 'Resource Assigned')
        self.assertEqual(self.incident.updates.count(), 1)

    def test_auto_dispatches_nearest_unit_for_each_required_kind(self):
        ambulance = Resource.objects.create(code='AMB-1', kind='Ambulance', station_name='E',
                                            latitude=18.5080, longitude=73.8077)
        dispatched = auto_dispatch_resources(self.incident)
        self.assertEqual({resource.code for resource in dispatched}, {'FT-1', 'AMB-1'})
        ambulance.refresh_from_db()
        self.assertEqual(ambulance.status, 'Assigned')
        self.assertEqual(self.incident.assignments.count(), 2)

    def test_resolving_frees_the_resource(self):
        assign_resource(self.incident, self.near, self.user)
        change_incident_status(self.incident, 'Resolved', self.user)
        self.near.refresh_from_db()
        self.assertEqual(self.near.status, 'Available')
        self.assertEqual(self.incident.assignments.first().status, 'Completed')


class PlaceTests(TestCase):
    def shelter(self, name, lat, is_open=True, suitable_for='Flood,Fire'):
        return Shelter.objects.create(name=name, address='x', latitude=lat, longitude=73.8077, capacity=100,
                                      facilities='Water', contact='1', is_open=is_open, suitable_for=suitable_for)

    def test_nearest_area(self):
        self.assertEqual(nearest_area(18.5080, 73.8100), 'Kothrud')

    def test_nearest_shelters_open_suitable_nearest_first(self):
        far = self.shelter('Far', 18.5400)
        near = self.shelter('Near', 18.5100)
        self.shelter('Closed', 18.5075, is_open=False)
        self.shelter('Wrong type', 18.5075, suitable_for='Earthquake')
        found = [r['shelter'] for r in nearest_shelters(18.5074, 73.8077, 'Fire')]
        self.assertEqual(found, [near, far])

    def test_nearest_shelters_limit(self):
        for i in range(5):
            self.shelter(f'S{i}', 18.51 + i / 100)
        self.assertEqual(len(nearest_shelters(18.5074, 73.8077, 'Flood', limit=3)), 3)

    def test_occupancy_percent(self):
        shelter = self.shelter('S', 18.5)
        shelter.current_occupancy = 75
        self.assertEqual(shelter.occupancy_percent(), 75)


class ResponderTests(TestCase):
    def setUp(self):
        self.user = User.objects.create(username='responder1')
        self.incident = Incident.objects.create(category='Fire', description='test', latitude=18.5074,
                                                longitude=73.8077, location_text='Kothrud')
        self.truck = Resource.objects.create(code='FT-1', kind='Fire Truck', station_name='A', latitude=18.51, longitude=73.81)
        self.amb = Resource.objects.create(code='AMB-1', kind='Ambulance', station_name='B', latitude=18.51, longitude=73.81)
        assign_resource(self.incident, self.truck, self.user)
        assign_resource(self.incident, self.amb, self.user)
        self.truck_job = self.truck.assignments.first()
        self.amb_job = self.amb.assignments.first()

    def test_en_route_moves_incident_but_not_other_unit(self):
        responder_update(self.truck_job, 'En route', self.user)
        self.amb.refresh_from_db()
        self.incident.refresh_from_db()  # reload: the function saved it through another copy
        self.assertEqual(self.incident.status, 'En route')
        self.assertEqual(self.amb.status, 'Assigned')  # untouched

    def test_incident_never_moves_backwards(self):
        responder_update(self.truck_job, 'En route', self.user)
        responder_update(self.truck_job, 'Arrived', self.user)
        responder_update(self.amb_job, 'En route', self.user)  # second unit only now on the way
        self.incident.refresh_from_db()
        self.assertEqual(self.incident.status, 'Arrived')

    def test_resolved_only_when_last_unit_completes(self):
        for job in (self.truck_job, self.amb_job):
            responder_update(job, 'En route', self.user)
            responder_update(job, 'Arrived', self.user)
        responder_update(self.amb_job, 'Completed', self.user)
        self.amb.refresh_from_db()
        self.incident.refresh_from_db()
        self.assertEqual(self.amb.status, 'Available')
        self.assertEqual(self.incident.status, 'Arrived')  # truck still on site
        responder_update(self.truck_job, 'Completed', self.user)
        self.truck.refresh_from_db()
        self.incident.refresh_from_db()
        self.assertEqual(self.incident.status, 'Resolved')
        self.assertEqual(self.truck.status, 'Available')

    def test_each_step_adds_a_timeline_row(self):
        before = self.incident.updates.count()
        responder_update(self.truck_job, 'En route', self.user)
        self.assertEqual(self.incident.updates.count(), before + 1)
        self.assertEqual(self.incident.updates.last().note, 'Fire Truck is on the way.')


def make_incident(severity, category='Medical', status='Verified'):
    """A test incident in Kothrud."""
    return Incident.objects.create(category=category, severity=severity, status=status, description='test',
                                   latitude=18.5074, longitude=73.8077, location_text='Kothrud')


class ReallocationTests(TestCase):
    """Phase 2, Challenge 1: moving a busy resource to a more serious incident."""

    def setUp(self):
        self.user = User.objects.create_user('control')
        self.old = make_incident('High', 'Road Accident')
        self.new = make_incident('Critical')
        self.amb = Resource.objects.create(code='AMB-1', kind='Ambulance', station_name='A', latitude=18.51, longitude=73.81)
        assign_resource(self.old, self.amb, self.user)
        self.old_job = self.old.assignments.get()

    def test_severity_order(self):
        self.assertTrue(is_lower_priority('High', 'Critical'))
        self.assertTrue(is_lower_priority('Low', 'Medium'))
        self.assertFalse(is_lower_priority('Critical', 'Critical'))
        self.assertFalse(is_lower_priority('Critical', 'High'))

    def test_reallocate_moves_the_resource(self):
        reallocate_resource(self.amb, self.old, self.new, self.user)
        self.old_job.refresh_from_db()
        self.old.refresh_from_db()
        self.new.refresh_from_db()
        self.amb.refresh_from_db()
        self.assertEqual(self.old_job.status, 'Reallocated')
        self.assertIsNotNone(self.old_job.completed_at)
        self.assertEqual(self.new.assignments.get().resource, self.amb)
        self.assertEqual(self.amb.status, 'Assigned')
        self.assertEqual(self.old.status, AWAITING_RESOURCE)
        self.assertEqual(self.new.status, 'Resource Assigned')
        self.assertIn(f'AMB-1 reallocated to {self.new.code} (Critical)', self.new.updates.last().note)
        self.assertEqual(self.old.updates.last().note,
                         f'AMB-1 taken for {self.new.code} (Critical). No resource assigned now.')

    def test_equal_or_higher_priority_is_blocked(self):
        other_critical = make_incident('Critical')
        with self.assertRaisesMessage(ValueError, 'equal or higher priority'):
            reallocate_resource(self.amb, self.old, self.old, self.user)  # High -> High
        self.old.severity = 'Critical'
        self.old.save()
        with self.assertRaisesMessage(ValueError, 'equal or higher priority'):
            reallocate_resource(self.amb, self.old, other_critical, self.user)
        self.old_job.refresh_from_db()
        self.assertEqual(self.old_job.status, 'Assigned')  # nothing changed

    def test_team_on_site_is_not_moved(self):
        self.old_job.status = 'Arrived'
        self.old_job.save()
        with self.assertRaisesMessage(ValueError, 'already working on site'):
            reallocate_resource(self.amb, self.old, self.new, self.user)

    def test_other_unit_keeps_old_incident_covered(self):
        rescue = Resource.objects.create(code='RES-1', kind='Rescue Team', station_name='B', latitude=18.51, longitude=73.81)
        assign_resource(self.old, rescue, self.user)
        reallocate_resource(self.amb, self.old, self.new, self.user)
        self.old.refresh_from_db()
        self.assertEqual(self.old.status, 'Resource Assigned')  # RES-1 is still helping
        self.assertIn('1 other unit(s) still assigned', self.old.updates.last().note)

    def test_never_two_active_jobs(self):
        third = make_incident('Medium')
        with self.assertRaisesMessage(ValueError, 'can never have two active jobs'):
            assign_resource(third, self.amb, self.user)
        # Even if someone wrongly marks it Available on the resources page
        self.amb.status = 'Available'
        self.amb.save()
        with self.assertRaisesMessage(ValueError, 'can never have two active jobs'):
            assign_resource(third, self.amb, self.user)
        self.assertEqual(self.amb.assignments.count(), 1)

    def test_auto_dispatch_skips_a_resource_with_a_job(self):
        self.amb.status = 'Available'  # wrongly marked free while still on self.old
        self.amb.save()
        third = make_incident('Medium')
        self.assertEqual(auto_dispatch_resources(third), [])  # skipped, and no error for the citizen
        self.assertEqual(self.amb.assignments.count(), 1)

    def test_all_or_nothing(self):
        # If a step fails half-way, transaction.atomic() undoes the earlier steps
        with patch('emergency.utils.change_incident_status', side_effect=RuntimeError('boom')):
            with self.assertRaises(RuntimeError):
                reallocate_resource(self.amb, self.old, self.new, self.user)
        self.old_job.refresh_from_db()
        self.assertEqual(self.old_job.status, 'Assigned')
        self.assertEqual(self.new.assignments.count(), 0)

    def test_busy_resources_list(self):
        rows = busy_resources_for(self.new)
        self.assertEqual([row['resource'] for row in rows], [self.amb])
        self.assertEqual(rows[0]['current'], self.old)
        self.assertEqual(rows[0]['problem'], '')
        self.assertEqual(rows[0]['confirm_text'], f'{self.old.code} (High) will be left without a resource. Continue?')


class ThreatLevelTests(TestCase):
    """Phase 2, Challenge 2: the Command Centre threat level rules."""

    def setUp(self):
        self.user = User.objects.create_user('control')
        for i in range(3):  # 3 free resources, so "fewer than 2 available" is not triggered
            Resource.objects.create(code=f'POL-{i}', kind='Police', station_name='A', latitude=18.5, longitude=73.8)

    def covered(self, severity):
        """An incident with a resource on it."""
        incident = make_incident(severity)
        resource = Resource.objects.create(code=f'AMB-{incident.pk}', kind='Ambulance', station_name='A', latitude=18.5, longitude=73.8)
        assign_resource(incident, resource, self.user)
        return incident

    def test_normal(self):
        self.covered('High')
        self.assertEqual(threat_level(), {'level': 'NORMAL', 'reasons': []})

    def test_one_critical_is_elevated(self):
        self.covered('Critical')
        self.assertEqual(threat_level(), {'level': 'ELEVATED', 'reasons': ['1 critical incident active']})

    def test_uncovered_medium_is_elevated(self):
        incident = make_incident('Medium')
        self.assertEqual(threat_level()['level'], 'ELEVATED')
        self.assertIn(f'{incident.code} (Medium) has no resource', threat_level()['reasons'])

    def test_few_free_resources_is_elevated(self):
        Resource.objects.filter(code__in=['POL-0', 'POL-1']).update(status='Offline')
        self.assertEqual(threat_level(), {'level': 'ELEVATED', 'reasons': ['Only 1 resource(s) available']})

    def test_two_criticals_is_critical(self):
        self.covered('Critical')
        self.covered('Critical')
        self.assertEqual(threat_level(), {'level': 'CRITICAL', 'reasons': ['2 critical incidents active']})

    def test_uncovered_high_is_critical(self):
        incident = make_incident('High')
        self.assertEqual(threat_level(), {'level': 'CRITICAL', 'reasons': [f'{incident.code} (High) has no resource']})

    def test_city_status_hides_incident_code(self):
        incident = make_incident('High')
        self.assertEqual(city_status(), {'level': 'CRITICAL', 'reason': 'A High emergency is waiting for a response team'})
        for url in [reverse('home'), reverse('alerts')]:  # the badge is in the HTML, without JavaScript
            html = self.client.get(url).content.decode()
            self.assertIn('City status:', html)
            self.assertIn('CRITICAL', html)
            self.assertNotIn(incident.code, html)

    def test_city_status_normal(self):
        self.assertEqual(city_status(), {'level': 'NORMAL', 'reason': 'No major emergencies right now'})

    def test_closed_incidents_are_ignored(self):
        make_incident('Critical', status='Resolved')
        make_incident('Critical', status='False alarm')
        self.assertEqual(threat_level()['level'], 'NORMAL')
        self.assertEqual(uncovered_incidents(), [])

    def test_reallocated_incident_is_uncovered(self):
        old = self.covered('High')
        new = make_incident('Critical')
        reallocate_resource(old.assignments.get().resource, old, new, self.user)
        self.assertEqual(uncovered_incidents(), [old])

    def test_resources_by_kind_and_counts(self):
        self.covered('Critical')  # its ambulance is the only one, and it is busy
        ambulances = next(row for row in resources_by_kind() if row['kind'] == 'Ambulance')
        self.assertEqual((ambulances['available'], ambulances['deployed'], ambulances['total'], ambulances['shortage']),
                         (0, 1, 1, True))
        self.assertEqual(command_centre_data()['counts'], {'active': 1, 'critical': 1, 'uncovered': 0})


class ShortagePagesTests(TestCase):
    """The Control Room buttons and the citizen's track page for Challenge 1 and 2."""

    def setUp(self):
        from django.contrib.auth.models import Group
        user = User.objects.create_user('control', password='pw')
        user.groups.add(Group.objects.create(name='control_room'))
        self.client.force_login(user)
        self.old = make_incident('High', 'Road Accident')
        self.new = make_incident('Critical')
        self.amb = Resource.objects.create(code='AMB-1', kind='Ambulance', station_name='A', latitude=18.51, longitude=73.81)
        assign_resource(self.old, self.amb, user)

    def test_incident_page_shows_shortage_and_button(self):
        page = self.client.get(reverse('control_incident', args=[self.new.code])).content.decode()
        self.assertIn('No free resources for this incident', page)
        self.assertIn('Reallocate here', page)
        # escapejs writes "-" as \u002D inside the JavaScript; the browser shows the normal text
        self.assertIn('(High) will be left without a resource. Continue?', page)

    def test_reallocate_button_and_double_assignment(self):
        self.client.post(reverse('control_reallocate', args=[self.new.code]), {'resource': self.amb.pk})
        self.old.refresh_from_db()
        self.assertEqual(self.old.status, AWAITING_RESOURCE)
        # Assigning AMB-1 somewhere else is blocked
        third = make_incident('Medium')
        page = self.client.post(reverse('control_assign', args=[third.code]), {'resource': self.amb.pk}, follow=True)
        self.assertContains(page, f'AMB-1 is already on {self.new.code}. A resource can never have two active jobs.')
        self.assertEqual(third.assignments.count(), 0)
        # The citizen's track page of the old incident explains what happened
        track = self.client.get(reverse('track_code', args=[self.old.code]))
        self.assertContains(track, 'Your assigned team was moved to a more critical emergency.')

    def test_bad_resource_value_is_refused(self):
        page = self.client.post(reverse('control_reallocate', args=[self.new.code]), {'resource': 'abc'}, follow=True)
        self.assertContains(page, 'Unknown resource.')

    def test_command_centre_and_live_data(self):
        self.assertEqual(self.client.get(reverse('control_command')).status_code, 200)
        data = self.client.get(reverse('api_live')).json()['command']
        self.assertEqual(data['threat']['level'], 'CRITICAL')  # a Critical incident with no resource
        self.assertEqual(data['uncovered'][0]['url'], reverse('control_incident', args=[self.new.code]))

    def test_command_centre_needs_login(self):
        self.client.logout()
        self.assertEqual(self.client.get(reverse('control_command')).status_code, 302)


class CheckAiAnswerTests(TestCase):
    def test_good_answer_is_kept(self):
        answer = check_ai_answer({'category': 'Fire', 'confidence': 91, 'description': 'Flames from a shop.'})
        self.assertEqual(answer, {'category': 'Fire', 'confidence': 91, 'description': 'Flames from a shop.'})

    def test_unknown_category_becomes_other(self):
        self.assertEqual(check_ai_answer({'category': 'Volcano', 'confidence': 50, 'description': ''})['category'], 'Other')

    def test_confidence_is_kept_between_0_and_100(self):
        self.assertEqual(check_ai_answer({'category': 'Fire', 'confidence': 250})['confidence'], 100)
        self.assertEqual(check_ai_answer({'category': 'Fire', 'confidence': -5})['confidence'], 0)
        self.assertEqual(check_ai_answer({'category': 'Fire', 'confidence': 'lots'})['confidence'], 0)

    def test_long_description_is_cut(self):
        self.assertEqual(len(check_ai_answer({'category': 'Fire', 'confidence': 1, 'description': 'x' * 500})['description']), 200)


# A tiny fake JPEG: real JPEG files start with the bytes FF D8 FF
FAKE_JPEG = b'\xff\xd8\xff' + b'0' * 100
FAKE_AI_ANSWER = {'category': 'Flood', 'confidence': 82, 'description': 'Water covering a road.'}
PREVIEW = 'data:image/jpeg;base64,/9j/AAAA'


class ReportFlowTests(TestCase):
    """The home page report flow, with the AI replaced by a fake answer (no real AI call, no cost)."""

    def report(self, **fields):
        """Send a report from the home page with sensible defaults."""
        data = {'category': 'Flood', 'location_text': 'Near Kothrud Depot',
                'latitude': '18.5074', 'longitude': '73.8077', 'ai_verdict': '', 'citizen_note': '', 'severity': '',
                'photo_preview': PREVIEW}
        data.update(fields)
        return self.client.post(reverse('home'), data)

    def analyze(self):
        """Pretend the citizen's photo was checked by the AI."""
        with patch('emergency.views.ai_is_enabled', return_value=True), \
             patch('emergency.views.analyze_hazard', return_value=FAKE_AI_ANSWER):
            return self.client.post(reverse('analyze_api'), {'frames': SimpleUploadedFile('f.jpg', FAKE_JPEG)})

    def test_analyze_returns_the_ai_answer(self):
        data = self.analyze().json()
        self.assertTrue(data['ok'])
        self.assertEqual(data['category'], 'Flood')
        self.assertEqual(data['icon'], '🌊')

    def test_analyze_without_api_key_asks_citizen_to_choose(self):
        with patch('emergency.views.ai_is_enabled', return_value=False):
            data = self.client.post(reverse('analyze_api'), {'frames': SimpleUploadedFile('f.jpg', FAKE_JPEG)}).json()
        self.assertFalse(data['ok'])
        self.assertIn('choose the type', data['message'])

    def test_analyze_rejects_files_that_are_not_jpeg(self):
        with patch('emergency.views.ai_is_enabled', return_value=True):
            response = self.client.post(reverse('analyze_api'), {'frames': SimpleUploadedFile('f.jpg', b'not an image')})
        self.assertEqual(response.status_code, 400)

    def test_citizen_agrees_with_ai(self):
        self.analyze()
        self.report(ai_verdict='agree', citizen_note='should be ignored')
        incident = Incident.objects.get()
        self.assertEqual(incident.ai_category, 'Flood')
        self.assertEqual(incident.ai_confidence, 82)
        self.assertFalse(incident.citizen_disagreed)
        self.assertEqual(incident.citizen_note, '')
        self.assertEqual(incident.photo_preview, PREVIEW)
        self.assertEqual(incident.description, 'Water covering a road.')  # AI text used when description is empty

    def test_citizen_says_ai_is_wrong(self):
        self.analyze()
        self.report(category='Other', ai_verdict='disagree', citizen_note="It's a burst water pipe")
        incident = Incident.objects.get()
        self.assertEqual(incident.category, 'Other')
        self.assertEqual(incident.ai_category, 'Flood')
        self.assertTrue(incident.citizen_disagreed)
        self.assertEqual(incident.citizen_note, "It's a burst water pipe")

    def test_report_without_photo_or_ai(self):
        response = self.report(photo_preview='', citizen_note='no AI, so ignored')
        incident = Incident.objects.get()
        self.assertRedirects(response, reverse('report_done', args=[incident.code]))
        self.assertEqual(incident.ai_category, '')
        self.assertEqual(incident.citizen_note, '')
        self.assertEqual(incident.updates.count(), 1)  # first timeline row

    def test_severity_is_auto_detected_from_the_text(self):
        self.report(category='Fire', description='Shop on fire, people trapped upstairs')
        self.assertEqual(Incident.objects.get().severity, 'Critical')

    def test_ai_answer_cannot_be_faked_by_the_browser(self):
        # No /api/analyze/ call happened, so a verdict alone adds no AI result
        self.report(ai_verdict='agree')
        self.assertEqual(Incident.objects.get().ai_category, '')

    def test_bad_photo_preview_is_dropped_but_report_is_kept(self):
        self.report(photo_preview='javascript:alert(1)')
        self.assertEqual(Incident.objects.get().photo_preview, '')

    def test_missing_location_shows_the_form_again(self):
        response = self.report(latitude='', longitude='')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Incident.objects.count(), 0)
