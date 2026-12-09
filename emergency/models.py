"""Database tables for ResQ. Each class below becomes one table in SQLite."""
from django.contrib.auth.models import User
from django.db import models

# ---------- Fixed choice lists (stored value, label shown to people) ----------

CATEGORY_CHOICES = [
    ('Fire', 'Fire'),
    ('Flood', 'Flood'),
    ('Earthquake', 'Earthquake'),
    ('Road Accident', 'Road Accident'),
    ('Building Collapse', 'Building Collapse'),
    ('Landslide', 'Landslide'),
    ('Medical', 'Medical'),
    ('Gas Leak/Industrial', 'Gas Leak/Industrial'),
    ('Cyclone', 'Cyclone'),
    ('Tsunami', 'Tsunami'),
    ('Wildfire', 'Wildfire'),
    ('Volcanic Eruption', 'Volcanic Eruption'),
    ('Severe Storm', 'Severe Storm'),
    ('Heatwave', 'Heatwave'),
    ('Pandemic', 'Pandemic'),
    ('Other', 'Other'),
]

SEVERITY_CHOICES = [
    ('Low', 'Low'),
    ('Medium', 'Medium'),
    ('High', 'High'),
    ('Critical', 'Critical'),
]

INCIDENT_STATUS_CHOICES = [
    ('Reported', 'Reported'),
    ('Verified', 'Verified'),
    # Its team was moved to a more critical emergency; it is waiting for a new one
    ('Verified – awaiting resource', 'Verified – awaiting resource'),
    ('Resource Assigned', 'Resource Assigned'),
    ('En route', 'En route'),
    ('Arrived', 'Arrived'),
    ('Resolved', 'Resolved'),
    ('False alarm', 'False alarm'),
]

RESOURCE_KIND_CHOICES = [
    ('Ambulance', 'Ambulance'),
    ('Fire Truck', 'Fire Truck'),
    ('Rescue Team', 'Rescue Team'),
    ('Police', 'Police'),
    ('Boat Team', 'Boat Team'),
]

RESOURCE_STATUS_CHOICES = [
    ('Available', 'Available'),
    ('Assigned', 'Assigned'),
    ('En route', 'En route'),
    ('Busy', 'Busy'),
    ('Offline', 'Offline'),
]

ASSIGNMENT_STATUS_CHOICES = [
    ('Assigned', 'Assigned'),
    ('En route', 'En route'),
    ('Arrived', 'Arrived'),
    ('Completed', 'Completed'),
    ('Reallocated', 'Reallocated'),  # this job was stopped: the resource went to a more critical incident
]


class Incident(models.Model):
    """One emergency reported by a citizen."""

    # null=True lets the code stay empty for a moment until save() fills it in
    code = models.CharField(max_length=20, unique=True, null=True, blank=True, editable=False)
    category = models.CharField(max_length=30, choices=CATEGORY_CHOICES)
    description = models.TextField()
    severity = models.CharField(max_length=10, choices=SEVERITY_CHOICES, default='Medium')
    latitude = models.FloatField()
    longitude = models.FloatField()
    location_text = models.CharField(max_length=200, help_text='Area or landmark, e.g. "Near Kothrud Depot"')
    people_affected = models.PositiveIntegerField(null=True, blank=True)
    photo = models.ImageField(upload_to='incident_photos/', null=True, blank=True)
    # Private: only the Control Room may see these two fields
    reporter_name = models.CharField(max_length=100, blank=True)
    reporter_phone = models.CharField(max_length=20, blank=True)
    status = models.CharField(max_length=30, choices=INCIDENT_STATUS_CHOICES, default='Reported')
    is_verified = models.BooleanField(default=False)
    # If this report looks like a repeat of an earlier one, point to that one (never delete it)
    duplicate_of = models.ForeignKey('self', null=True, blank=True, on_delete=models.SET_NULL,
                                     related_name='duplicates')
    # What the AI Hazard Analyzer said about the citizen's photo (empty if no photo was analysed)
    ai_category = models.CharField(max_length=30, blank=True)
    ai_confidence = models.PositiveSmallIntegerField(null=True, blank=True)  # 0–100 (%)
    ai_summary = models.CharField(max_length=300, blank=True)
    # True when the citizen pressed "Wrong hazard", plus their one-line explanation
    citizen_disagreed = models.BooleanField(default=False)
    citizen_note = models.CharField(max_length=140, blank=True)
    # A small JPEG of the photo, stored as text ("data:image/jpeg;base64,..."),
    # because the live site (Vercel) cannot keep uploaded files
    photo_preview = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)  # set once, when created
    updated_at = models.DateTimeField(auto_now=True)      # set every time it is saved

    class Meta:
        ordering = ['-created_at']  # newest first

    def save(self, *args, **kwargs):
        """Save the incident and give it a code like INC-0001 the first time."""
        super().save(*args, **kwargs)  # first save gives us an id (1, 2, 3...)
        if not self.code:
            self.code = f'INC-{self.pk:04d}'  # 7 -> "INC-0007"
            super().save(update_fields=['code'])

    def __str__(self):
        return f'{self.code} – {self.category} at {self.location_text}'


