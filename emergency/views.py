"""Page logic: each function receives a request and returns a page (or a redirect)."""
import time
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.text import slugify
from django.views.decorators.http import require_POST

from .forms import AssignForm, ReallocateForm, ReportForm, ResourceStatusForm, StatusForm
from .hazard_ai import MAX_IMAGE_BYTES, MAX_IMAGES, ai_is_enabled, analyze_hazard
from .models import (CATEGORY_CHOICES, INCIDENT_STATUS_CHOICES, SEVERITY_CHOICES, Assignment,
                     EmergencyContact, Incident, IncidentUpdate, Resource, SafetyGuide, Shelter)
from .utils import (AWAITING_RESOURCE, FINAL_STATUSES, FINISHED_JOB_STATUSES, NEXT_STEP, PUNE_AREAS,
                    active_job_of, approx_eta_minutes, assign_resource, auto_severity,
                    busy_resources_for, change_incident_status, city_status, command_centre_data,
                    find_possible_duplicates, haversine_km, nearest_area, nearest_shelters,
                    reallocate_resource, responder_update, suggest_resources)

# Icon shown next to each emergency type (home page chips, safety buttons, alerts)
CATEGORY_ICONS = {
    'Cyclone': '🌀', 'Tsunami': '🌊', 'Wildfire': '🔥', 'Volcanic Eruption': '🌋',
    'Severe Storm': '⛈️', 'Heatwave': '🌡️', 'Pandemic': '🦠',
    'Fire': '🔥', 'Flood': '🌊', 'Earthquake': '🌍', 'Road Accident': '🚗',
    'Building Collapse': '🏚️', 'Landslide': '⛰️', 'Medical': '🚑',
    'Gas Leak/Industrial': '☣️', 'Other': '❗',
}

# Photo checks cost money, so each visitor may run at most this many per hour
ANALYSES_PER_HOUR = 10



def category_slug(category):
    """Turn a category into a short web-address name, e.g. 'Gas Leak/Industrial' -> 'gas-leak-industrial'."""
    return slugify(category.replace('/', ' '))  # slugify would drop the '/', so make it a space first


# Look up a category from its web-address name, e.g. 'road-accident' -> 'Road Accident'
CATEGORY_FROM_SLUG = {category_slug(value): value for value, label in CATEGORY_CHOICES}


def home(request):
    """Home page = the report flow: photo/video -> AI check -> confirm type -> location -> send."""
    if request.method == 'POST':
        form = ReportForm(request.POST)
        if form.is_valid():
            incident = form.save(commit=False)  # build the incident but don't save yet
            add_ai_result(incident, request.session.get('last_ai'), form.cleaned_data['ai_verdict'])
            if not incident.description.strip():
                # Description is optional, so fall back to what we already know
                incident.description = incident.citizen_note or incident.ai_summary or 'No description given.'
            if not incident.severity:  # citizen left it on "Auto-detect"
                incident.severity = auto_severity(incident.category, f'{incident.description} {incident.citizen_note}')
            incident.save()  # now it gets its INC-xxxx code
            request.session.pop('last_ai', None)  # this AI answer is used up

            note = 'Report received from citizen.'
            duplicates = find_possible_duplicates(incident)
            if duplicates:
                # Flag it for the Control Room – never delete it
                incident.duplicate_of = duplicates[0]  # the nearest one
                incident.save(update_fields=['duplicate_of'])
                note += f' Flagged as possible duplicate of {duplicates[0].code} for Control Room review.'

            # First row of the timeline
            IncidentUpdate.objects.create(incident=incident, status='Reported', note=note)
            return redirect('report_done', code=incident.code)
        start_step = 'details'  # form had errors: go straight back to the details step
    else:
        # Links like /?category=Fire (from the safety pages) skip straight to the details step
        category = request.GET.get('category', '')
        if category in CATEGORY_ICONS:
            form = ReportForm(initial={'category': category})
            start_step = 'details'
        else:
            form = ReportForm()
            start_step = 'photo'

    return render(request, 'emergency/home.html', {
        'form': form,
        'start_step': start_step,
        'categories': [(value, CATEGORY_ICONS[value]) for value, label in CATEGORY_CHOICES],
        'ai_enabled': ai_is_enabled(),
        'city_status': city_status(),  # public badge: level + top reason, no incident codes
        # Small public counts. Only verified incidents are counted (public pages never show unverified ones)
        'home_stats': {
            'active': Incident.objects.filter(is_verified=True).exclude(status__in=FINAL_STATUSES).count(),
            'teams': Resource.objects.filter(status='Available').count(),
            'shelters': Shelter.objects.filter(is_open=True).count(),
        },
    })


