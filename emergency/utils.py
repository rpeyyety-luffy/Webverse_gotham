"""Business logic as plain Python functions, so each one can be explained and tested alone."""
import math
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

# Words that make an emergency more serious. Checked from most to least serious.
CRITICAL_WORDS = ['trapped', 'unconscious', 'not breathing', 'fire spreading', 'collapsed', 'under debris']
HIGH_WORDS = ['injured', 'bleeding', 'smoke', 'gas smell', 'water entering']

# These categories are always at least High, even with no keywords
ALWAYS_HIGH_CATEGORIES = ['Fire', 'Building Collapse', 'Cyclone', 'Tsunami', 'Wildfire', 'Volcanic Eruption']

# An incident with one of these statuses is closed (no more help needed)
FINAL_STATUSES = ['Resolved', 'False alarm']

# A job (Assignment) with one of these statuses is finished; any other status means "active"
FINISHED_JOB_STATUSES = ['Completed', 'Reallocated']

# The status an incident gets when its only team is moved to a more critical emergency
AWAITING_RESOURCE = 'Verified – awaiting resource'


def haversine_km(lat1, lon1, lat2, lon2):
    """Return the straight-line distance in km between two map points."""
    earth_radius_km = 6371
    # The formula works with angles in radians, not degrees
    lat1, lon1, lat2, lon2 = map(math.radians, [lat1, lon1, lat2, lon2])
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    # Standard haversine formula
    a = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * earth_radius_km * math.asin(math.sqrt(a))


def auto_severity(category, description):
    """Guess the severity from keywords in the description. Control Room can change it later."""
    text = description.lower()  # so "TRAPPED" and "trapped" both match

    if any(word in text for word in CRITICAL_WORDS):
        return 'Critical'
    if any(word in text for word in HIGH_WORDS) or category in ALWAYS_HIGH_CATEGORIES:
        return 'High'
    if category == 'Other':
        return 'Low'
    return 'Medium'


def find_possible_duplicates(incident, radius_km=0.5, minutes=60):
    """Return other incidents of the same category, nearby and reported close in time, nearest first."""
    from .models import Incident  # imported here so this file has no import loop with models.py

    # Compare with the time THIS incident was reported (60 min before or after it)
    reported_at = incident.created_at or timezone.now()
    window = timedelta(minutes=minutes)
    candidates = Incident.objects.filter(
        category=incident.category,
        created_at__gte=reported_at - window,
        created_at__lte=reported_at + window,
    ).exclude(pk=incident.pk)

    # Then keep only the ones within the radius, using our distance function
    nearby = []
    for other in candidates:
        distance = haversine_km(incident.latitude, incident.longitude, other.latitude, other.longitude)
        if distance <= radius_km:
            nearby.append((distance, other))

    nearby.sort(key=lambda pair: pair[0])  # smallest distance first
    return [other for distance, other in nearby]


# ---------- Resources: which kind, how far, how long ----------

# Which resource kinds can help with each category (most useful first)
KINDS_FOR_CATEGORY = {
    'Fire': ['Fire Truck', 'Ambulance'],
    'Flood': ['Boat Team', 'Rescue Team'],
    'Earthquake': ['Rescue Team', 'Ambulance'],
    'Road Accident': ['Ambulance', 'Police'],
    'Building Collapse': ['Rescue Team', 'Ambulance'],
    'Landslide': ['Rescue Team', 'Ambulance'],
    'Medical': ['Ambulance'],
    'Gas Leak/Industrial': ['Fire Truck', 'Ambulance'],
    'Cyclone': ['Rescue Team', 'Boat Team', 'Ambulance'],
    'Tsunami': ['Boat Team', 'Rescue Team', 'Ambulance'],
    'Wildfire': ['Fire Truck', 'Rescue Team', 'Ambulance'],
    'Volcanic Eruption': ['Rescue Team', 'Ambulance'],
    'Severe Storm': ['Rescue Team', 'Fire Truck', 'Ambulance'],
    'Heatwave': ['Ambulance'],
    'Pandemic': ['Ambulance'],
    'Other': ['Police', 'Rescue Team'],
}


