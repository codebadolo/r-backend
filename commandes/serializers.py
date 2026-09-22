from rest_framework import serializers

from produits.models import Product
from utilisateurs.models import Adresse
from utilisateurs.serializers import AdresseSerializer
from .models import Order, OrderItem


class ProductMiniSerializer(serializers.ModelSerializer):
    class Meta:
        model = Product
        fields = ['id', 'name', 'price']


class OrderItemSerializer(serializers.ModelSerializer):
    product = ProductMiniSerializer(read_only=True)
    product_id = serializers.PrimaryKeyRelatedField(
        queryset=Product.objects.all(), source='product', write_only=True)

    class Meta:
        model = OrderItem
        fields = ['id', 'order', 'product', 'product_id', 'quantity', 'unit_price_ht']
        read_only_fields = ['unit_price_ht']


class OrderSerializer(serializers.ModelSerializer):
    user = serializers.SerializerMethodField()
    items = OrderItemSerializer(many=True, read_only=True)
    billing_address = AdresseSerializer(read_only=True)
    billing_address_id = serializers.PrimaryKeyRelatedField(
        queryset=Adresse.objects.all(), source='billing_address', write_only=True)
    shipping_address = AdresseSerializer(read_only=True)
    shipping_address_id = serializers.PrimaryKeyRelatedField(
        queryset=Adresse.objects.all(), source='shipping_address', write_only=True,
        required=False, allow_null=True)
    total_ht = serializers.SerializerMethodField()

    class Meta:
        model = Order
        fields = [
            'id', 'user', 'status',
            'billing_address', 'billing_address_id',
            'shipping_address', 'shipping_address_id',
            'items', 'total_ht', 'created_at', 'updated_at',
        ]

    def get_user(self, obj):
        return {
            'id': obj.user_id,
            'email': obj.user.email,
            'nom_complet': f"{obj.user.first_name} {obj.user.last_name}".strip(),
        }

    def get_total_ht(self, obj):
        return sum((item.quantity * item.unit_price_ht for item in obj.items.all()), start=0)