class Resource(models.Model):
    """One emergency vehicle or team, e.g. an ambulance."""

    code = models.CharField(max_length=20, unique=True, help_text='e.g. AMB-01')
    kind = models.CharField(max_length=20, choices=RESOURCE_KIND_CHOICES)
    station_name = models.CharField(max_length=100)
    latitude = models.FloatField()
    longitude = models.FloatField()
    status = models.CharField(max_length=20, choices=RESOURCE_STATUS_CHOICES, default='Available')
    phone = models.CharField(max_length=20, blank=True)
    # The responder (user account) who crews this vehicle/team. Empty = nobody linked yet.
    responder = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='resources')

    class Meta:
        ordering = ['code']

    def __str__(self):
        return f'{self.code} ({self.kind})'


class Assignment(models.Model):
    """Links one resource to one incident (who was sent where)."""

    incident = models.ForeignKey(Incident, on_delete=models.CASCADE, related_name='assignments')
    resource = models.ForeignKey(Resource, on_delete=models.CASCADE, related_name='assignments')
    assigned_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL)
    status = models.CharField(max_length=20, choices=ASSIGNMENT_STATUS_CHOICES, default='Assigned')
    assigned_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-assigned_at']

    def __str__(self):
        return f'{self.resource.code} → {self.incident.code}'


class IncidentUpdate(models.Model):
    """One row in an incident's timeline (every status change adds one)."""

    incident = models.ForeignKey(Incident, on_delete=models.CASCADE, related_name='updates')
    status = models.CharField(max_length=30, choices=INCIDENT_STATUS_CHOICES)
    note = models.TextField(blank=True)
    by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL)  # empty = citizen/system
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']  # oldest first, like a timeline

    def __str__(self):
        return f'{self.incident.code}: {self.status}'


class Shelter(models.Model):
    """A safe place people can go to (school, hall, stadium)."""

    name = models.CharField(max_length=100)
    address = models.CharField(max_length=200)
    latitude = models.FloatField()
    longitude = models.FloatField()
    capacity = models.PositiveIntegerField()
    current_occupancy = models.PositiveIntegerField(default=0)
    facilities = models.CharField(max_length=200, help_text='e.g. Water, Food, First aid')
    contact = models.CharField(max_length=20)
    is_open = models.BooleanField(default=True)
    suitable_for = models.CharField(max_length=200, help_text='Comma list of categories, e.g. "Flood,Fire"')

    class Meta:
        ordering = ['name']

    def suitable_categories(self):
        """Turn "Flood,Fire" into ['Flood', 'Fire']."""
        return [c.strip() for c in self.suitable_for.split(',')]

    def occupancy_percent(self):
        """How full the shelter is, 0–100, for the capacity bar."""
        if self.capacity == 0:
            return 100
        return min(100, round(self.current_occupancy / self.capacity * 100))

    def __str__(self):
        return self.name


class SafetyGuide(models.Model):
    """What to do before, during and after one type of disaster."""

    category = models.CharField(max_length=30, choices=CATEGORY_CHOICES, unique=True)
    # Each of these holds one tip per line
    before = models.TextField()
    during = models.TextField()
    after = models.TextField()

    def sections(self):
        """Return [('Before', [tip, tip]), ('During', [...]), ('After', [...])] for the templates."""
        return [
            # splitlines() cuts the text at each new line; "if tip.strip()" skips empty lines
            (title, [tip for tip in text.splitlines() if tip.strip()])
            for title, text in [('Before', self.before), ('During', self.during), ('After', self.after)]
        ]

    def __str__(self):
        return f'Safety guide: {self.category}'


class EmergencyContact(models.Model):
    """A phone number people can call, e.g. 112."""

    name = models.CharField(max_length=100)
    number = models.CharField(max_length=20)
    description = models.CharField(max_length=200, blank=True)

    def __str__(self):
        return f'{self.name} ({self.number})'