def approx_eta_minutes(distance_km, speed_kmh=30):
    """Return the approximate travel time in whole minutes (straight line ÷ average city speed)."""
    minutes = distance_km / speed_kmh * 60  # hours -> minutes
    return max(1, round(minutes))  # never show "0 min"


def resource_kinds_for(category):
    """Return the list of resource kinds suitable for a category."""
    return KINDS_FOR_CATEGORY.get(category, ['Ambulance'])


def suggest_resources(incident, limit=5):
    """Return available resources of the right kind, nearest first, with distance and ETA."""
    from .models import Resource

    kinds = resource_kinds_for(incident.category)
    available = Resource.objects.filter(status='Available', kind__in=kinds)

    suggestions = []
    for resource in available:
        distance = haversine_km(incident.latitude, incident.longitude, resource.latitude, resource.longitude)
        suggestions.append({
            'resource': resource,
            'distance_km': round(distance, 1),
            'eta_minutes': approx_eta_minutes(distance),
        })

    suggestions.sort(key=lambda s: s['distance_km'])  # nearest first
    return suggestions[:limit]  # only the first few


def auto_dispatch_resources(incident, user=None):
    """Assign the closest available unit for every type needed by an incident."""
    from .models import Resource

    dispatched = []
    for kind in resource_kinds_for(incident.category):
        candidates = Resource.objects.filter(status='Available', kind=kind)
        nearest = min(candidates, key=lambda resource: haversine_km(
            incident.latitude, incident.longitude, resource.latitude, resource.longitude,
        ), default=None)
        if nearest:
            try:
                assign_resource(incident, nearest, user)
            except ValueError:
                continue  # it already has a job (wrongly marked Available): skip it, never block the report
            dispatched.append(nearest)
    return dispatched


# ---------- Changing things (every change also adds a timeline row) ----------

# When the incident reaches this status, its active assignments and resources change to match:
# incident status: (assignment status, resource status)
SYNC_FOR_STATUS = {
    'En route': ('En route', 'En route'),
    'Arrived': ('Arrived', 'Busy'),
    'Resolved': ('Completed', 'Available'),
    'False alarm': ('Completed', 'Available'),
}


def change_incident_status(incident, status, user, note=''):
    """Change an incident's status, add a timeline row, and update its assigned resources."""
    from .models import IncidentUpdate

    incident.status = status
    if status == 'False alarm':
        incident.is_verified = False
    elif status != 'Reported':
        incident.is_verified = True  # any later step means someone has checked it
    incident.save()

    IncidentUpdate.objects.create(incident=incident, status=status, note=note, by=user)

    if status in SYNC_FOR_STATUS:
        assignment_status, resource_status = SYNC_FOR_STATUS[status]
        # Only assignments that are not finished yet
        for assignment in incident.assignments.exclude(status__in=FINISHED_JOB_STATUSES):
            assignment.status = assignment_status
            if assignment_status == 'Completed':
                assignment.completed_at = timezone.now()
            assignment.save()
            assignment.resource.status = resource_status
            assignment.resource.save()


def assign_resource(incident, resource, user):
    """Send a resource to an incident and record it in the timeline. Raises ValueError if it already has a job."""
    from .models import Assignment

    with transaction.atomic():  # all steps happen, or none
        check_no_active_job(resource)  # rule: a resource can never have two active jobs
        Assignment.objects.create(incident=incident, resource=resource, assigned_by=user)
        resource.status = 'Assigned'
        resource.save()
        log_new_resource(incident, user, f'{resource.code} ({resource.kind}) assigned.')


def log_new_resource(incident, user, note):
    """Timeline row for a resource that was just sent; moves the incident to 'Resource Assigned' if needed."""
    from .models import IncidentUpdate

    if incident.status in ('Reported', 'Verified', AWAITING_RESOURCE):
        change_incident_status(incident, 'Resource Assigned', user, note)
    else:
        # Already further along (e.g. En route): keep the status, just log the extra resource
        IncidentUpdate.objects.create(incident=incident, status=incident.status, note=note, by=user)


# ---------- Places: areas and shelters ----------

