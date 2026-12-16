"""Теги и фильтры приложения partners. Загрузка: {% load partner_tags %}."""
from decimal import Decimal, InvalidOperation

from django import template
from django.db.models import Avg, Count

from ..models import Partner, PartnerType

register = template.Library()


# ---------------------------------------------------------------- simple tags

@register.simple_tag
def partners_count():
    """Сколько партнёров в базе — одним запросом COUNT(*)."""
    return Partner.objects.count()


@register.simple_tag
def partners_average_rating():
    """Средний рейтинг по шкале 0–RATING_MAX (0, если таблица пуста)."""
    return Partner.objects.aggregate(avg=Avg("rating"))["avg"] or 0


# ------------------------------------------------------------ inclusion tag

@register.inclusion_tag("partners/includes/sidebar.html")
def partners_sidebar(active_type=None):
    """Боковая панель: типы партнёров со счётчиками и быстрые действия.

    active_type — pk выбранного типа, чтобы подсветить строку в списке.
    Count("partners") — это related_name у Partner.partner_type.
    """
    types = (
        PartnerType.objects
        .annotate(total=Count("partners"))
        .order_by("name")
    )
    return {
        "types": types,
        "active_type": int(active_type) if active_type else None,
        "total": Partner.objects.count(),
        "avg_rating": Partner.objects.aggregate(avg=Avg("rating"))["avg"] or 0,
        "rating_max": Partner.RATING_MAX,
    }


# ---------------------------------------------------------------- filters

@register.filter(name="money")
def money(value, unit="₽"):
    """Форматирует число: 1234567.8 -> «1 234 567,80 ₽».

    Годится и для процентов, и для штук: {{ x|money:"шт" }}.
    """
    if value is None or value == "":
        return "—"
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return value

    text = f"{amount:,.2f}".replace(",", "\u00a0").replace(".", ",")
    if text.endswith(",00"):
        text = text[:-3]
    return f"{text}\u00a0{unit}"


@register.filter(name="rating_badge")
def rating_badge(rating):
    """Класс Bootstrap-бейджа по рейтингу в шкале модели (0–100)."""
    try:
        value = int(rating)
    except (TypeError, ValueError):
        return "text-bg-secondary"

    percent = value * 100 // Partner.RATING_MAX
    if percent >= 80:
        return "text-bg-success"
    if percent >= 50:
        return "text-bg-warning"
    return "text-bg-danger"