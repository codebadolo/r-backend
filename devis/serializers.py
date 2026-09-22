from rest_framework import serializers

from produits.models import Product
from .models import Quote, QuoteItem


class ProductMiniSerializer(serializers.ModelSerializer):
    class Meta:
        model = Product
        fields = ['id', 'name', 'price']


class QuoteItemSerializer(serializers.ModelSerializer):
    product = ProductMiniSerializer(read_only=True)
    product_id = serializers.PrimaryKeyRelatedField(
        queryset=Product.objects.all(), source='product', write_only=True)

    class Meta:
        model = QuoteItem
        fields = [
            'id', 'quote', 'product', 'product_id', 'quantity',
            'catalog_unit_price_ht', 'proposed_unit_price_ht',
        ]
        read_only_fields = ['catalog_unit_price_ht']


class QuoteSerializer(serializers.ModelSerializer):
    user = serializers.SerializerMethodField()
    items = QuoteItemSerializer(many=True, read_only=True)
    total_ht = serializers.SerializerMethodField()

    class Meta:
        model = Quote
        fields = [
            'id', 'user', 'status', 'message', 'admin_note', 'order',
            'items', 'total_ht', 'created_at', 'updated_at',
        ]
        read_only_fields = ['status', 'admin_note', 'order']

    def get_user(self, obj):
        return {
            'id': obj.user_id,
            'email': obj.user.email,
            'nom_complet': f"{obj.user.first_name} {obj.user.last_name}".strip(),
        }

    def get_total_ht(self, obj):
        total = 0
        for item in obj.items.all():
            price = item.proposed_unit_price_ht if item.proposed_unit_price_ht is not None else item.catalog_unit_price_ht
            total += item.quantity * price
        return total