def add_ai_result(incident, ai, verdict):
    """Copy the AI's answer (kept on the server, so it can't be faked) and the citizen's verdict onto the incident."""
    if not ai or verdict not in ('agree', 'disagree'):
        incident.citizen_note = ''  # no AI step happened, so there was nothing to correct
        return
    incident.ai_category = ai['category']
    incident.ai_confidence = ai['confidence']
    incident.ai_summary = ai['description']
    # Also counts as "disagreed" if the citizen ended up choosing a different type
    incident.citizen_disagreed = verdict == 'disagree' or incident.category != ai['category']
    if not incident.citizen_disagreed:
        incident.citizen_note = ''


def report(request):
    """Old address /report/: send people to the home page, which is now the report flow."""
    if request.GET:
        return redirect(f"{reverse('home')}?{request.GET.urlencode()}")  # keep ?category=...
    return redirect('home')


@require_POST
def analyze_api(request):
    """Look at the citizen's photo (or video frames) with the AI and suggest the hazard type, as JSON."""
    choose_yourself = 'Please choose the type of emergency yourself.'
    if not ai_is_enabled():
        return JsonResponse({'ok': False, 'message': f'Photo check is switched off. {choose_yourself}'})

    # Each check costs money, so allow at most ANALYSES_PER_HOUR per visitor per hour
    now = time.time()
    recent = [t for t in request.session.get('ai_times', []) if now - t < 3600]
    if len(recent) >= ANALYSES_PER_HOUR:
        return JsonResponse({'ok': False, 'message': f'Too many photo checks. {choose_yourself}'}, status=429)

    images = []
    for upload in request.FILES.getlist('frames')[:MAX_IMAGES]:
        data = upload.read(MAX_IMAGE_BYTES + 1)  # read one extra byte to notice files that are too big
        # Every JPEG file starts with the bytes FF D8 FF
        if len(data) > MAX_IMAGE_BYTES or not data.startswith(b'\xff\xd8\xff'):
            return JsonResponse({'ok': False, 'message': f'That image could not be used. {choose_yourself}'}, status=400)
        images.append(data)
    if not images:
        return JsonResponse({'ok': False, 'message': f'No image received. {choose_yourself}'}, status=400)

    request.session['ai_times'] = recent + [now]
    result = analyze_hazard(images)
    if result is None:
        request.session.pop('last_ai', None)
        return JsonResponse({'ok': False, 'message': f"We couldn't check the photo. {choose_yourself}"})

    request.session['last_ai'] = result  # remembered until the report is sent
    return JsonResponse({'ok': True, 'icon': CATEGORY_ICONS[result['category']], **result})


def report_done(request, code):
    """Success page that shows the new incident code in large text."""
    incident = get_object_or_404(Incident, code=code)
    return render(request, 'emergency/report_done.html', {
        'incident': incident,
        'safety_slug': category_slug(incident.category),  # for the "What to do now" button
    })


# Steps on the track page progress bar: (label shown, status that reaches this step)
TRACK_STEPS = [('Reported', 'Reported'), ('Verified', 'Verified'), ('Assigned', 'Resource Assigned'),
               ('En route', 'En route'), ('Arrived', 'Arrived'), ('Resolved', 'Resolved')]


def track_progress(status):
    """List of (label, 'done' / 'current' / 'todo') for the progress bar, or [] for a false alarm."""
    statuses = [step_status for label, step_status in TRACK_STEPS]
    if status == AWAITING_RESOURCE:  # its team was moved: back to "Verified"
        status = 'Verified'
    if status not in statuses:  # e.g. "False alarm": no bar
        return []
    current = statuses.index(status)
    return [(label, 'done' if i < current else 'current' if i == current else 'todo')
            for i, (label, step_status) in enumerate(TRACK_STEPS)]


