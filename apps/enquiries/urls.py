from django.urls import path

from .views import ContactEnquiryView, ProductEnquiryView

urlpatterns = [
    path("enquiries/product/", ProductEnquiryView.as_view()),
    path("enquiries/contact/", ContactEnquiryView.as_view()),
]
