from django.db.models import Q
from rest_framework import viewsets
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticatedOrReadOnly

from .models import Review
from .serializers import ReviewSerializer


class ReviewViewSet(viewsets.ModelViewSet):
    serializer_class = ReviewSerializer
    permission_classes = [IsAuthenticatedOrReadOnly]

    def get_queryset(self):
        queryset = Review.objects.select_related('user', 'product').order_by('-created_at')

        product_id = self.request.query_params.get('product')
        if product_id:
            queryset = queryset.filter(product_id=product_id)

        user = self.request.user
        if user.is_authenticated and user.is_staff:
            return queryset
        if user.is_authenticated:
            return queryset.filter(Q(is_approved=True) | Q(user=user))
        return queryset.filter(is_approved=True)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user, is_approved=False)

    def perform_update(self, serializer):
        is_staff = self.request.user.is_staff
        if serializer.instance.user_id != self.request.user.id and not is_staff:
            raise PermissionDenied("Cet avis ne vous appartient pas.")
        if not is_staff:
            serializer.validated_data.pop('is_approved', None)
        serializer.save()

    def perform_destroy(self, instance):
        if instance.user_id != self.request.user.id and not self.request.user.is_staff:
            raise PermissionDenied("Cet avis ne vous appartient pas.")
        instance.delete()
