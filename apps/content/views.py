from rest_framework import viewsets
from rest_framework.decorators import api_view
from rest_framework.response import Response

from .models import Banner, Page, SiteSetting, Testimonial
from .serializers import (
    BannerSerializer,
    PageSerializer,
    SiteSettingSerializer,
    TestimonialSerializer,
)


class BannerViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Banner.objects.filter(is_active=True)
    serializer_class = BannerSerializer
    pagination_class = None


class TestimonialViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Testimonial.objects.filter(is_active=True)
    serializer_class = TestimonialSerializer
    pagination_class = None


class PageViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Page.objects.filter(is_published=True)
    serializer_class = PageSerializer
    lookup_field = "slug"
    pagination_class = None


@api_view(["GET"])
def site_settings(request):
    return Response(SiteSettingSerializer(SiteSetting.load()).data)
