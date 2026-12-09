"""Business logic as plain Python functions, so each one can be explained and tested alone."""
import math
from datetime import timedelta

from django.utils import timezone

# Words that make an emergency more serious. Checked from most to least serious.
CRITICAL_WORDS = ['trapped', 'unconscious', 'not breathing', 'fire spreading', 'collapsed', 'under debris']
HIGH_WORDS = ['injured', 'bleeding', 'smoke', 'gas smell', 'water entering']

# These categories are always at least High, even with no keywords
ALWAYS_HIGH_CATEGORIES = ['Fire', 'Building Collapse']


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
            assign_resource(incident, nearest, user)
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
        for assignment in incident.assignments.exclude(status='Completed'):
            assignment.status = assignment_status
            if assignment_status == 'Completed':
                assignment.completed_at = timezone.now()
            assignment.save()
            assignment.resource.status = resource_status
            assignment.resource.save()


def assign_resource(incident, resource, user):
    """Send a resource to an incident and record it in the timeline."""
    from .models import Assignment, IncidentUpdate

    Assignment.objects.create(incident=incident, resource=resource, assigned_by=user)
    resource.status = 'Assigned'
    resource.save()

    note = f'{resource.code} ({resource.kind}) assigned.'
    if incident.status in ('Reported', 'Verified'):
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
        still_working = incident.assignments.exclude(status='Completed').count()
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
