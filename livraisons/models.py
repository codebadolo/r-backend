from django.db import models

from commandes.models import Order


class Delivery(models.Model):
    MODE_CHOICES = [
        ('standard', 'Standard'),
        ('express', 'Express'),
        ('retrait', 'Retrait en magasin'),
    ]
    STATUS_CHOICES = [
        ('preparing', 'En préparation'),
        ('shipped', 'Expédiée'),
        ('delivered', 'Livrée'),
        ('failed', 'Échec'),
    ]

    order = models.OneToOneField(Order, on_delete=models.CASCADE, related_name='delivery')
    mode = models.CharField(max_length=20, choices=MODE_CHOICES, default='standard')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='preparing')
    cost = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    estimated_date = models.DateField(null=True, blank=True)
    shipped_at = models.DateTimeField(null=True, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name_plural = "Deliveries"

    def __str__(self):
        return f"Livraison commande #{self.order_id}"
