"""Tests for utils.py. Run: python manage.py test emergency"""
from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone

from .models import Incident, Resource, Shelter
from .utils import (approx_eta_minutes, assign_resource, auto_severity, change_incident_status,
                    find_possible_duplicates, haversine_km, nearest_area, nearest_shelters,
                    resource_kinds_for, responder_update, suggest_resources)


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
