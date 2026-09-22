from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from commandes.models import Order, OrderItem
from utilisateurs.models import Adresse
from .models import Quote, QuoteItem
from .serializers import QuoteSerializer, QuoteItemSerializer


class QuoteViewSet(viewsets.ModelViewSet):
    serializer_class = QuoteSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        queryset = Quote.objects.select_related('user', 'order').prefetch_related('items__product')
        if self.request.user.is_staff:
            return queryset
        return queryset.filter(user=self.request.user)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)

    @action(detail=True, methods=['post'], url_path='respond')
    def respond(self, request, pk=None):
        if not request.user.is_staff:
            raise PermissionDenied("Réservé au staff.")
        quote = self.get_object()

        items_data = request.data.get('items', [])
        items_by_id = {item.id: item for item in quote.items.all()}
        for entry in items_data:
            item = items_by_id.get(entry.get('id'))
            if item is None:
                continue
            item.proposed_unit_price_ht = entry.get('proposed_unit_price_ht')
            item.save(update_fields=['proposed_unit_price_ht'])

        quote.admin_note = request.data.get('admin_note', quote.admin_note)
        quote.status = 'answered'
        quote.save(update_fields=['admin_note', 'status', 'updated_at'])
        return Response(self.get_serializer(quote).data)

    @action(detail=True, methods=['post'], url_path='accept')
    def accept(self, request, pk=None):
        quote = self.get_object()
        if not request.user.is_staff and quote.user_id != request.user.id:
            raise PermissionDenied("Ce devis ne vous appartient pas.")
        if quote.status != 'answered':
            return Response(
                {'detail': 'Seul un devis répondu peut être accepté.'}, status=status.HTTP_400_BAD_REQUEST)

        billing_address_id = request.data.get('billing_address_id')
        billing_address = Adresse.objects.filter(pk=billing_address_id, utilisateur=quote.user).first()
        if not billing_address:
            return Response({'detail': 'Adresse de facturation invalide.'}, status=status.HTTP_400_BAD_REQUEST)

        order = Order.objects.create(user=quote.user, billing_address=billing_address)
        for item in quote.items.all():
            price = item.proposed_unit_price_ht if item.proposed_unit_price_ht is not None else item.catalog_unit_price_ht
            OrderItem.objects.create(
                order=order, product=item.product, quantity=item.quantity, unit_price_ht=price)

        quote.order = order
        quote.status = 'converted'
        quote.save(update_fields=['order', 'status', 'updated_at'])
        return Response(self.get_serializer(quote).data)

    @action(detail=True, methods=['post'], url_path='reject')
    def reject(self, request, pk=None):
        quote = self.get_object()
        if not request.user.is_staff and quote.user_id != request.user.id:
            raise PermissionDenied("Ce devis ne vous appartient pas.")
        if quote.status != 'answered':
            return Response(
                {'detail': 'Seul un devis répondu peut être refusé.'}, status=status.HTTP_400_BAD_REQUEST)
        quote.status = 'rejected'
        quote.save(update_fields=['status', 'updated_at'])
        return Response(self.get_serializer(quote).data)


class QuoteItemViewSet(viewsets.ModelViewSet):
    serializer_class = QuoteItemSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        queryset = QuoteItem.objects.select_related('product', 'quote')
        if self.request.user.is_staff:
            return queryset
        return queryset.filter(quote__user=self.request.user)

    def perform_create(self, serializer):
        quote = serializer.validated_data['quote']
        product = serializer.validated_data['product']
        if not self.request.user.is_staff and quote.user_id != self.request.user.id:
            raise PermissionDenied("Ce devis ne vous appartient pas.")
        serializer.save(catalog_unit_price_ht=product.price)
