from django.urls import path

from .views import (
    ContactEnquiryView,
    InstantMeetingView,
    ProductEnquiryView,
    ScheduledMeetingView,
)

urlpatterns = [
    path("enquiries/product/", ProductEnquiryView.as_view()),
    path("enquiries/contact/", ContactEnquiryView.as_view()),
    path("meetings/scheduled/", ScheduledMeetingView.as_view()),
    path("meetings/instant/", InstantMeetingView.as_view()),
]
