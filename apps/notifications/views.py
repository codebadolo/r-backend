from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from .models import Notification
from .serializers import NotificationSerializer


class NotificationViewSet(mixins.ListModelMixin, mixins.UpdateModelMixin, viewsets.GenericViewSet):
    """NOT-01 : liste, non-lues, « tout marquer comme lu »."""

    serializer_class = NotificationSerializer
    filterset_fields = ["lue"]

    def get_queryset(self):
        return Notification.objects.filter(destinataire=self.request.user)

    @action(detail=False, methods=["get"])
    def compteur(self, request):
        return Response({"non_lues": self.get_queryset().filter(lue=False).count()})

    @action(detail=False, methods=["post"], url_path="tout-lire")
    def tout_lire(self, request):
        n = self.get_queryset().filter(lue=False).update(lue=True)
        return Response({"marquees": n})
