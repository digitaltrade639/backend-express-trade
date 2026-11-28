from django.urls import path

from .views import ConfirmView, SubscribeView, UnsubscribeView

urlpatterns = [
    path("newsletter/subscribe/", SubscribeView.as_view()),
    path("newsletter/confirm/<str:token>/", ConfirmView.as_view()),
    path("newsletter/unsubscribe/<str:token>/", UnsubscribeView.as_view()),
]
