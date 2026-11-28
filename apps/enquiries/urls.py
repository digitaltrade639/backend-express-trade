from django.urls import path, re_path

from .views import (
    ContactEnquiryView,
    InstantMeetingView,
    MeetingStatusView,
    ProductEnquiryView,
    ScheduledMeetingView,
)

urlpatterns = [
    path("enquiries/product/", ProductEnquiryView.as_view()),
    path("enquiries/contact/", ContactEnquiryView.as_view()),
    path("meetings/scheduled/", ScheduledMeetingView.as_view()),
    path("meetings/instant/", InstantMeetingView.as_view()),
    # Any segment is routed here; the view rejects wrong-shaped tokens before touching the database,
    # so every kind of unknown token gets the same JSON 404.
    re_path(r"^meetings/(?P<token>[^/]+)/status/$", MeetingStatusView.as_view(), name="meeting-status"),
]