# Approximate centre of each Pune locality (latitude, longitude). Used for demo data and "area level" alerts.
PUNE_AREAS = {
    'Kothrud': (18.5074, 73.8077),
    'Shivajinagar': (18.5308, 73.8475),
    'Swargate': (18.5018, 73.8636),
    'Hadapsar': (18.5089, 73.9260),
    'Baner': (18.5590, 73.7868),
    'Bibwewadi': (18.4690, 73.8640),
    'Sinhagad Road': (18.4800, 73.8200),
    'Katraj': (18.4529, 73.8652),
}


def nearest_area(lat, lon):
    """Return the name of the closest Pune locality, e.g. 'Kothrud' (hides the exact spot)."""
    # min() picks the area name whose centre has the smallest distance to the point
    return min(PUNE_AREAS, key=lambda name: haversine_km(lat, lon, *PUNE_AREAS[name]))


def nearest_shelters(lat, lon, category, limit=3):
    """Return open shelters suitable for the category, nearest first, with their distance."""
    from .models import Shelter

    results = []
    for shelter in Shelter.objects.filter(is_open=True):
        if category in shelter.suitable_categories():
            distance = haversine_km(lat, lon, shelter.latitude, shelter.longitude)
            results.append({'shelter': shelter, 'distance_km': round(distance, 1)})

    results.sort(key=lambda r: r['distance_km'])  # nearest first
    return results[:limit]


# ---------- Responder updates ----------

# The incident moves forward through these steps (never backwards)
INCIDENT_STEPS = ['Reported', 'Verified', 'Resource Assigned', 'En route', 'Arrived', 'Resolved']

# A responder can only press the next button in this order
NEXT_STEP = {'Assigned': 'En route', 'En route': 'Arrived', 'Arrived': 'Completed'}

# What the resource's own status becomes for each responder step
RESOURCE_STATUS_FOR_STEP = {'En route': 'En route', 'Arrived': 'Busy', 'Completed': 'Available'}


def responder_update(assignment, new_status, user):
    """A responder moves their own job forward: En route -> Arrived -> Completed."""
    from .models import IncidentUpdate

    incident = assignment.incident
    resource = assignment.resource
    kind = resource.kind

    # 1. This job and this vehicle only (other units on the same incident are not touched)
    assignment.status = new_status
    if new_status == 'Completed':
        assignment.completed_at = timezone.now()
    assignment.save()
    resource.status = RESOURCE_STATUS_FOR_STEP[new_status]
    resource.save()

    # 2. Completed: resolve the incident only when the LAST unit finishes
    if new_status == 'Completed':
        still_working = incident.assignments.exclude(status__in=FINISHED_JOB_STATUSES).count()
        if still_working == 0:
            change_incident_status(incident, 'Resolved', user, f'{kind} completed its work. Incident resolved.')
        else:
            IncidentUpdate.objects.create(incident=incident, status=incident.status, by=user,
                                          note=f'{kind} completed its work. {still_working} unit(s) still on site.')
        return

    # 3. En route / Arrived: move the incident forward if this is further than it has got so far
    if incident.status in INCIDENT_STEPS and INCIDENT_STEPS.index(new_status) > INCIDENT_STEPS.index(incident.status):
        incident.status = new_status
        incident.save()
    note = f'{kind} is on the way.' if new_status == 'En route' else f'{kind} has arrived.'
    IncidentUpdate.objects.create(incident=incident, status=incident.status, note=note, by=user)


# ---------- Phase 2, Challenge 1: resource shortage and reallocation ----------

# From least to most serious. Used to compare two severities.
SEVERITY_ORDER = ['Low', 'Medium', 'High', 'Critical']

# Only a team that has not reached the scene yet may be moved. A team that has Arrived is
# already treating people, so we never pull it away.
MOVABLE_JOB_STATUSES = ['Assigned', 'En route']


def is_lower_priority(severity, other_severity):
    """True if severity is less serious than other_severity, e.g. ('High', 'Critical') -> True."""
    return SEVERITY_ORDER.index(severity) < SEVERITY_ORDER.index(other_severity)


def active_job_of(resource):
    """Return the resource's unfinished job (an Assignment), or None if it has no job."""
    return resource.assignments.exclude(status__in=FINISHED_JOB_STATUSES).first()


