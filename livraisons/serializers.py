from rest_framework import serializers

from commandes.models import Order
from .models import Delivery


class DeliverySerializer(serializers.ModelSerializer):
    order_id = serializers.PrimaryKeyRelatedField(
        queryset=Order.objects.all(), source='order', write_only=True)

    class Meta:
        model = Delivery
        fields = [
            'id', 'order', 'order_id', 'mode', 'status', 'cost',
            'estimated_date', 'shipped_at', 'delivered_at',
        ]
        read_only_fields = ['order', 'shipped_at', 'delivered_at']
