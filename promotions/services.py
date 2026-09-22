from decimal import Decimal
from django.db.models import Q
from django.utils import timezone

from .models import Promotion


def get_best_discount_percent(product, quantity, client_type: str) -> Decimal:
    today = timezone.localdate()
    candidates = Promotion.objects.filter(
        Q(product=product) | Q(product__isnull=True, category=product.category),
        is_active=True,
        min_quantity__lte=quantity,
    ).filter(
        Q(start_date__isnull=True) | Q(start_date__lte=today)
    ).filter(
        Q(end_date__isnull=True) | Q(end_date__gte=today)
    ).filter(
        Q(client_type='') | Q(client_type=client_type)
    )

    best = candidates.order_by('-discount_percent').first()
    return best.discount_percent if best else Decimal('0')


def compute_unit_price(product, quantity, client_type: str) -> Decimal:
    discount = get_best_discount_percent(product, quantity, client_type or '')
    price = Decimal(product.price) * (Decimal('1') - discount / Decimal('100'))
    return price.quantize(Decimal('0.01'))
