from rest_framework import serializers

from produits.models import Product
from .models import Review


class ProductMiniSerializer(serializers.ModelSerializer):
    class Meta:
        model = Product
        fields = ['id', 'name']


class ReviewSerializer(serializers.ModelSerializer):
    user = serializers.SerializerMethodField()
    product = ProductMiniSerializer(read_only=True)
    product_id = serializers.PrimaryKeyRelatedField(
        queryset=Product.objects.all(), source='product', write_only=True)

    class Meta:
        model = Review
        fields = ['id', 'product', 'product_id', 'user', 'rating', 'comment', 'is_approved', 'created_at']

    def get_user(self, obj):
        return {
            'id': obj.user_id,
            'nom_complet': f"{obj.user.first_name} {obj.user.last_name}".strip() or obj.user.email,
        }
