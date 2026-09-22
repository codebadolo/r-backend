from rest_framework import serializers

from produits.models import Category, Product
from .models import Promotion


class CategoryMiniSerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ['id', 'name']


class ProductMiniSerializer(serializers.ModelSerializer):
    class Meta:
        model = Product
        fields = ['id', 'name']


class PromotionSerializer(serializers.ModelSerializer):
    category = CategoryMiniSerializer(read_only=True)
    category_id = serializers.PrimaryKeyRelatedField(
        queryset=Category.objects.all(), source='category', write_only=True, required=False, allow_null=True)
    product = ProductMiniSerializer(read_only=True)
    product_id = serializers.PrimaryKeyRelatedField(
        queryset=Product.objects.all(), source='product', write_only=True, required=False, allow_null=True)

    class Meta:
        model = Promotion
        fields = [
            'id', 'name', 'discount_percent',
            'category', 'category_id', 'product', 'product_id',
            'min_quantity', 'client_type', 'start_date', 'end_date',
            'is_active', 'created_at',
        ]