def track(request, code=None):
    """Track page: enter a code, then see the incident's status and timeline."""
    # The search box sends ?code=..., so move it into the URL (/track/INC-0001/)
    if code is None and request.GET.get('code'):
        return redirect('track_code', code=request.GET['code'].strip().upper())

    incident = None
    help_on_way, nearby_shelters, guide = [], [], None
    if code:
        # filter().first() returns None instead of an error page when the code is wrong
        incident = Incident.objects.filter(code=code.upper()).first()

    if incident and incident.status != 'False alarm':
        # Which kinds of help are coming, and roughly how far away (kind only: no codes or phones)
        for assignment in incident.assignments.exclude(status__in=FINISHED_JOB_STATUSES):
            resource = assignment.resource
            distance = haversine_km(resource.latitude, resource.longitude, incident.latitude, incident.longitude)
            help_on_way.append({
                'kind': resource.kind,
                'status': assignment.status,
                'eta_minutes': approx_eta_minutes(distance),
                'latitude': resource.latitude,
                'longitude': resource.longitude,
            })
        # Connects Feature 1 to Feature 3: where to go, and what to do
        nearby_shelters = nearest_shelters(incident.latitude, incident.longitude, incident.category)
        guide = SafetyGuide.objects.filter(category=incident.category).first()

    return render(request, 'emergency/track.html', {
        'code': code,
        'incident': incident,
        'help_on_way': help_on_way,
        'response_map': {
            'incident': {'latitude': incident.latitude, 'longitude': incident.longitude},
            'resources': help_on_way,
        } if incident and help_on_way else None,
        'nearby_shelters': nearby_shelters,
        'guide': guide,
        # Its team was moved to a more critical emergency (see utils.reallocate_resource)
        'team_moved': incident is not None and incident.status == AWAITING_RESOURCE,
        'auto_refresh': incident is not None and incident.status not in FINAL_STATUSES,
        'progress': track_progress(incident.status) if incident else [],
    })


def severity_api(request):
    """Return the suggested severity as JSON, used by the report form while the citizen types."""
    category = request.GET.get('category', '')
    description = request.GET.get('description', '')
    return JsonResponse({'severity': auto_severity(category, description)})


def shelters(request):
    """Shelters page: map and list, filtered by category and open/closed."""
    category = request.GET.get('category', '')
    open_only = request.GET.get('open') == '1'  # the checkbox sends open=1 when ticked

    shelter_list = Shelter.objects.all()
    if open_only:
        shelter_list = shelter_list.filter(is_open=True)
    if category:
        # suitable_for is a comma list, so check it in Python
        shelter_list = [s for s in shelter_list if category in s.suitable_categories()]

    # Data for the map; json_script in the template turns this into safe JavaScript data
    map_points = [
        {'name': s.name, 'lat': s.latitude, 'lon': s.longitude, 'is_open': s.is_open,
         'occupancy': s.current_occupancy, 'capacity': s.capacity,
         'address': s.address, 'facilities': s.facilities, 'phone': s.contact}
        for s in shelter_list
    ]
    return render(request, 'emergency/shelters.html', {
        'shelters': shelter_list,
        'map_points': map_points,
        'category': category,
        'open_only': open_only,
        'category_choices': CATEGORY_CHOICES,
    })


def safety_index(request):
    """Safety page: one button per disaster type, plus emergency phone numbers."""
    categories = [(value, CATEGORY_ICONS[value], category_slug(value)) for value, label in CATEGORY_CHOICES]
    return render(request, 'emergency/safety_index.html', {
        'categories': categories,
        'contacts': EmergencyContact.objects.all(),
    })


def safety_detail(request, slug):
    """Before / during / after tips for one disaster type."""
    category = CATEGORY_FROM_SLUG.get(slug)
    if category is None:
        raise Http404('Unknown category')  # shows the "Page not found" page
    return render(request, 'emergency/safety_detail.html', {
        'category': category,
        'icon': CATEGORY_ICONS[category],
        'guide': SafetyGuide.objects.filter(category=category).first(),  # None if not added yet
        'contacts': EmergencyContact.objects.all(),
    })


