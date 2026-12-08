from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from .models import Banner, Page, SiteSetting, Testimonial


class BannerSerializer(serializers.ModelSerializer):
    class Meta:
        model = Banner
        fields = ["id", "title", "subtitle", "image_desktop", "image_mobile", "alt",
                  "button_label", "link_url", "is_ambiance"]


class TestimonialSerializer(serializers.ModelSerializer):
    class Meta:
        model = Testimonial
        fields = ["id", "author", "company", "designation", "text"]


class PageSerializer(serializers.ModelSerializer):
    class Meta:
        model = Page
        fields = ["slug", "title", "subtitle", "hero_image", "body", "redirect_url",
                  "seo_title", "seo_description"]


class SiteSettingSerializer(serializers.ModelSerializer):
    whatsapp_url = serializers.SerializerMethodField()
    mailto_url = serializers.SerializerMethodField()

    class Meta:
        model = SiteSetting
        fields = ["whatsapp_number", "whatsapp_url", "contact_email", "mailto_url",
                  "contact_phone", "address", "ambiance_url", "ga4_measurement_id"]

    @extend_schema_field(serializers.CharField())
    def get_whatsapp_url(self, obj):
        if not obj.whatsapp_number:
            return ""
        from urllib.parse import quote

        number = obj.whatsapp_number.lstrip("+")
        text = f"?text={quote(obj.whatsapp_message)}" if obj.whatsapp_message else ""
        return f"https://wa.me/{number}{text}"

    @extend_schema_field(serializers.CharField())
    def get_mailto_url(self, obj):
        return f"mailto:{obj.contact_email}" if obj.contact_email else ""
