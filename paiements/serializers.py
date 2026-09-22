from rest_framework import serializers

from commandes.models import Order
from .models import Payment


class PaymentSerializer(serializers.ModelSerializer):
    order_id = serializers.PrimaryKeyRelatedField(
        queryset=Order.objects.all(), source='order', write_only=True)

    class Meta:
        model = Payment
        fields = ['id', 'order', 'order_id', 'amount', 'method', 'status', 'paid_at', 'created_at']
        read_only_fields = ['order', 'paid_at']