def alerts(request):
    """Public alerts: verified, active incidents at area level only (no personal info)."""
    active_verified = Incident.objects.filter(is_verified=True).exclude(status__in=FINAL_STATUSES)

    # Copy ONLY the safe fields. The template never gets the incident itself,
    # so it cannot show the description, exact location or reporter by mistake.
    alert_list = []
    for incident in active_verified:
        area = nearest_area(incident.latitude, incident.longitude)
        lat, lon = PUNE_AREAS[area]  # the area's centre, not the incident's exact spot
        alert_list.append({
            'category': incident.category,
            'icon': CATEGORY_ICONS[incident.category],
            'severity': incident.severity,
            'status': incident.status,
            'area': area,
            'lat': lat,
            'lon': lon,
            'created_at': incident.created_at,
            'safety_slug': category_slug(incident.category),
        })

    # The map only needs these fields (dates can't go into JSON directly)
    map_points = [{k: a[k] for k in ('category', 'severity', 'area', 'lat', 'lon')} for a in alert_list]
    return render(request, 'emergency/alerts.html', {
        'alerts': alert_list, 'map_points': map_points, 'city_status': city_status(),
    })


# =====================  LOGIN AND ROLES  =====================

def in_group(user, group_name):
    """True if the user is in this group. The admin (superuser) is allowed everywhere."""
    return user.is_superuser or user.groups.filter(name=group_name).exists()


def group_required(group_name):
    """Make a decorator: user must be logged in AND in this group."""
    def decorator(view):
        @wraps(view)  # keeps the original view's name, useful in error messages
        def wrapper(request, *args, **kwargs):
            if not in_group(request.user, group_name):
                return render(request, 'emergency/not_allowed.html', status=403)
            return view(request, *args, **kwargs)
        return login_required(wrapper)  # not logged in -> go to the login page first
    return decorator


control_room_required = group_required('control_room')
responder_required = group_required('responder')


@login_required
def after_login(request):
    """Send each role to its own start page after logging in."""
    if in_group(request.user, 'control_room'):
        return redirect('control_dashboard')
    if in_group(request.user, 'responder'):
        return redirect('responder_jobs')
    return redirect('home')


# =====================  CONTROL ROOM  =====================


def dashboard_stats():
    """Numbers for the four stat cards (used by the dashboard and /api/live/)."""
    active = Incident.objects.exclude(status__in=FINAL_STATUSES)
    return {
        'active': active.count(),
        'critical': active.filter(severity='Critical').count(),
        'ambulances': Resource.objects.filter(kind='Ambulance', status='Available').count(),
        'fire_trucks': Resource.objects.filter(kind='Fire Truck', status='Available').count(),
    }


@control_room_required
def control_dashboard(request):
    """Control Room dashboard: stat cards, live map and a filterable incident list."""
    incidents = Incident.objects.all()
    # Each filter is optional: only apply it if something was chosen
    filters = {
        'status': request.GET.get('status', ''),
        'category': request.GET.get('category', ''),
        'severity': request.GET.get('severity', ''),
    }
    for field, value in filters.items():
        if value:
            incidents = incidents.filter(**{field: value})  # e.g. .filter(status='Verified')

    return render(request, 'emergency/control_dashboard.html', {
        'stats': dashboard_stats(),
        'incidents': incidents,
        'filters': filters,
        'status_choices': INCIDENT_STATUS_CHOICES,
        'category_choices': CATEGORY_CHOICES,
        'severity_choices': SEVERITY_CHOICES,
    })


