from rest_framework import viewsets
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.api import PublicAPIMixin

from .models import Banner, Page, SiteSetting, Testimonial
from .serializers import (
    BannerSerializer,
    PageSerializer,
    SiteSettingSerializer,
    TestimonialSerializer,
)


class BannerViewSet(PublicAPIMixin, viewsets.ReadOnlyModelViewSet):
    resource_name, resource_name_plural = "Banner", "Banners"
    queryset = Banner.objects.filter(is_active=True)
    serializer_class = BannerSerializer
    filterset_fields = ["is_ambiance"]
    pagination_class = None


class TestimonialViewSet(PublicAPIMixin, viewsets.ReadOnlyModelViewSet):
    resource_name, resource_name_plural = "Testimonial", "Testimonials"
    queryset = Testimonial.objects.filter(is_active=True)
    serializer_class = TestimonialSerializer
    pagination_class = None


class PageViewSet(PublicAPIMixin, viewsets.ReadOnlyModelViewSet):
    resource_name, resource_name_plural = "Page", "Pages"
    queryset = Page.objects.filter(is_published=True)
    serializer_class = PageSerializer
    lookup_field = "slug"
    pagination_class = None


class SiteSettingView(PublicAPIMixin, APIView):
    read_message = "Site settings retrieved."
    serializer_class = SiteSettingSerializer

    def get(self, request):
        return Response(SiteSettingSerializer(SiteSetting.load()).data)
