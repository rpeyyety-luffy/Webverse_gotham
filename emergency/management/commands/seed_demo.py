"""Fills the database with SIMULATED Pune demo data. Run: python manage.py seed_demo"""
import base64
import io
import os
from datetime import timedelta

from django.contrib.auth.models import Group, User
from django.core.management.base import BaseCommand
from django.utils import timezone
from PIL import Image, ImageDraw

from emergency.models import (Assignment, EmergencyContact, Incident, IncidentUpdate,
                              Resource, SafetyGuide, Shelter)
from emergency.utils import PUNE_AREAS as AREAS  # locality centres, shared with the alerts page

# (code, kind, area, status)
RESOURCES = [
    ('AMB-01', 'Ambulance', 'Kothrud', 'Available'),
    ('AMB-02', 'Ambulance', 'Shivajinagar', 'Available'),
    ('AMB-03', 'Ambulance', 'Hadapsar', 'Available'),
    ('AMB-04', 'Ambulance', 'Katraj', 'Available'),
    ('FT-01', 'Fire Truck', 'Swargate', 'Available'),
    ('FT-02', 'Fire Truck', 'Baner', 'Available'),
    ('FT-03', 'Fire Truck', 'Bibwewadi', 'Available'),
    ('RES-01', 'Rescue Team', 'Sinhagad Road', 'Available'),
    ('RES-02', 'Rescue Team', 'Shivajinagar', 'Available'),
    ('POL-01', 'Police', 'Kothrud', 'Available'),
    ('POL-02', 'Police', 'Hadapsar', 'Offline'),
    ('BOAT-01', 'Boat Team', 'Sinhagad Road', 'Available'),
]

# (name, area, street address, phone, capacity, occupancy, facilities, is_open, suitable_for)
# Addresses use real Pune roads and PIN codes but are SIMULATED. Phone numbers are fake:
# Indian landlines never start with 0000, so these can't reach a real person.
SHELTERS = [
    ('Kothrud Municipal School (SIMULATED)', 'Kothrud',
     'Plot 14, Paud Road, near Kothrud Depot, Kothrud, Pune 411038', '+91-20-0000-1101',
     300, 40, 'Water, Food, First aid, Toilets', True,
     'Flood,Fire,Earthquake,Building Collapse,Gas Leak/Industrial,Medical,Other'),
    ('Shivajinagar Community Hall (SIMULATED)', 'Shivajinagar',
     '22 Jangli Maharaj Road, near Balgandharva Rangmandir, Shivajinagar, Pune 411005', '+91-20-0000-1102',
     200, 150, 'Water, Food, Beds', True,
     'Flood,Fire,Gas Leak/Industrial,Other'),
    ('Swargate Sports Stadium (SIMULATED)', 'Swargate',
     'Shankarshet Road, opposite Swargate bus stand, Swargate, Pune 411042', '+91-20-0000-1103',
     1000, 120, 'Water, Food, Medical camp, Toilets', True,
     'Earthquake,Building Collapse,Flood,Fire,Landslide,Medical,Other'),
    ('Hadapsar Marriage Hall (SIMULATED)', 'Hadapsar',
     '8 Pune-Solapur Road, near Hadapsar Gadital, Hadapsar, Pune 411028', '+91-20-0000-1104',
     250, 0, 'Water, Toilets', True,
     'Flood,Fire,Gas Leak/Industrial,Other'),
    ('Baner High School (SIMULATED)', 'Baner',
     '31 Baner Road, near Baner-Pashan Link Road, Baner, Pune 411045', '+91-20-0000-1105',
     400, 0, 'Water, Food, First aid', False,
     'Flood,Earthquake,Landslide,Medical,Other'),
    ('Katraj Community Centre (SIMULATED)', 'Katraj',
     '5 Pune-Satara Road, near Katraj Lake, Katraj, Pune 411046', '+91-20-0000-1106',
     350, 60, 'Water, Food, First aid, Beds', True,
     'Landslide,Flood,Earthquake,Building Collapse,Medical,Other'),
]

