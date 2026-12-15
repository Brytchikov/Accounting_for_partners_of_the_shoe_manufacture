import logging

from django.contrib.auth.signals import user_logged_in
from django.dispatch import receiver

from .models import AdminLoginLog
from .permissions import ADMIN, user_role

logger = logging.getLogger(__name__)


@receiver(user_logged_in)
def log_admin_login(sender, request, user, **kwargs):
    if not (user_role(user) == ADMIN or user.is_staff):
        return
    try:
        AdminLoginLog.objects.create(
            username=user.get_username(),
            full_name=user.full_name,
            role_name=user.role.name if user.role_id else "",
            # X-Forwarded-For не читаем: клиент может подделать заголовок
            ip_address=request.META.get("REMOTE_ADDR") if request is not None else None,
        )
    except Exception:
        # Сбой журнала не должен блокировать вход
        logger.exception("Не удалось записать вход администратора в журнал")