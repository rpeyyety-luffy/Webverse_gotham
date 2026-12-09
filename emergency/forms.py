"""Forms check what people type before anything is saved."""
from django import forms
from django.conf import settings

from .models import INCIDENT_STATUS_CHOICES, SEVERITY_CHOICES, Incident, Resource

# Tailwind classes shared by every input box
INPUT_CLASSES = 'w-full rounded-lg bg-slate-900 border border-slate-700 px-3 py-2 text-slate-100'


class ReportForm(forms.ModelForm):
    """The citizen's emergency report. Only category, description and location are required."""

    # Empty choice first: if left empty, the server picks a severity with auto_severity()
    severity = forms.ChoiceField(choices=[('', 'Auto-detect')] + SEVERITY_CHOICES, required=False)

    class Meta:
        model = Incident
        fields = ['category', 'description', 'severity', 'location_text', 'latitude', 'longitude',
                  'people_affected', 'photo', 'reporter_name', 'reporter_phone']
        widgets = {
            'description': forms.Textarea(attrs={'rows': 3, 'placeholder': 'What is happening? e.g. "Fire in a shop, people trapped"'}),
            # Hidden: filled in by the map pin / "Use my location" button
            'latitude': forms.HiddenInput(),
            'longitude': forms.HiddenInput(),
        }
        labels = {
            'location_text': 'Location (area or landmark)',
            'people_affected': 'People affected (optional)',
            'photo': 'Photo (optional)',
            'reporter_name': 'Your name (optional, private)',
            'reporter_phone': 'Your phone (optional, private)',
        }
        error_messages = {
            'latitude': {'required': 'Please set your location: tap "Use my location" or tap the map.'},
            'longitude': {'required': 'Please set your location: tap "Use my location" or tap the map.'},
        }

    def __init__(self, *args, **kwargs):
        """Add the same Tailwind look to every visible input."""
        super().__init__(*args, **kwargs)
        if not settings.ALLOW_PHOTO_UPLOADS:
            del self.fields['photo']  # live site: no disk to keep photos, so no photo field
        for field in self.fields.values():
            if not isinstance(field.widget, forms.HiddenInput):
                field.widget.attrs['class'] = INPUT_CLASSES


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


class ResourceStatusForm(forms.ModelForm):
    """Control Room form to change one resource's status."""

    class Meta:
        model = Resource
        fields = ['status']
        widgets = {'status': forms.Select(attrs={'class': INPUT_CLASSES})}
