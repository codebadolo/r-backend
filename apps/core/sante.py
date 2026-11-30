"""Sonde de santé (GET /api/sante/) pour le proxy, Docker et la supervision : base de données et cache."""
from django.core.cache import cache
from django.db import connection
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView


class SanteView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = []

    def get(self, request):
        etat = {}
        try:
            with connection.cursor() as c:
                c.execute("SELECT 1")
            etat["base"] = "ok"
        except Exception:  # noqa: BLE001 — la sonde rend l'état, elle ne lève pas
            etat["base"] = "erreur"
        try:
            cache.set("sante:ping", "1", 10)
            etat["cache"] = "ok" if cache.get("sante:ping") == "1" else "erreur"
        except Exception:  # noqa: BLE001
            etat["cache"] = "erreur"
        ok = all(v == "ok" for v in etat.values())
        return Response({"statut": "ok" if ok else "degrade", **etat}, status=200 if ok else 503)