# (category, severity, area, landmark, description, status, minutes_ago, resource_code_or_None)
INCIDENTS = [
    ('Fire', 'Critical', 'Kothrud', 'Near Kothrud Depot',
     'Fire spreading in a 3-storey shop building, people trapped on top floor.', 'En route', 25, 'FT-02'),
    ('Road Accident', 'High', 'Swargate', 'Swargate bus stand junction',
     'Bus and car collision, 4 people injured.', 'Resource Assigned', 15, 'AMB-02'),
    # Flood is Medium and the collapse High, so the fresh demo starts at threat level ELEVATED
    # (only 1 Critical incident); "python manage.py demo_shortage" then raises it to CRITICAL.
    ('Flood', 'Medium', 'Sinhagad Road', 'Near Vitthalwadi bridge',
     'Water entering ground-floor homes after heavy rain.', 'Verified', 40, None),
    ('Medical', 'Medium', 'Baner', 'Baner Road, near bus stop',
     'Elderly man fainted on the footpath, breathing.', 'Reported', 5, None),
    ('Gas Leak/Industrial', 'High', 'Hadapsar', 'Hadapsar industrial area',
     'Strong gas smell from a factory, workers evacuating.', 'Arrived', 60, 'AMB-03'),
    ('Building Collapse', 'High', 'Katraj', 'Old wada near Katraj lake',
     'Part of an old building collapsed, 2 people may be under debris.', 'Resource Assigned', 30, 'RES-01'),
    ('Landslide', 'Medium', 'Katraj', 'Katraj ghat road',
     'Small landslide blocking one lane, no injuries seen.', 'Resolved', 300, 'RES-02'),
    ('Fire', 'Low', 'Bibwewadi', 'Garbage dump behind market',
     'Smoke from burning garbage.', 'False alarm', 120, None),
]

# Two examples of the AI photo check, so the Control Room page shows it in the demo.
# landmark: (what the AI said, confidence %, AI description, citizen said wrong?, citizen's note)
AI_EXAMPLES = {
    'Near Vitthalwadi bridge': ('Flood', 88, 'Brown water covering a street up to the doorsteps of houses.', False, ''),
    'Baner Road, near bus stop': ('Road Accident', 64, 'A man lying on a footpath next to a busy road.', True,
                                  'Nobody hit him, he fainted in the heat'),
}

# The status steps an incident goes through, in order
STATUS_ORDER = ['Reported', 'Verified', 'Resource Assigned', 'En route', 'Arrived', 'Resolved']

# Which assignment status matches each incident status
ASSIGNMENT_STATUS_FOR = {
    'Resource Assigned': 'Assigned', 'En route': 'En route', 'Arrived': 'Arrived', 'Resolved': 'Completed',
}

# category: (before, during, after) – one tip per line
SAFETY_GUIDES = {
    'Fire': (
        'Keep a fire extinguisher at home.\nDo not overload electrical sockets.\nKnow your exit routes.',
        'Call 101 or 112.\nStay low under the smoke.\nDo not use lifts.\nIf clothes catch fire: stop, drop and roll.',
        'Do not go back inside until officials say it is safe.\nGet burns checked by a doctor.',
    ),
    'Flood': (
        'Keep documents in waterproof bags.\nKnow the nearest shelter on high ground.',
        'Move to higher floors or higher ground.\nDo not walk or drive through flood water.\nSwitch off electricity.',
        'Drink only boiled or bottled water.\nStay away from fallen power lines.',
    ),
    'Earthquake': (
        'Fix heavy furniture to walls.\nKeep an emergency kit ready.',
        'Drop, cover and hold on.\nStay away from windows.\nIf outside, move to an open area.',
        'Expect aftershocks.\nCheck for gas leaks.\nDo not enter damaged buildings.',
    ),
    'Road Accident': (
        'Wear a helmet and seat belt.\nKeep a first aid kit in your vehicle.',
        'Call 108 or 112.\nTurn on hazard lights.\nDo not move injured people unless there is danger.',
        'Note vehicle numbers and witnesses.\nGet a medical check-up.',
    ),
    'Building Collapse': (
        'Report large cracks in old buildings to the municipality.',
        'Get out quickly if you can.\nIf trapped, cover your mouth and tap on pipes to signal.',
        'Stay away from damaged structures.\nFollow rescue team instructions.',
    ),
    'Landslide': (
        'Avoid building near steep slopes.\nWatch for new cracks in the ground.',
        'Move away from the path of the slide.\nRun to higher, stable ground.',
        'Stay away from the slide area.\nReport broken roads and lines.',
    ),
    'Medical': (
        'Keep emergency numbers and medicines list handy.\nLearn basic CPR.',
        'Call 108 or 112.\nKeep the person still and comfortable.\nStart CPR if they are not breathing.',
        'Share medical history with the doctors.\nFollow up with a hospital visit.',
    ),
    'Gas Leak/Industrial': (
        'Know the evacuation route of your area.\nKeep windows openable.',
        'Do not switch on lights or use flames.\nCover nose and mouth with a wet cloth.\nMove upwind, away from the smell.',
        'Return only when officials say it is safe.\nSee a doctor if you feel dizzy or breathless.',
    ),
    'Cyclone': (
        'Know your local evacuation route and keep an emergency kit ready.',
        'Stay indoors away from windows. Follow official evacuation instructions and do not enter flood water.',
        'Wait for official clearance before returning. Keep away from damaged power lines.',
    ),
    'Tsunami': (
        'Learn evacuation routes to high ground and keep a go-bag ready.',
        'Move immediately to high ground after an official warning or strong coastal earthquake. Do not wait to watch the sea.',
        'Stay away from the coast until officials say it is safe; more waves may follow.',
    ),
    'Wildfire': (
        'Keep vegetation and flammable items away from buildings.',
        'Evacuate early if told to do so. Stay low from smoke and cover your nose and mouth.',
        'Do not return until officials say it is safe. Watch for hot spots and damaged lines.',
    ),
    'Volcanic Eruption': (
        'Know evacuation zones and keep masks, water, and medicines ready.',
        'Follow evacuation orders. Stay indoors during ashfall and avoid river valleys.',
        'Wear a mask when cleaning ash and avoid damaged buildings.',
    ),
    'Severe Storm': (
        'Secure loose outdoor items and keep a torch and charged phone ready.',
        'Shelter indoors away from windows. Avoid trees, power lines, and flooded roads.',
        'Check for hazards before going outside and report fallen lines.',
    ),
    'Heatwave': (
        'Drink water regularly and plan outdoor activity for cooler hours.',
        'Move to a cool place, drink water, and check on children and older people.',
        'Seek medical help for confusion, fainting, or very hot dry skin.',
    ),
    'Pandemic': (
        'Keep medicines and essential supplies available at home.',
        'Follow current public-health guidance, wash hands, and stay home when ill.',
        'Seek medical advice if symptoms worsen or breathing becomes difficult.',
    ),
    'Other': (
        'Keep an emergency kit: water, torch, medicines, documents.',
        'Stay calm and call 112.\nFollow instructions from officials.',
        'Check on neighbours, especially the elderly.',
    ),
}

