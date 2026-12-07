"""Newsletter : inscription (double confirmation), confirmation, désinscription en un clic."""
import csv
import hashlib
import io
import re
import secrets

from django.conf import settings
from django.db.models import Count
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.comptes.telephone import normaliser_telephone
from apps.core.audit import journaliser
from apps.core.permissions import RoleOperateur, a_role

from .models import AbonnementNewsletter
from .services import envoyer_direct

THEMES = {"promotions", "nouveautes", "professionnels", "conseils"}
_hash = lambda code: hashlib.sha256(code.encode()).hexdigest()  # noqa: E731


def _exposer():
    return (settings.DEBUG and getattr(settings, "ROHSTORE_EXPOSER_CODE_DEV", False)) or getattr(settings, "ROHSTORE_CODES_RECETTE", False)


def _lien(a):
    base = getattr(settings, "ROHSTORE_URL_BOUTIQUE", "").rstrip("/")
    return f"{base}/newsletter/confirmer/{a.pk}?token={a.jeton}"


class InscriptionNewsletterView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "contact"

    def post(self, request):
        d = request.data
        canal = d.get("canal", "email")
        contact = str(d.get("contact", "")).strip()
        if canal not in ("email", "sms", "whatsapp"):
            raise ValidationError({"canal": "Canal inconnu."})
        if not d.get("consentement"):
            raise ValidationError({"consentement": "Le consentement est obligatoire."})
        if canal == "email":
            if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", contact):
                raise ValidationError({"contact": "Adresse e-mail invalide."})
            contact = contact.lower()
        else:
            contact = normaliser_telephone(contact)
        themes = [t for t in d.get("themes", []) if t in THEMES] or ["promotions"]
        a = AbonnementNewsletter.objects.filter(canal=canal, contact=contact).first()
        if a and a.statut == AbonnementNewsletter.Statut.CONFIRME:
            return Response({"id": a.pk, "statut": a.statut})
        a = a or AbonnementNewsletter(canal=canal, contact=contact)
        a.themes, a.statut, a.jeton = themes, AbonnementNewsletter.Statut.EN_ATTENTE, secrets.token_urlsafe(32)
        a.ip = request.META.get("REMOTE_ADDR")
        reponse = {"id": None, "statut": a.statut, "canal": canal}
        if canal == "email":
            a.save()
            envoyer_direct("email", contact, f"Confirmez votre inscription à la newsletter RohStore : {_lien(a)}", "newsletter.confirmation")
            if _exposer():
                reponse["lien_dev"] = f"/newsletter/confirmer/{a.pk}?token={a.jeton}"
        else:
            code = f"{secrets.randbelow(1_000_000):06d}"
            a.code_hash = _hash(code)
            a.save()
            envoyer_direct(canal, contact, f"RohStore : code de confirmation newsletter {code}", "newsletter.confirmation")
            if _exposer():
                reponse["code_dev"] = code
        reponse["id"] = a.pk
        return Response(reponse, status=201)


class ActionNewsletterView(APIView):
    """POST {jeton} ou {code} : confirmer ; POST {jeton, desinscrire: true} : se désinscrire."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "contact"

    def post(self, request, pk):
        a = AbonnementNewsletter.objects.filter(pk=pk).first()
        jeton, code = request.data.get("jeton", ""), str(request.data.get("code", ""))
        valide = a and ((jeton and secrets.compare_digest(a.jeton, jeton)) or (code and a.code_hash and secrets.compare_digest(a.code_hash, _hash(code))))
        if not valide:
            raise ValidationError({"detail": "Lien ou code invalide."})
        if request.data.get("desinscrire"):
            a.statut, a.desabonne_le = AbonnementNewsletter.Statut.DESABONNE, timezone.now()
        else:
            a.statut, a.confirme_le = AbonnementNewsletter.Statut.CONFIRME, timezone.now()
        a.save()
        return Response({"id": a.pk, "statut": a.statut, "contact": a.contact, "jeton": a.jeton})


# ----------------------------------------------------------------------------- Back-office (ADM-MKT : newsletter)
class AbonnementAdminSerializer(serializers.ModelSerializer):
    statut_libelle = serializers.CharField(source="get_statut_display", read_only=True)

    class Meta:
        model = AbonnementNewsletter
        fields = ["id", "canal", "contact", "themes", "statut", "statut_libelle", "consentement_le", "confirme_le", "desabonne_le"]


class AbonnementNewsletterAdminViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """Inscrits à la newsletter : consultation, compteurs, export des confirmés, désinscription à la demande."""

    queryset = AbonnementNewsletter.objects.order_by("-consentement_le")
    serializer_class = AbonnementAdminSerializer
    permission_classes = [RoleOperateur("marketing")]
    filterset_fields = ["canal", "statut"]
    search_fields = ["contact"]

    def list(self, request, *args, **kwargs):
        reponse = super().list(request, *args, **kwargs)
        compteurs = dict(AbonnementNewsletter.objects.values_list("statut").annotate(n=Count("id")))
        par_theme = {t: 0 for t in sorted(THEMES)}
        for themes in AbonnementNewsletter.objects.filter(statut=AbonnementNewsletter.Statut.CONFIRME).values_list("themes", flat=True):
            for t in themes or []:
                if t in par_theme:
                    par_theme[t] += 1
        donnees = reponse.data if isinstance(reponse.data, dict) else {"results": reponse.data}
        donnees["compteurs"] = {s: compteurs.get(s, 0) for s in AbonnementNewsletter.Statut.values}
        donnees["par_theme"] = par_theme
        reponse.data = donnees
        return reponse

    @action(detail=False, methods=["get"])
    def export(self, request):
        """Inscrits confirmés seulement (seuls destinataires légitimes d'un envoi). Données personnelles : marketing."""
        if not a_role(request.user, "marketing"):
            raise PermissionDenied("Export réservé au marketing.")
        qs = self.filter_queryset(self.get_queryset()).filter(statut=AbonnementNewsletter.Statut.CONFIRME)
        sortie = io.StringIO()
        w = csv.writer(sortie, delimiter=";")
        w.writerow(["canal", "contact", "themes", "consentement_le", "confirme_le"])
        for a in qs:
            w.writerow([a.canal, a.contact, ",".join(a.themes or []), f"{a.consentement_le:%d/%m/%Y %H:%M}",
                        f"{a.confirme_le:%d/%m/%Y %H:%M}" if a.confirme_le else ""])
        journaliser("newsletter.export", auteur=request.user, nombre=qs.count())
        r = HttpResponse("﻿" + sortie.getvalue(), content_type="text/csv; charset=utf-8")
        r["Content-Disposition"] = 'attachment; filename="newsletter-inscrits.csv"'
        return r

    @action(detail=True, methods=["post"])
    def desinscrire(self, request, pk=None):
        """Désinscription demandée par la personne (téléphone, e-mail au service client…)."""
        a = self.get_object()
        if a.statut != AbonnementNewsletter.Statut.DESABONNE:
            a.statut, a.desabonne_le = AbonnementNewsletter.Statut.DESABONNE, timezone.now()
            a.save(update_fields=["statut", "desabonne_le"])
            journaliser("newsletter.desinscription", a, auteur=request.user, motif=request.data.get("motif", ""))
        return Response(self.get_serializer(a).data)
