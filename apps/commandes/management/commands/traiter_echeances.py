from django.core.management.base import BaseCommand

from apps.commandes.cycle import traiter_echeances


class Command(BaseCommand):
    help = "Expirations, relances, confirmations automatiques et clôtures (à lancer toutes les 5 minutes via cron)."

    def handle(self, *args, **options):
        bilan = traiter_echeances()
        self.stdout.write(self.style.SUCCESS(" ; ".join(f"{k} : {v}" for k, v in bilan.items())))
