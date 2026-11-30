"""
Passerelle de paiement (question ouverte n°3 du CDC : CinetPay, PayDunya, Ligdicash… à retenir).
Toute passerelle réelle implémente la même interface ; la confirmation passe TOUJOURS par le webhook
signé (ADM-FIN-02 : aucune commande ne passe « Payée » sur la seule déclaration de l'acheteur).
"""
import hashlib
import hmac
import json

from django.conf import settings

INSTRUCTIONS = {
    "orange": "Composez *144*4*6# puis validez avec votre code secret Orange Money.",
    "moov": "Validez la demande de paiement reçue sur votre téléphone Moov Money.",
    "telecel": "Validez la demande de paiement Telecel Money sur votre téléphone.",
    "coris": "Validez le paiement dans l'application Coris Money.",
    "wave": "Ouvrez Wave et validez la demande de paiement.",
}


class Simulation:
    def initier(self, paiement, numero=None):
        return {
            "reference_passerelle": f"SIM-{paiement.reference_interne}",
            "instructions": INSTRUCTIONS.get(paiement.operateur, "Suivez les instructions de la page de paiement."),
            "url_paiement": None if paiement.moyen == "mobile_money" else f"https://paiement.simulation/{paiement.reference_interne}",
        }

    def rembourser(self, remboursement):
        return True, f"SIM-RMB-{remboursement.pk}"

    @staticmethod
    def signer(payload: dict) -> str:
        corps = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        return hmac.new(settings.ROHSTORE_PASSERELLE_SECRET.encode(), corps, hashlib.sha256).hexdigest()

    def verifier_signature(self, payload: dict, signature: str) -> bool:
        if not settings.ROHSTORE_PASSERELLE_SECRET or not signature:
            return False
        return hmac.compare_digest(self.signer(payload), signature)


def passerelle():
    from importlib import import_module

    module, classe = settings.ROHSTORE_PASSERELLE_PAIEMENT.rsplit(".", 1)
    return getattr(import_module(module), classe)()