CONTACTS = [
    ('National Emergency', '112', 'Single number for police, fire and ambulance'),
    ('Fire Brigade', '101', 'Fire emergencies'),
    ('Ambulance', '108', 'Medical emergencies'),
    ('Police', '100', 'Police help'),
]


class Command(BaseCommand):
    help = 'Delete old demo data and load SIMULATED Pune demo data.'

    def handle(self, *args, **options):
        """Run all the seeding steps in order."""
        self.clear_old_data()
        users = self.create_users()
        self.create_resources()
        # responder1 crews these two: FT-02 is already on a job, AMB-01 is free to assign in the demo
        Resource.objects.filter(code__in=['FT-02', 'AMB-01']).update(responder=users['responder'])
        self.create_shelters()
        self.create_incidents(users['control'])
        self.add_ai_examples()
        self.create_safety_info()
        self.stdout.write(self.style.SUCCESS('SIMULATED demo data loaded.'))

    def clear_old_data(self):
        """Delete all old demo rows so the command can be run again safely."""
        # Deleting incidents and resources also deletes their assignments and updates
        Incident.objects.all().delete()
        Resource.objects.all().delete()
        Shelter.objects.all().delete()
        SafetyGuide.objects.all().delete()
        EmergencyContact.objects.all().delete()

    def create_users(self):
        """Create the two groups and the three demo users."""
        control_group, _ = Group.objects.get_or_create(name='control_room')
        responder_group, _ = Group.objects.get_or_create(name='responder')

        admin, _ = User.objects.get_or_create(username='admin')
        admin.is_staff = True        # can open /admin/
        admin.is_superuser = True    # can do everything
        # Live site: use a secret password from DEMO_ADMIN_PASSWORD, so the public can't log in as admin
        admin.set_password(os.environ.get('DEMO_ADMIN_PASSWORD', 'admin1234'))  # stores a safe hash
        admin.save()

        control, _ = User.objects.get_or_create(username='control')
        control.set_password('demo1234')
        control.save()
        control.groups.add(control_group)

        responder, _ = User.objects.get_or_create(username='responder1')
        responder.set_password('demo1234')
        responder.save()
        responder.groups.add(responder_group)

        return {'admin': admin, 'control': control, 'responder': responder}

    def create_resources(self):
        """Create the emergency vehicles and teams."""
        for i, (code, kind, area, status) in enumerate(RESOURCES):
            lat, lon = AREAS[area]
            Resource.objects.create(
                code=code,
                kind=kind,
                station_name=f'{area} Station (SIMULATED)',
                latitude=lat + 0.004,  # small shift so markers don't sit on the area centre
                longitude=lon - 0.003,
                status=status,
                phone=f'+91-20-0000-{i + 1:04d}',  # fake number
            )

    def create_shelters(self):
        """Create the shelters."""
        for name, area, address, phone, capacity, occupancy, facilities, is_open, suitable_for in SHELTERS:
            lat, lon = AREAS[area]
            Shelter.objects.create(
                name=name,
                address=address,
                latitude=lat - 0.003,
                longitude=lon + 0.004,
                capacity=capacity,
                current_occupancy=occupancy,
                facilities=facilities,
                contact=phone,
                is_open=is_open,
                suitable_for=suitable_for,
            )

    def create_incidents(self, control_user):
        """Create sample incidents with their timeline and any assignment."""
        now = timezone.now()
        for category, severity, area, landmark, description, status, minutes_ago, resource_code in INCIDENTS:
            lat, lon = AREAS[area]
            incident = Incident.objects.create(
                category=category,
                severity=severity,
                latitude=lat,
                longitude=lon,
                location_text=f'{landmark}, {area}',
                description=f'[SIMULATED] {description}',
                status=status,
                is_verified=status not in ('Reported', 'False alarm'),
            )
            # created_at is filled automatically with "now", so move it back in time with update()
            created = now - timedelta(minutes=minutes_ago)
            Incident.objects.filter(pk=incident.pk).update(created_at=created)

            self.create_timeline(incident, status, control_user, created)

            if resource_code:
                self.create_assignment(incident, resource_code, status, control_user, created)

    def add_ai_examples(self):
        """Add the simulated AI photo check results (with a placeholder 'photo') to two incidents."""
        for landmark, (ai_category, confidence, summary, disagreed, note) in AI_EXAMPLES.items():
            incident = Incident.objects.get(location_text__startswith=landmark)
            incident.ai_category = ai_category
            incident.ai_confidence = confidence
            incident.ai_summary = f'[SIMULATED] {summary}'
            incident.citizen_disagreed = disagreed
            incident.citizen_note = note
            incident.photo_preview = placeholder_photo(f'SIMULATED PHOTO\n{incident.category}')
            incident.save()

    def create_timeline(self, incident, final_status, control_user, created):
        """Add one timeline row for each status step the incident has passed."""
        if final_status == 'False alarm':
            steps = ['Reported', 'False alarm']
        else:
            # e.g. 'En route' -> ['Reported', 'Verified', 'Resource Assigned', 'En route']
            steps = STATUS_ORDER[:STATUS_ORDER.index(final_status) + 1]

        for i, step in enumerate(steps):
            update = IncidentUpdate.objects.create(
                incident=incident,
                status=step,
                note='Report received from citizen.' if step == 'Reported' else '',
                by=None if step == 'Reported' else control_user,  # citizens have no user account
            )
            # Space the steps 2 minutes apart, starting at the time of the report
            IncidentUpdate.objects.filter(pk=update.pk).update(created_at=created + timedelta(minutes=2 * i))

    def create_assignment(self, incident, resource_code, incident_status, control_user, created):
        """Assign a resource and set its status to match the incident."""
        resource = Resource.objects.get(code=resource_code)
        assignment_status = ASSIGNMENT_STATUS_FOR[incident_status]
        Assignment.objects.create(
            incident=incident,
            resource=resource,
            assigned_by=control_user,
            status=assignment_status,
            completed_at=created + timedelta(minutes=90) if assignment_status == 'Completed' else None,
        )
        # A finished job frees the resource; otherwise it is busy with this incident
        if assignment_status == 'Completed':
            resource.status = 'Available'
        elif assignment_status == 'En route':
            resource.status = 'En route'
        elif assignment_status == 'Arrived':
            resource.status = 'Busy'  # on site, working
        else:
            resource.status = 'Assigned'
        resource.save()

    def create_safety_info(self):
        """Create the safety guides and emergency phone numbers."""
        for category, (before, during, after) in SAFETY_GUIDES.items():
            SafetyGuide.objects.create(category=category, before=before, during=during, after=after)
        for name, number, description in CONTACTS:
            EmergencyContact.objects.create(name=name, number=number, description=description)


def placeholder_photo(text):
    """Make a small grey JPEG with text on it, as a data URL (same format the report page saves)."""
    image = Image.new('RGB', (480, 300), (203, 213, 225))
    ImageDraw.Draw(image).multiline_text((24, 24), text, fill=(30, 41, 59), font_size=36)
    buffer = io.BytesIO()
    image.save(buffer, format='JPEG', quality=70)
    return 'data:image/jpeg;base64,' + base64.b64encode(buffer.getvalue()).decode('ascii')
