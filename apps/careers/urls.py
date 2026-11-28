from django.urls import path

from .views import CareerApplyView

urlpatterns = [path("careers/apply/", CareerApplyView.as_view())]
