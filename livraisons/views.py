from django.utils import timezone
from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from .models import Delivery
from .serializers import DeliverySerializer


class DeliveryViewSet(viewsets.ModelViewSet):
    serializer_class = DeliverySerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        queryset = Delivery.objects.select_related('order')
        if self.request.user.is_staff:
            return queryset
        return queryset.filter(order__user=self.request.user)

    def perform_create(self, serializer):
        order = serializer.validated_data['order']
        if not self.request.user.is_staff and order.user_id != self.request.user.id:
            raise PermissionDenied("Cette commande ne vous appartient pas.")
        serializer.save()

    @action(detail=True, methods=['post'], url_path='update-status')
    def update_status(self, request, pk=None):
        delivery = self.get_object()
        new_status = request.data.get('status')
        valid_statuses = dict(Delivery.STATUS_CHOICES)
        if new_status not in valid_statuses:
            return Response({'detail': 'Statut invalide.'}, status=status.HTTP_400_BAD_REQUEST)

        delivery.status = new_status
        update_fields = ['status']
        if new_status == 'shipped' and not delivery.shipped_at:
            delivery.shipped_at = timezone.now()
            update_fields.append('shipped_at')
        if new_status == 'delivered' and not delivery.delivered_at:
            delivery.delivered_at = timezone.now()
            update_fields.append('delivered_at')
        delivery.save(update_fields=update_fields)
        return Response(self.get_serializer(delivery).data)
