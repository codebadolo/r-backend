from django.db import transaction
from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from produits.models import Stock
from promotions.services import compute_unit_price
from .models import Order, OrderItem
from .serializers import OrderSerializer, OrderItemSerializer


class OrderViewSet(viewsets.ModelViewSet):
    serializer_class = OrderSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        queryset = Order.objects.select_related(
            'user', 'billing_address', 'shipping_address'
        ).prefetch_related('items__product')
        if self.request.user.is_staff:
            return queryset
        return queryset.filter(user=self.request.user)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)

    @action(detail=True, methods=['post'], url_path='update-status')
    def update_status(self, request, pk=None):
        order = self.get_object()
        new_status = request.data.get('status')
        valid_statuses = dict(Order.STATUS_CHOICES)
        if new_status not in valid_statuses:
            return Response({'detail': 'Statut invalide.'}, status=status.HTTP_400_BAD_REQUEST)

        if new_status == 'confirmed' and order.status != 'confirmed':
            try:
                self._deduct_stock(order)
            except ValueError as exc:
                return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        order.status = new_status
        order.save(update_fields=['status', 'updated_at'])
        return Response(self.get_serializer(order).data)

    def _deduct_stock(self, order):
        with transaction.atomic():
            for item in order.items.select_related('product'):
                stock = Stock.objects.select_for_update().filter(product=item.product).first()
                if not stock or stock.units < item.quantity:
                    raise ValueError(
                        f"Stock insuffisant pour {item.product.name} "
                        f"(demandé {item.quantity}, disponible {stock.units if stock else 0})."
                    )
                stock.units -= item.quantity
                stock.units_sold += item.quantity
                stock.save(update_fields=['units', 'units_sold'])


class OrderItemViewSet(viewsets.ModelViewSet):
    serializer_class = OrderItemSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        queryset = OrderItem.objects.select_related('product', 'order')
        if self.request.user.is_staff:
            return queryset
        return queryset.filter(order__user=self.request.user)

    def perform_create(self, serializer):
        order = serializer.validated_data['order']
        product = serializer.validated_data['product']
        quantity = serializer.validated_data.get('quantity', 1)
        if not self.request.user.is_staff and order.user_id != self.request.user.id:
            raise PermissionDenied("Cette commande ne vous appartient pas.")
        client_type = order.billing_address.type_client if order.billing_address_id else ''
        unit_price_ht = compute_unit_price(product, quantity, client_type)
        serializer.save(unit_price_ht=unit_price_ht)
