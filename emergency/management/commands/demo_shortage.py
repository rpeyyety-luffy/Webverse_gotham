"""SIMULATED resource shortage for the Phase 2 demo. Run AFTER seed_demo:  python manage.py demo_shortage

1. Every free ambulance is sent to an active High/Medium incident (so none is free).
2. A new Critical "Medical" incident arrives in Katraj with no resource.
The threat level becomes CRITICAL, and the new incident's page offers "Reallocate here".
"""
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand

from emergency.models import Incident, IncidentUpdate, Resource
from emergency.utils import (FINAL_STATUSES, PUNE_AREAS, active_jobs_on, assign_resource, haversine_km,
                             resource_kinds_for, threat_level)


class Command(BaseCommand):
    help = 'SIMULATED shortage: all ambulances busy, then a new Critical incident with no resource.'

    def handle(self, *args, **options):
        """Make the shortage, then print what happened."""
        control = User.objects.filter(username='control').first()  # shown as "by control" in timelines
        self.send_every_free_ambulance(control)
        incident = self.create_critical_incident(control)
        threat = threat_level()
        self.stdout.write(self.style.SUCCESS(
            f'SIMULATED shortage ready. New Critical incident: {incident.code}. '
            f'Threat level: {threat["level"]} ({"; ".join(threat["reasons"])})'))

    def send_every_free_ambulance(self, control):
        """Send each Available ambulance to the nearest active High/Medium incident that has no ambulance yet."""
        lower_priority = Incident.objects.exclude(status__in=FINAL_STATUSES).filter(severity__in=['High', 'Medium'])
        for ambulance in Resource.objects.filter(kind='Ambulance', status='Available'):
            # Best: an incident that needs ambulances and has none. Otherwise: any High/Medium incident.
            needs_one = [i for i in lower_priority
                         if 'Ambulance' in resource_kinds_for(i.category)
                         and not active_jobs_on(i).filter(resource__kind='Ambulance').exists()]
            candidates = needs_one or list(lower_priority)
            if not candidates:
                self.stdout.write(self.style.WARNING(f'{ambulance.code}: no High/Medium incident to send it to.'))
                continue
            target = min(candidates, key=lambda i: haversine_km(i.latitude, i.longitude,
                                                                 ambulance.latitude, ambulance.longitude))
            assign_resource(target, ambulance, control)
            self.stdout.write(f'{ambulance.code} → {target.code} ({target.severity}, {target.category})')

    def create_critical_incident(self, control):
        """A new Critical Medical incident in Katraj, verified, with no resource."""
        lat, lon = PUNE_AREAS['Katraj']
        incident = Incident.objects.create(
            category='Medical',
            severity='Critical',
            latitude=lat + 0.004,   # a little away from the other Katraj incident
            longitude=lon - 0.002,
            location_text='Near Katraj bus depot, Katraj',
            description='[SIMULATED] Wall collapse at a construction site: 3 workers injured, one unconscious.',
            status='Verified',
            is_verified=True,
        )
        IncidentUpdate.objects.create(incident=incident, status='Reported', note='Report received (SIMULATED).')
        IncidentUpdate.objects.create(incident=incident, status='Verified', by=control,
                                      note='Verified by Control Room. No ambulance free.')
        return incident
