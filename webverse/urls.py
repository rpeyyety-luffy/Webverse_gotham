"""Main URL list for the WEBVERSE project."""
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', include('emergency.urls')),  # all our pages
]

# While developing, let Django serve uploaded photos from the media/ folder
urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
