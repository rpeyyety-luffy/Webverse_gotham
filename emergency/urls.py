"""Web addresses for the emergency app."""
from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

urlpatterns = [
    # Citizen pages (no login)
    path('', views.home, name='home'),
    path('report/', views.report, name='report'),
    path('report/<str:code>/done/', views.report_done, name='report_done'),
    path('track/', views.track, name='track'),
    path('track/<str:code>/', views.track, name='track_code'),
    path('api/severity/', views.severity_api, name='severity_api'),
    path('api/analyze/', views.analyze_api, name='analyze_api'),
    path('shelters/', views.shelters, name='shelters'),
    path('safety/', views.safety_index, name='safety'),
    path('safety/<slug:slug>/', views.safety_detail, name='safety_detail'),
    path('alerts/', views.alerts, name='alerts'),

    # Login / logout use Django's ready-made views with our own template
    path('login/', auth_views.LoginView.as_view(template_name='emergency/login.html'), name='login'),
    path('logout/', auth_views.LogoutView.as_view(), name='logout'),
    path('after-login/', views.after_login, name='after_login'),

    # Control Room pages (login + control_room group)
    path('control/', views.control_dashboard, name='control_dashboard'),
    path('api/live/', views.api_live, name='api_live'),
    path('control/incident/<str:code>/', views.control_incident, name='control_incident'),
    path('control/incident/<str:code>/verify/', views.control_verify, name='control_verify'),
    path('control/incident/<str:code>/false-alarm/', views.control_false_alarm, name='control_false_alarm'),
    path('control/incident/<str:code>/update/', views.control_update, name='control_update'),
    path('control/incident/<str:code>/assign/', views.control_assign, name='control_assign'),
    path('control/incident/<str:code>/reallocate/', views.control_reallocate, name='control_reallocate'),
    path('control/command/', views.control_command, name='control_command'),
    path('control/resources/', views.control_resources, name='control_resources'),
    path('control/resources/<int:pk>/status/', views.control_resource_status, name='control_resource_status'),

    # Responder pages (login + responder group)
    path('responder/', views.responder_jobs, name='responder_jobs'),
    path('responder/job/<int:pk>/step/', views.responder_step, name='responder_step'),
]
