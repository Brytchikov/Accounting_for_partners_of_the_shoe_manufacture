from datetime import date

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import redirect, render, resolve_url
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_http_methods

from .models import Role, User, Partner, PartnerType
from .permissions import ADMIN, MANAGER, admin_only, admin_or_manager, role_required
from django.contrib.auth import authenticate, login, logout
from django.views.decorators.http import require_http_methods, require_POST

FIELDS = (
    "last_name", "first_name", "patronymic", "birth_date",
    "role", "username", "username2",
)


@require_http_methods(["GET", "POST"])
def register(request):
    # Публичная регистрация выдаёт только роль менеджера.
    # Остальные роли назначает администратор.
    roles = Role.objects.filter(name=MANAGER).order_by("name")

    if request.method == "GET":
        return render(request, "partners/register.html", {"roles": roles, "data": {}, "errors": []})

    post = request.POST
    data = {name: post.get(name, "").strip() for name in FIELDS}
    password = post.get("password", "")
    password2 = post.get("password2", "")
    errors = []

    # Обязательные поля (отчество необязательно)
    required = ("last_name", "first_name", "birth_date", "role", "username", "username2")
    if any(not data[name] for name in required) or not password or not password2:
        errors.append("Заполните все обязательные поля.")

    # Повторный ввод логина и пароля
    if data["username"] and data["username2"] and data["username"] != data["username2"]:
        errors.append("Логины не совпадают.")
    if password and password2 and password != password2:
        errors.append("Пароли не совпадают.")

    # Логин
    if data["username"]:
        try:
            User._meta.get_field("username").run_validators(data["username"])
        except ValidationError:
            errors.append("Логин: до 150 символов, только буквы, цифры и символы @ . + - _")
        else:
            if User.objects.filter(username__iexact=data["username"]).exists():
                errors.append("Пользователь с таким логином уже существует.")

    # ФИО
    full_name = " ".join(
        part for part in (data["last_name"], data["first_name"], data["patronymic"]) if part
    )
    if len(full_name) > 200 or len(data["last_name"]) > 150 or len(data["first_name"]) > 150:
        errors.append("ФИО слишком длинное.")

    # Дата рождения
    birth_date = None
    if data["birth_date"]:
        try:
            birth_date = date.fromisoformat(data["birth_date"])
        except ValueError:
            errors.append("Дата рождения указана неверно.")
        else:
            if not date(1900, 1, 1) <= birth_date <= date.today():
                errors.append("Дата рождения вне допустимого диапазона.")

    # Роль (ищется только среди разрешённых для регистрации)
    role = None
    if data["role"]:
        role = roles.filter(pk=data["role"]).first() if data["role"].isdigit() else None
        if role is None:
            errors.append("Выбрана несуществующая роль.")

    # Требования Django к паролю (AUTH_PASSWORD_VALIDATORS в settings.py)
    if password and password == password2 and not errors:
        try:
            validate_password(
                password,
                user=User(username=data["username"], first_name=data["first_name"],
                          last_name=data["last_name"]),
            )
        except ValidationError as exc:
            errors.extend(exc.messages)

    if not errors:
        try:
            with transaction.atomic():
                User.objects.create_user(
                    username=data["username"],
                    password=password,  # сохраняется хэшем
                    first_name=data["first_name"],
                    last_name=data["last_name"],
                    full_name=full_name,
                    birth_date=birth_date,
                    role=role,
                )
        except IntegrityError:
            errors.append("Пользователь с таким логином уже существует.")
        else:
            messages.success(request, "Аккаунт создан. Теперь войдите.")
            return redirect("login")

    # Пароли в форму не возвращаем
    return render(request, "partners/register.html", {"roles": roles, "data": data, "errors": errors})


@require_http_methods(["GET", "POST"])
def login_view(request):
    if request.user.is_authenticated:
        return redirect(resolve_url(settings.LOGIN_REDIRECT_URL))

    next_url = request.POST.get("next") or request.GET.get("next", "")

    if request.method == "GET":
        return render(request, "partners/login.html", {"errors": [], "next": next_url})

    username = request.POST.get("username", "").strip()
    password = request.POST.get("password", "")
    errors = []

    if not username or not password:
        errors.append("Введите логин и пароль.")
    else:
        # Неактивных пользователей authenticate() не пропускает
        user = authenticate(request, username=username, password=password)
        if user is None:
            errors.append("Неверный логин или пароль.")  # без уточнения, что именно не так
        else:
            login(request, user)
            # Переходим на next только если он ведет на этот же сайт
            if next_url and url_has_allowed_host_and_scheme(
                next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
            ):
                return redirect(next_url)
            return redirect(resolve_url(settings.LOGIN_REDIRECT_URL))

    # Пароль в форму не возвращаем
    return render(request, "partners/login.html", {"errors": errors, "next": next_url})


# Главная: администратор и менеджер. Без роли или с другой ролью: 403.
@role_required(ADMIN, MANAGER, back=False)
def home(request):
    query = (request.GET.get("q") or "").strip()
    ptype = (request.GET.get("type") or "").strip()

    partners = (
        Partner.objects
        .select_related("partner_type")
        .prefetch_related("discounts__discount_level")
    )
    if query:
        partners = partners.filter(
            Q(name__icontains=query)
            | Q(director_name__icontains=query)
            | Q(phone__icontains=query)
        )

    selected_type = None
    if ptype.isdigit():
        selected_type = PartnerType.objects.filter(pk=ptype).first()
        if selected_type is not None:
            partners = partners.filter(partner_type=selected_type)

    return render(request, "partners/home.html", {
        "partners": partners,
        "query": query,
        "selected_type": selected_type,
        "types": PartnerType.objects.order_by("name"),
    })
from django.views.decorators.http import require_POST

@require_POST
def logout_view(request):
    logout(request)
    messages.success(request, "Вы вышли из системы.")
    return redirect("login")


# ---- Менеджер и администратор ----
# Заглушки HttpResponse, скоро будут реализованы формы и страницы
@admin_or_manager
def realization(request):
    return HttpResponse("Реализация продукции партнёром")


@admin_or_manager
def material_calc(request):
    return HttpResponse("Расчёт потребности в материале")


# ---- Только администратор ----

@admin_only
def partner_add(request):
    return HttpResponse("Добавить партнёра")


@admin_only
def discounts(request):
    return HttpResponse("Скидки партнёрам")


@admin_only
def user_create(request):
    return HttpResponse("Создать пользователя с ролью")


@admin_only
def user_edit(request):
    return HttpResponse("Изменить пользователя или роль")