from django.db import models


class Promotion(models.Model):
    CLIENT_TYPE_CHOICES = [
        ('entreprise', 'Entreprise uniquement'),
    ]

    name = models.CharField(max_length=255)
    discount_percent = models.DecimalField(max_digits=5, decimal_places=2)
    category = models.ForeignKey(
        'produits.Category', null=True, blank=True, on_delete=models.CASCADE, related_name='promotions')
    product = models.ForeignKey(
        'produits.Product', null=True, blank=True, on_delete=models.CASCADE, related_name='promotions')
    min_quantity = models.PositiveIntegerField(default=1)
    client_type = models.CharField(max_length=20, blank=True, choices=CLIENT_TYPE_CHOICES)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.name} (-{self.discount_percent}%)"
