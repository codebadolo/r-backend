"""Newsletter : inscription (double confirmation), confirmation, désinscription en un clic."""
import hashlib
import re
import secrets

from django.conf import settings
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.comptes.telephone import normaliser_telephone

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
