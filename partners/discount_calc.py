from django.db.models import Sum
from django.db.models.functions import Coalesce

from .models import Sale

# (нижняя граница включительно, процент); порядок — от большего порога к меньшему
DISCOUNT_STEPS = (
    (300_000, 15),  # обрабатывается отдельно: строго больше
    (50_000, 10),
    (10_000, 5),
)
DISCOUNT_TOP_THRESHOLD = 300_000


def calc_discount_percent(total_quantity):
    """Скидка (в %) по общему количеству реализованной продукции."""
    if total_quantity < 0:
        raise ValueError("Количество не может быть отрицательным")
    if total_quantity > DISCOUNT_TOP_THRESHOLD:
        return 15
    if total_quantity >= 50_000:
        return 10
    if total_quantity >= 10_000:
        return 5
    return 0


def partner_total_quantity(partner):
    """Сумма проданных единиц продукции партнёра за весь период."""
    return Sale.objects.filter(partner=partner).aggregate(
        total=Coalesce(Sum("quantity"), 0)
    )["total"]