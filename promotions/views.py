from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticatedOrReadOnly

from .models import Promotion
from .serializers import PromotionSerializer


class PromotionViewSet(viewsets.ModelViewSet):
    queryset = Promotion.objects.select_related('category', 'product').order_by('-created_at')
    serializer_class = PromotionSerializer
    permission_classes = [IsAuthenticatedOrReadOnly]
