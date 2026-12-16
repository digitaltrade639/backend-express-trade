import re

from django.utils.html import escape
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from .models import (
    Brand,
    Category,
    CategoryImage,
    Product,
    ProductDocument,
    ProductImage,
    ProductSpec,
    ProductVariant,
)


class CategoryImageSerializer(serializers.ModelSerializer):
    class Meta:
        model = CategoryImage
        fields = ["id", "image", "alt", "order"]


class BannerImagesMixin(serializers.Serializer):
    """header_images and footer_images: a category's banner images, each list in its set order."""

    header_images = serializers.SerializerMethodField()
    footer_images = serializers.SerializerMethodField()

    def _images(self, obj, placement):
        images = [i for i in obj.images.all() if i.placement == placement]  # uses the prefetch
        return CategoryImageSerializer(images, many=True, context=self.context).data

    @extend_schema_field(CategoryImageSerializer(many=True))
    def get_header_images(self, obj):
        return self._images(obj, CategoryImage.Placement.HEADER)

    @extend_schema_field(CategoryImageSerializer(many=True))
    def get_footer_images(self, obj):
        return self._images(obj, CategoryImage.Placement.FOOTER)


class SubcategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ["id", "name", "slug", "image", "description"]


class SubcategoryListSerializer(BannerImagesMixin, serializers.ModelSerializer):
    """A subcategory on its own (/subcategories/), with its parent category's slug and name."""

    category = serializers.SlugRelatedField(source="parent", slug_field="slug", read_only=True)
    category_name = serializers.CharField(source="parent.name", read_only=True)

    class Meta:
        model = Category
        fields = ["id", "name", "slug", "image", "description", "category", "category_name",
                  "header_images", "footer_images"]


class CategorySerializer(BannerImagesMixin, serializers.ModelSerializer):
    children = serializers.SerializerMethodField()

    class Meta:
        model = Category
        fields = ["id", "name", "slug", "image", "description", "seo_title", "seo_description", "children",
                  "header_images", "footer_images"]

    @extend_schema_field(SubcategorySerializer(many=True))
    def get_children(self, obj):
        kids = [c for c in obj.children.all() if c.is_active]
        return SubcategorySerializer(kids, many=True, context=self.context).data


class BrandSerializer(serializers.ModelSerializer):
    class Meta:
        model = Brand
        fields = ["id", "name", "slug", "logo", "image", "description"]


class ProductImageSerializer(serializers.ModelSerializer):
    thumbnail = serializers.SerializerMethodField()

    class Meta:
        model = ProductImage
        fields = ["id", "image", "thumbnail", "alt", "is_primary"]

    @extend_schema_field(serializers.URLField(allow_null=True))
    def get_thumbnail(self, obj):
        request = self.context.get("request")
        url = (obj.thumbnail or obj.image).url
        return request.build_absolute_uri(url) if request else url


class ProductSpecSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductSpec
        fields = ["group", "key", "value"]


class ProductVariantSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductVariant
        fields = ["id", "name", "sku", "attributes"]


class ProductDocumentSerializer(serializers.ModelSerializer):
    html = serializers.CharField(source="html_content", read_only=True,
                                 help_text="The PDF as HTML (one <section> per page, images included)")

    class Meta:
        model = ProductDocument
        fields = ["id", "title", "file", "doc_type", "orientation", "html"]


SNIPPET_CONTEXT = 80  # characters kept on each side of the match


def pdf_snippet(text, term):
    """HTML-safe excerpt of ``text`` (a key-point line) around the first case-insensitive ``term`` hit, wrapped in <mark>."""
    match = re.search(re.escape(term), text, re.IGNORECASE)
    if not match:
        return None
    # Keep to the matching line: key points are one per line.
    line_start = text.rfind("\n", 0, match.start()) + 1
    line_end = text.find("\n", match.end())
    text = text[line_start:line_end if line_end != -1 else len(text)]
    match = re.search(re.escape(term), text, re.IGNORECASE)
    start, end = max(0, match.start() - SNIPPET_CONTEXT), min(len(text), match.end() + SNIPPET_CONTEXT)
    return "".join([
        "…" if start else "",
        escape(text[start:match.start()]),
        "<mark>", escape(match.group()), "</mark>",
        escape(text[match.end():end]),
        "…" if end < len(text) else "",
    ])


class ProductListSerializer(serializers.ModelSerializer):
    category = serializers.CharField(source="category.name")
    category_slug = serializers.CharField(source="category.slug")
    sub_category = serializers.CharField(source="sub_category.name", default=None)
    sub_category_slug = serializers.CharField(source="sub_category.slug", default=None)
    brand = serializers.CharField(source="brand.name", default=None)
    brand_slug = serializers.CharField(source="brand.slug", default=None)
    primary_image = serializers.SerializerMethodField()
    vertical = serializers.CharField(read_only=True, help_text='"ambiance" or "main" (derived from is_ambiance)')
    pdf_match = serializers.SerializerMethodField()
    youtubeUrl = serializers.CharField(  # noqa: N815 - the key name the frontend asked for
        source="youtube_url", read_only=True, help_text='YouTube link for the product, or "" when there is none')

    class Meta:
        model = Product
        fields = [
            "id", "name", "slug", "short_description", "category", "category_slug",
            "sub_category", "sub_category_slug", "brand", "brand_slug",
            "vertical", "is_ambiance", "is_featured", "primary_image", "pdf_match", "youtubeUrl",
        ]

    @extend_schema_field(serializers.DictField(allow_null=True))
    def get_pdf_match(self, obj):
        """With ?search=, the PDF key point that matched: {document_title, snippet}."""
        request = self.context.get("request")
        term = (request.query_params.get("search") or "").strip() if request else ""
        if not term:
            return None
        for doc in obj.documents.all():  # prefetched
            snippet = pdf_snippet(doc.key_points, term) or pdf_snippet(doc.title, term)
            if snippet:
                return {"document_title": doc.title, "snippet": snippet}
        return None

    @extend_schema_field(serializers.URLField(allow_null=True))
    def get_primary_image(self, obj):
        """Small thumbnail for listing cards; the detail endpoint has the full-size images."""
        images = list(obj.images.all())  # prefetched; ordered primary-first
        if not images:
            return None
        request = self.context.get("request")
        url = (images[0].thumbnail or images[0].image).url
        return request.build_absolute_uri(url) if request else url


class ProductDetailSerializer(ProductListSerializer):
    images = ProductImageSerializer(many=True)
    specs = ProductSpecSerializer(many=True)
    variants = ProductVariantSerializer(many=True)
    documents = ProductDocumentSerializer(many=True)
    related_products = serializers.SerializerMethodField()

    class Meta(ProductListSerializer.Meta):
        fields = ProductListSerializer.Meta.fields + [
            "description", "key_features", "seo_title", "seo_description", "youtube_url",
            "images", "specs", "variants", "documents", "related_products",
        ]

    @extend_schema_field(ProductListSerializer(many=True))
    def get_related_products(self, obj):
        same = {"sub_category": obj.sub_category_id} if obj.sub_category_id else {"category": obj.category_id}
        related = (
            Product.objects.filter(is_active=True, **same)
            .exclude(pk=obj.pk)
            .select_related("category", "sub_category", "brand")
            .prefetch_related("images")[:6]
        )
        return ProductListSerializer(related, many=True, context=self.context).data
