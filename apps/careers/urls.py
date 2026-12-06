from django.urls import path
from rest_framework.routers import DefaultRouter

from .views import CareerApplyView, JobOpeningViewSet

router = DefaultRouter()
router.register("careers/jobs", JobOpeningViewSet, basename="job-opening")

urlpatterns = [path("careers/apply/", CareerApplyView.as_view())] + router.urls
