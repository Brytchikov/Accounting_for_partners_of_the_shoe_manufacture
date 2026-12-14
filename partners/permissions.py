from functools import wraps

from django.contrib import messages
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect

# Должны совпадать с полем name в таблице role символ в символ
ADMIN = "Администратор"
MANAGER = "Менеджер"


def user_role(user):
    if user.is_authenticated and user.role_id:
        return user.role.name
    return None


def role_required(*allowed, back=True):
    """Пускает только пользователей с указанными ролями.
    back=True: сообщение об ошибке и возврат на главную.
    back=False: ответ 403 (для самой главной, чтобы не было цикла редиректов)."""
    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            if user_role(request.user) not in allowed:
                if not back:
                    raise PermissionDenied
                messages.error(request, "У вас недостаточно прав для этого действия.")
                return redirect("home")
            return view(request, *args, **kwargs)
        return wrapper
    return decorator


admin_only = role_required(ADMIN)
admin_or_manager = role_required(ADMIN, MANAGER)