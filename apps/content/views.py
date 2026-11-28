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
    queryset = Banner.objects.filter(is_active=True)
    serializer_class = BannerSerializer
    pagination_class = None


class TestimonialViewSet(PublicAPIMixin, viewsets.ReadOnlyModelViewSet):
    queryset = Testimonial.objects.filter(is_active=True)
    serializer_class = TestimonialSerializer
    pagination_class = None


class PageViewSet(PublicAPIMixin, viewsets.ReadOnlyModelViewSet):
    queryset = Page.objects.filter(is_published=True)
    serializer_class = PageSerializer
    lookup_field = "slug"
    pagination_class = None


class SiteSettingView(PublicAPIMixin, APIView):
    serializer_class = SiteSettingSerializer

    def get(self, request):
        return Response(SiteSettingSerializer(SiteSetting.load()).data)
