from django.utils import timezone
from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from .models import Payment
from .serializers import PaymentSerializer


class PaymentViewSet(viewsets.ModelViewSet):
    serializer_class = PaymentSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        queryset = Payment.objects.select_related('order')
        if self.request.user.is_staff:
            return queryset
        return queryset.filter(order__user=self.request.user)

    def perform_create(self, serializer):
        order = serializer.validated_data['order']
        if not self.request.user.is_staff and order.user_id != self.request.user.id:
            raise PermissionDenied("Cette commande ne vous appartient pas.")
        serializer.save()

    @action(detail=True, methods=['post'], url_path='mark-paid')
    def mark_paid(self, request, pk=None):
        payment = self.get_object()
        payment.status = 'paid'
        payment.paid_at = timezone.now()
        payment.save(update_fields=['status', 'paid_at'])
        return Response(self.get_serializer(payment).data)

    @action(detail=True, methods=['post'], url_path='update-status')
    def update_status(self, request, pk=None):
        payment = self.get_object()
        new_status = request.data.get('status')
        valid_statuses = dict(Payment.STATUS_CHOICES)
        if new_status not in valid_statuses:
            return Response({'detail': 'Statut invalide.'}, status=status.HTTP_400_BAD_REQUEST)
        payment.status = new_status
        if new_status == 'paid' and not payment.paid_at:
            payment.paid_at = timezone.now()
        payment.save(update_fields=['status', 'paid_at'])
        return Response(self.get_serializer(payment).data)
