from django.db import models


class Quote(models.Model):
    STATUS_CHOICES = [
        ('pending', 'En attente'),
        ('answered', 'Répondu'),
        ('accepted', 'Accepté'),
        ('rejected', 'Refusé'),
        ('converted', 'Converti en commande'),
    ]

    user = models.ForeignKey('utilisateurs.User', on_delete=models.PROTECT, related_name='quotes')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    message = models.TextField(blank=True)
    admin_note = models.TextField(blank=True)
    order = models.OneToOneField(
        'commandes.Order', null=True, blank=True, on_delete=models.SET_NULL, related_name='quote')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Devis #{self.pk} - {self.user.email}"


class QuoteItem(models.Model):
    quote = models.ForeignKey(Quote, on_delete=models.CASCADE, related_name='items')
    product = models.ForeignKey('produits.Product', on_delete=models.PROTECT, related_name='quote_items')
    quantity = models.PositiveIntegerField(default=1)
    catalog_unit_price_ht = models.DecimalField(max_digits=10, decimal_places=2)
    proposed_unit_price_ht = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)

    def __str__(self):
        return f"{self.quantity} x {self.product.name}"
