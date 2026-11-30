from django.conf import settings
from django.core.cache import cache
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.cache_catalogue import CLE_CATALOGUE as CLE_CACHE

from .adaptateur import construire_catalogue


class CatalogueBoutiqueView(APIView):
    """
    GET /api/boutique/catalogue/ — catalogue complet au format de la boutique Projet-RohStore
    (forme de CATALOGUE_EXEMPLE). Public. Mis en cache quelques secondes (prix et stock quasi temps réel).
    """

    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        donnees = cache.get(CLE_CACHE)
        if donnees is None:
            donnees = construire_catalogue(request)
            cache.set(CLE_CACHE, donnees, getattr(settings, "BOUTIQUE_CATALOGUE_CACHE_SECONDES", 30))
        return Response(donnees)
