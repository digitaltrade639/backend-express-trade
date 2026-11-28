from django.urls import path

from .views import visitor_types

urlpatterns = [path("visitor-types/", visitor_types)]