@control_room_required
def api_live(request):
    """JSON data the dashboard asks for every 5 seconds (stats, map markers, newest incident)."""
    latest = Incident.objects.order_by('-id').first()
    active = Incident.objects.exclude(status__in=FINAL_STATUSES)
    command = command_centre_data()
    # Add the link to each incident's Control Room page
    for item in command['uncovered'] + command['critical']:
        item['url'] = reverse('control_incident', args=[item['code']])
    return JsonResponse({
        'stats': dashboard_stats(),
        'command': command,  # threat level and the Command Centre lists
        'latest': {
            'id': latest.id,
            'code': latest.code,
            'category': latest.category,
            'severity': latest.severity,
            'status': latest.status,
            'location': latest.location_text,
            'description': latest.description,
            'people_affected': latest.people_affected,
            'reported_at': latest.created_at.strftime('%d %b %Y, %H:%M'),
            'url': reverse('control_incident', args=[latest.code]),
        } if latest else None,
        'incidents': [
            {'code': i.code, 'category': i.category, 'severity': i.severity, 'status': i.status,
             'location': i.location_text, 'lat': i.latitude, 'lon': i.longitude,
             'url': reverse('control_incident', args=[i.code])}
            for i in active
        ],
        'resources': [
            {'code': r.code, 'kind': r.kind, 'status': r.status, 'lat': r.latitude, 'lon': r.longitude}
            for r in Resource.objects.all()
        ],
        'shelters': [
            {'name': s.name, 'capacity': s.capacity, 'occupancy': s.current_occupancy,
             'is_open': s.is_open, 'lat': s.latitude, 'lon': s.longitude}
            for s in Shelter.objects.all()
        ],
    })


@control_room_required
def control_incident(request, code):
    """Incident detail page for the Control Room (shows private reporter info)."""
    incident = get_object_or_404(Incident, code=code)
    is_closed = incident.status in FINAL_STATUSES
    suggestions = [] if is_closed else suggest_resources(incident)
    return render(request, 'emergency/control_incident.html', {
        'incident': incident,
        'status_form': StatusForm(initial={'severity': incident.severity, 'status': incident.status}),
        'duplicates': find_possible_duplicates(incident),
        'suggestions': suggestions,
        # No free resource of the right kind: show the busy ones, which may be reallocated
        'busy_resources': busy_resources_for(incident) if not is_closed and not suggestions else [],
        'is_closed': is_closed,
    })


@require_POST  # these buttons change data, so only accept form submissions
@control_room_required
def control_verify(request, code):
    """Mark a report as checked and real."""
    incident = get_object_or_404(Incident, code=code)
    if incident.status == 'Reported':
        change_incident_status(incident, 'Verified', request.user, 'Report verified by Control Room.')
    else:
        incident.is_verified = True
        incident.save()
    messages.success(request, f'{incident.code} verified.')
    return redirect('control_incident', code=code)


@require_POST
@control_room_required
def control_false_alarm(request, code):
    """Mark a report as a false alarm (it is kept, never deleted)."""
    incident = get_object_or_404(Incident, code=code)
    change_incident_status(incident, 'False alarm', request.user, 'Marked as false alarm by Control Room.')
    messages.success(request, f'{incident.code} marked as false alarm. Any assigned resources are free again.')
    return redirect('control_incident', code=code)


@require_POST
@control_room_required
def control_update(request, code):
    """Save the severity / status form from the incident page."""
    incident = get_object_or_404(Incident, code=code)
    form = StatusForm(request.POST)
    if form.is_valid():
        severity = form.cleaned_data['severity']
        status = form.cleaned_data['status']
        note = form.cleaned_data['note']

        if severity != incident.severity:
            old = incident.severity
            incident.severity = severity
            incident.save()
            IncidentUpdate.objects.create(incident=incident, status=incident.status, by=request.user,
                                          note=f'Severity changed from {old} to {severity}.')
        # A new status, or just a note, both go into the timeline
        if status != incident.status or note:
            change_incident_status(incident, status, request.user, note)
        messages.success(request, f'{incident.code} updated.')
    else:
        messages.error(request, 'Could not update: please check the form.')
    return redirect('control_incident', code=code)