def active_jobs_on(incident):
    """Return the incident's unfinished jobs (the resources still helping it)."""
    return incident.assignments.exclude(status__in=FINISHED_JOB_STATUSES)


def check_no_active_job(resource):
    """Raise ValueError if the resource already has an active job (a resource can never have two)."""
    job = active_job_of(resource)
    if job is not None:
        raise ValueError(f'{resource.code} is already on {job.incident.code}. '
                         'A resource can never have two active jobs.')


def reallocation_problem(job, to_incident):
    """Return why this job's resource may NOT be moved to to_incident, or '' if it may."""
    if job.status not in MOVABLE_JOB_STATUSES:
        return 'Cannot reallocate (already working on site)'
    if not is_lower_priority(job.incident.severity, to_incident.severity):
        return 'Cannot reallocate (equal or higher priority)'
    return ''


def busy_resources_for(incident):
    """Busy resources of the right kind for this incident, nearest first, and whether each may be moved here."""
    from .models import Resource

    rows = []
    for resource in Resource.objects.filter(kind__in=resource_kinds_for(incident.category)):
        job = active_job_of(resource)
        if job is None or job.incident_id == incident.pk:
            continue  # no job (free or offline), or already helping this incident
        current = job.incident
        others = [other.resource.code for other in active_jobs_on(current).exclude(pk=job.pk)]
        if others:
            confirm_text = f'{current.code} ({current.severity}) will still have {", ".join(others)}. Move {resource.code} here?'
        else:
            confirm_text = f'{current.code} ({current.severity}) will be left without a resource. Continue?'
        distance = haversine_km(incident.latitude, incident.longitude, resource.latitude, resource.longitude)
        rows.append({
            'resource': resource,
            'job': job,
            'current': current,
            'area': nearest_area(current.latitude, current.longitude),
            'distance_km': round(distance, 1),
            'eta_minutes': approx_eta_minutes(distance),
            'problem': reallocation_problem(job, incident),  # '' means the button is shown
            'confirm_text': confirm_text,
        })
    rows.sort(key=lambda row: row['distance_km'])  # nearest first
    return rows


def reallocate_resource(resource, from_incident, to_incident, user):
    """Move a resource from a less serious incident to a more serious one. Raises ValueError if not allowed."""
    from .models import Assignment, IncidentUpdate, Resource

    # transaction.atomic(): every step below happens, or (if anything fails) none of them do
    with transaction.atomic():
        # Lock this resource's row so two Control Room users can't move it at the same moment
        resource = Resource.objects.select_for_update().get(pk=resource.pk)
        job = active_job_of(resource)
        if job is None or job.incident_id != from_incident.pk:
            raise ValueError(f'{resource.code} is no longer on {from_incident.code}. Please refresh the page.')
        if to_incident.status in FINAL_STATUSES:
            raise ValueError(f'{to_incident.code} is already closed.')
        problem = reallocation_problem(job, to_incident)
        if problem:
            raise ValueError(f'{resource.code}: {problem}.')

        # 1. Stop the old job
        job.status = 'Reallocated'
        job.completed_at = timezone.now()
        job.save()

        # 2. Start the new job (the old one is finished now, so this check must pass)
        check_no_active_job(resource)
        Assignment.objects.create(incident=to_incident, resource=resource, assigned_by=user)
        resource.status = 'Assigned'
        resource.save()

        # 3. Timeline of the new incident
        log_new_resource(to_incident, user, f'{resource.code} reallocated to {to_incident.code} '
                                            f'({to_incident.severity}) from {from_incident.code}.')

        # 4. Timeline of the old incident: is anyone still helping it?
        taken = f'{resource.code} taken for {to_incident.code} ({to_incident.severity}).'
        still_there = active_jobs_on(from_incident).count()
        if still_there == 0:
            change_incident_status(from_incident, AWAITING_RESOURCE, user, f'{taken} No resource assigned now.')
        else:
            IncidentUpdate.objects.create(incident=from_incident, status=from_incident.status, by=user,
                                          note=f'{taken} {still_there} other unit(s) still assigned.')


