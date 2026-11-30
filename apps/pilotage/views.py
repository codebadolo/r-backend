from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.permissions import EstPersonnel

from . import services


class TableauDeBordView(APIView):
    """
    ADM-TB-01 à 05 : indicateurs du jour (comparés à J-1, S-1, M-1), file d'actions filtrée selon le rôle,
    graphiques sur `?jours=` (7 à 90, défaut 30) et alertes. Accessible à tout le personnel.
    """

    permission_classes = [EstPersonnel]

    def get(self, request):
        try:
            jours = min(max(int(request.query_params.get("jours", 30)), 7), 90)
        except ValueError:
            jours = 30
        return Response(services.tableau_de_bord(request.user, jours))


class RapportsView(APIView):
    """ADM-RAP : liste des rapports disponibles."""

    permission_classes = [EstPersonnel]

    def get(self, request):
        from .rapports import RAPPORTS

        return Response([{"code": c, "titre": t, "priorite": prio} for c, (t, prio, _) in RAPPORTS.items()])


class RapportView(APIView):
    """ADM-RAP : `?debut=AAAA-MM-JJ&fin=AAAA-MM-JJ&dimension=…`, comparé à la période précédente de même durée."""

    permission_classes = [EstPersonnel]

    def get(self, request, code):
        from rest_framework.exceptions import NotFound

        from .rapports import RAPPORTS, produire

        if code not in RAPPORTS:
            raise NotFound("Rapport inconnu.")
        return Response(produire(code, request.query_params))