@require_POST
@control_room_required
def control_assign(request, code):
    """Send the chosen resource to this incident."""
    incident = get_object_or_404(Incident, code=code)
    form = AssignForm(request.POST)
    if incident.status in FINAL_STATUSES:
        messages.error(request, 'This incident is closed.')
    elif form.is_valid():
        resource = form.cleaned_data['resource']
        try:
            assign_resource(incident, resource, request.user)
            messages.success(request, f'{resource.code} assigned to {incident.code}.')
        except ValueError as error:  # it already has an active job
            messages.error(request, str(error))
    else:
        # Not Available any more: usually someone else assigned it a moment ago
        picked = ReallocateForm(request.POST)  # same field, but accepts busy resources too
        resource = picked.cleaned_data['resource'] if picked.is_valid() else None
        job = active_job_of(resource) if resource else None
        if job:
            messages.error(request, f'{resource.code} is already on {job.incident.code}. '
                                    'A resource can never have two active jobs.')
        else:
            messages.error(request, 'That resource is no longer available.')
    return redirect('control_incident', code=code)


@require_POST
@control_room_required
def control_reallocate(request, code):
    """Move a busy resource from a less serious incident to this one (the button asks to confirm first)."""
    incident = get_object_or_404(Incident, code=code)
    form = ReallocateForm(request.POST)
    if not form.is_valid():
        messages.error(request, 'Unknown resource.')
        return redirect('control_incident', code=code)
    resource = form.cleaned_data['resource']
    job = active_job_of(resource)
    if job is None:
        messages.error(request, f'{resource.code} has no job any more. Assign it normally.')
        return redirect('control_incident', code=code)
    old_incident = job.incident
    try:
        reallocate_resource(resource, old_incident, incident, request.user)
        messages.success(request, f'{resource.code} reallocated from {old_incident.code} to {incident.code}.')
    except ValueError as error:
        messages.error(request, str(error))
    return redirect('control_incident', code=code)


@control_room_required
def control_command(request):
    """S.H.I.E.L.D. Emergency Command Centre: threat level and shortages (app.js fills it every 5 s)."""
    global_categories = {'Cyclone', 'Tsunami', 'Wildfire', 'Volcanic Eruption', 'Severe Storm', 'Heatwave', 'Pandemic'}
    return render(request, 'emergency/control_command.html', {
        'global_threats': [(category, CATEGORY_ICONS[category]) for category, _ in CATEGORY_CHOICES if category in global_categories],
    })


@control_room_required
def control_resources(request):
    """List all resources with a status dropdown for each."""
    # prefix gives each row's form unique HTML ids (r1-status, r2-status, ...)
    rows = [(r, ResourceStatusForm(instance=r, prefix=f'r{r.pk}')) for r in Resource.objects.all()]
    return render(request, 'emergency/control_resources.html', {'rows': rows})


@require_POST
@control_room_required
def control_resource_status(request, pk):
    """Save one resource's new status."""
    resource = get_object_or_404(Resource, pk=pk)
    form = ResourceStatusForm(request.POST, instance=resource, prefix=f'r{pk}')
    if form.is_valid():
        form.save()
        messages.success(request, f'{resource.code} is now {resource.status}.')
    return redirect('control_resources')


# =====================  RESPONDER  =====================

@responder_required
def responder_jobs(request):
    """The logged-in responder's jobs, with a button for the next step."""
    my_jobs = Assignment.objects.filter(resource__responder=request.user)
    active_jobs = [
        # Pair each job with the one button it should show next (e.g. 'En route')
        (job, NEXT_STEP.get(job.status)) for job in my_jobs.exclude(status__in=FINISHED_JOB_STATUSES)
    ]
    return render(request, 'emergency/responder.html', {
        'active_jobs': active_jobs,
        'done_jobs': my_jobs.filter(status='Completed')[:10],  # last 10 finished jobs
        'my_resources': request.user.resources.all(),
    })


@require_POST
@responder_required
def responder_step(request, pk):
    """Responder pressed En route / Arrived / Completed on one of their jobs."""
    # Only find jobs for THIS responder's vehicles, so nobody can update someone else's job
    job = get_object_or_404(Assignment, pk=pk, resource__responder=request.user)
    new_status = request.POST.get('status')

    if new_status != NEXT_STEP.get(job.status):
        # e.g. pressing an old button twice, or the Control Room already closed the incident
        messages.error(request, 'That step is not possible now. The page has been refreshed.')
    else:
        responder_update(job, new_status, request.user)
        messages.success(request, f'{job.incident.code}: {job.resource.code} marked "{new_status}".')
    return redirect('responder_jobs')
