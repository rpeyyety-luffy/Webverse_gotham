"""Forms check what people type before anything is saved."""
import re

from django import forms

from .models import INCIDENT_STATUS_CHOICES, SEVERITY_CHOICES, Incident, Resource

# Every input box gets the "input" style, defined once in base.html
INPUT_CLASSES = 'input'

# Category, AI and photo inputs are drawn by hand in home.html, so they don't get INPUT_CLASSES
CUSTOM_DRAWN = ['category', 'ai_verdict', 'citizen_note', 'photo_preview']

# The small photo preview made by the browser. Anything else is ignored (never stored).
PREVIEW_PREFIX = 'data:image/jpeg;base64,'
MAX_PREVIEW_LENGTH = 200_000  # about 150 KB of image


class ReportForm(forms.ModelForm):
    """The citizen's emergency report. Only the type and location are required."""

    # Empty choice first: if left empty, the server picks a severity with auto_severity()
    severity = forms.ChoiceField(choices=[('', 'Auto-detect')] + SEVERITY_CHOICES, required=False)
    # What the citizen said about the AI's suggestion: '' (no AI), 'agree' or 'disagree'
    ai_verdict = forms.ChoiceField(choices=[('', ''), ('agree', 'agree'), ('disagree', 'disagree')],
                                   required=False, widget=forms.HiddenInput())

    class Meta:
        model = Incident
        fields = ['category', 'description', 'severity', 'location_text', 'latitude', 'longitude',
                  'people_affected', 'reporter_name', 'reporter_phone', 'citizen_note', 'photo_preview']
        widgets = {
            'category': forms.RadioSelect(),
            'description': forms.Textarea(attrs={'rows': 3, 'placeholder': 'e.g. "Fire in a shop, people trapped upstairs"'}),
            # Hidden: filled in by the map pin / "Use my location" button
            'latitude': forms.HiddenInput(),
            'longitude': forms.HiddenInput(),
            'photo_preview': forms.HiddenInput(),
        }
        labels = {
            'location_text': 'Area or landmark',
            'people_affected': 'People affected',
            'reporter_name': 'Your name',
            'reporter_phone': 'Your phone',
        }
        error_messages = {
            'category': {'required': 'Please choose the type of emergency.'},
            'latitude': {'required': 'Please set the location: tap "Use my location" or tap the map.'},
            'longitude': {'required': 'Please set the location: tap "Use my location" or tap the map.'},
        }

    def __init__(self, *args, **kwargs):
        """Make description optional and add the same look to every normal input."""
        super().__init__(*args, **kwargs)
        self.fields['description'].required = False  # never block a report for a missing description
        for name, field in self.fields.items():
            if name not in CUSTOM_DRAWN and not isinstance(field.widget, forms.HiddenInput):
                field.widget.attrs['class'] = INPUT_CLASSES

    def clean_photo_preview(self):
        """Keep the preview only if it really is a small JPEG made by our page; otherwise drop it."""
        preview = self.cleaned_data.get('photo_preview', '')
        image_text = preview[len(PREVIEW_PREFIX):]
        if (preview.startswith(PREVIEW_PREFIX) and len(preview) <= MAX_PREVIEW_LENGTH
                and re.fullmatch(r'[A-Za-z0-9+/]+=*', image_text)):  # only base64 letters allowed
            return preview
        return ''  # a bad preview is silently dropped: the report still goes through


class StatusForm(forms.Form):
    """Control Room form to change an incident's severity and status, with an optional note."""

    severity = forms.ChoiceField(choices=SEVERITY_CHOICES)
    status = forms.ChoiceField(choices=INCIDENT_STATUS_CHOICES)
    note = forms.CharField(required=False, widget=forms.TextInput(attrs={'placeholder': 'Optional note for the timeline'}))

    def __init__(self, *args, **kwargs):
        """Add the Tailwind look to every input."""
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs['class'] = INPUT_CLASSES


class AssignForm(forms.Form):
    """Picks which resource to send. Only Available resources are accepted."""

    resource = forms.ModelChoiceField(queryset=Resource.objects.filter(status='Available'))


class ReallocateForm(forms.Form):
    """Picks a resource that may be busy (for reallocation, and for clear error messages)."""

    resource = forms.ModelChoiceField(queryset=Resource.objects.all())


class ResourceStatusForm(forms.ModelForm):
    """Control Room form to change one resource's status."""

    class Meta:
        model = Resource
        fields = ['status']
        widgets = {'status': forms.Select(attrs={'class': INPUT_CLASSES})}
