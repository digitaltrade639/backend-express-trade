from rest_framework import serializers

from .models import Category, Product, ProductDocument, ProductImage, ProductSpec, ProductVariant


class SubcategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ["id", "name", "slug", "image", "description"]


class CategorySerializer(serializers.ModelSerializer):
    children = serializers.SerializerMethodField()

    class Meta:
        model = Category
        fields = ["id", "name", "slug", "image", "description", "seo_title", "seo_description", "children"]

    def get_children(self, obj):
        kids = [c for c in obj.children.all() if c.is_active]
        return SubcategorySerializer(kids, many=True, context=self.context).data


class ProductImageSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductImage
        fields = ["id", "image", "alt", "is_primary"]


class ProductSpecSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductSpec
        fields = ["group", "key", "value"]


class ProductVariantSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductVariant
        fields = ["id", "name", "sku", "attributes"]


class ProductDocumentSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductDocument
        fields = ["id", "title", "file", "doc_type"]


class ProductListSerializer(serializers.ModelSerializer):
    category = serializers.CharField(source="category.name")
    category_slug = serializers.CharField(source="category.slug")
    primary_image = serializers.SerializerMethodField()

    class Meta:
        model = Product
        fields = [
            "id", "name", "slug", "short_description", "category", "category_slug",
            "vertical", "is_featured", "primary_image",
        ]

    def get_primary_image(self, obj):
        images = list(obj.images.all())  # prefetched; ordered primary-first
        if not images:
            return None
        request = self.context.get("request")
        url = images[0].image.url
        return request.build_absolute_uri(url) if request else url


class ProductDetailSerializer(ProductListSerializer):
    images = ProductImageSerializer(many=True)
    specs = ProductSpecSerializer(many=True)
    variants = ProductVariantSerializer(many=True)
    documents = ProductDocumentSerializer(many=True)
    related_products = serializers.SerializerMethodField()

    class Meta(ProductListSerializer.Meta):
        fields = ProductListSerializer.Meta.fields + [
            "description", "key_features", "seo_title", "seo_description",
            "images", "specs", "variants", "documents", "related_products",
        ]

    def get_related_products(self, obj):
        related = (
            Product.objects.filter(is_published=True, category=obj.category)
            .exclude(pk=obj.pk)
            .select_related("category")
            .prefetch_related("images")[:6]
        )
        return ProductListSerializer(related, many=True, context=self.context).data
