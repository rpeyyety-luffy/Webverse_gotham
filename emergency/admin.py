"""Shows our tables in the Django admin at /admin/ with useful columns and filters."""
from django.contrib import admin

from .models import (Assignment, EmergencyContact, Incident, IncidentUpdate,
                     Resource, SafetyGuide, Shelter)


class IncidentUpdateInline(admin.TabularInline):
    """Shows an incident's timeline rows inside the incident's admin page."""
    model = IncidentUpdate
    extra = 0


@admin.register(Incident)
class IncidentAdmin(admin.ModelAdmin):
    list_display = ('code', 'category', 'severity', 'status', 'is_verified', 'location_text', 'created_at')
    list_filter = ('category', 'severity', 'status', 'is_verified', 'citizen_disagreed')
    search_fields = ('code', 'location_text', 'description')
    readonly_fields = ('code', 'created_at', 'updated_at')
    inlines = [IncidentUpdateInline]


@admin.register(Resource)
class ResourceAdmin(admin.ModelAdmin):
    list_display = ('code', 'kind', 'station_name', 'status', 'responder', 'phone')
    list_filter = ('kind', 'status')
    search_fields = ('code', 'station_name')


@admin.register(Assignment)
class AssignmentAdmin(admin.ModelAdmin):
    list_display = ('incident', 'resource', 'status', 'assigned_by', 'assigned_at', 'completed_at')
    list_filter = ('status',)


@admin.register(IncidentUpdate)
class IncidentUpdateAdmin(admin.ModelAdmin):
    list_display = ('incident', 'status', 'by', 'created_at')
    list_filter = ('status',)


@admin.register(Shelter)
class ShelterAdmin(admin.ModelAdmin):
    list_display = ('name', 'address', 'capacity', 'current_occupancy', 'is_open')
    list_filter = ('is_open',)
    search_fields = ('name', 'address')


@admin.register(SafetyGuide)
class SafetyGuideAdmin(admin.ModelAdmin):
    list_display = ('category',)


@admin.register(EmergencyContact)
class EmergencyContactAdmin(admin.ModelAdmin):
    list_display = ('name', 'number', 'description')
