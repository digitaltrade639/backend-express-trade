from django.urls import path

from .views import VisitorTypesView

urlpatterns = [path("visitor-types/", VisitorTypesView.as_view())]