# ---------- Phase 2, Challenge 2: Command Centre ----------

THREAT_LEVELS = ['NORMAL', 'ELEVATED', 'CRITICAL']  # from calm to worst


def uncovered_incidents():
    """Active incidents (not Resolved / False alarm) that have no active assignment, oldest first."""
    from .models import Incident

    active = Incident.objects.exclude(status__in=FINAL_STATUSES).order_by('created_at')
    return [incident for incident in active if not active_jobs_on(incident).exists()]


def threat_level():
    """Return {'level': NORMAL / ELEVATED / CRITICAL, 'reasons': [...]} using simple fixed rules."""
    from .models import Incident, Resource

    active = Incident.objects.exclude(status__in=FINAL_STATUSES)
    critical_count = active.filter(severity='Critical').count()
    uncovered = uncovered_incidents()
    available = Resource.objects.filter(status='Available').count()

    # CRITICAL rules: 2+ critical incidents, or a High/Critical incident with no resource
    critical_reasons = []
    if critical_count >= 2:
        critical_reasons.append(f'{critical_count} critical incidents active')
    for incident in uncovered:
        if incident.severity in ('High', 'Critical'):
            critical_reasons.append(f'{incident.code} ({incident.severity}) has no resource')

    # ELEVATED rules: 1 critical incident, any other incident with no resource, or under 2 free resources
    elevated_reasons = []
    if critical_count == 1:
        elevated_reasons.append('1 critical incident active')
    for incident in uncovered:
        if incident.severity not in ('High', 'Critical'):
            elevated_reasons.append(f'{incident.code} ({incident.severity}) has no resource')
    if available < 2:
        elevated_reasons.append(f'Only {available} resource(s) available')

    if critical_reasons:
        level = 'CRITICAL'
    elif elevated_reasons:
        level = 'ELEVATED'
    else:
        level = 'NORMAL'
    return {'level': level, 'reasons': critical_reasons + elevated_reasons}


def city_status():
    """Public version of threat_level(): the level and its top reason, with no incident codes."""
    threat = threat_level()
    if not threat['reasons']:
        return {'level': threat['level'], 'reason': 'No major emergencies right now'}
    reason = threat['reasons'][0]
    if reason.endswith('has no resource'):  # e.g. "INC-0009 (Critical) has no resource"
        severity = reason.split('(')[1].split(')')[0]  # the word between the brackets
        reason = f'A {severity} emergency is waiting for a response team'  # hide the code (may be unverified)
    return {'level': threat['level'], 'reason': reason}


def resources_by_kind():
    """For each resource kind: how many are Available, Deployed (on a job) and in total."""
    from .models import RESOURCE_KIND_CHOICES, Resource

    rows = []
    for kind, label in RESOURCE_KIND_CHOICES:
        resources = Resource.objects.filter(kind=kind)
        available = resources.filter(status='Available').count()
        rows.append({
            'kind': kind,
            'available': available,
            'deployed': resources.filter(status__in=['Assigned', 'En route', 'Busy']).count(),
            'total': resources.count(),
            'shortage': available == 0,
        })
    return rows


def incident_summary(incident):
    """Short, safe facts about one incident for the Command Centre lists."""
    return {
        'code': incident.code,
        'category': incident.category,
        'severity': incident.severity,
        'status': incident.status,
        'area': nearest_area(incident.latitude, incident.longitude),
        'minutes_waiting': int((timezone.now() - incident.created_at).total_seconds() // 60),
        'resources': [job.resource.code for job in active_jobs_on(incident)],
    }


def command_centre_data():
    """Everything the Command Centre shows: threat level, counts, resources, shortages, critical incidents."""
    from .models import Incident

    active = Incident.objects.exclude(status__in=FINAL_STATUSES)
    uncovered = uncovered_incidents()
    critical = active.filter(severity='Critical').order_by('created_at')
    return {
        'threat': threat_level(),
        'counts': {'active': active.count(), 'critical': critical.count(), 'uncovered': len(uncovered)},
        'resources': resources_by_kind(),
        'uncovered': [incident_summary(incident) for incident in uncovered],
        'critical': [incident_summary(incident) for incident in critical],
    }
