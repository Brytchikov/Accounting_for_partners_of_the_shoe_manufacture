from datetime import date
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import redirect, render, resolve_url, get_object_or_404
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST
from django.views.decorators.http import require_http_methods
from .models import Role, User, Partner, PartnerType
from .permissions import ADMIN, MANAGER, admin_only, admin_or_manager, role_required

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

    # Пароли в форму не возвращается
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
            # Переход на next только если он ведет на этот же сайт
            if next_url and url_has_allowed_host_and_scheme(
                next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
            ):
                return redirect(next_url)
            return redirect(resolve_url(settings.LOGIN_REDIRECT_URL))

    # Пароль в форму не вовзвращается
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
    roles = Role.objects.order_by("name")

    if request.method == "GET":
        return render(request, "partners/user_create.html", {"roles": roles, "values": {}, "error": None})

    post = request.POST
    values = {name: post.get(name, "").strip() for name in
              ("last_name", "first_name", "patronymic", "birth_date", "role", "username")}
    password = post.get("password", "")
    errors = []

    required = ("last_name", "first_name", "birth_date", "role", "username")
    if any(not values[name] for name in required) or not password:
        errors.append("Заполните все обязательные поля.")

    # Логин
    if values["username"]:
        try:
            User._meta.get_field("username").run_validators(values["username"])
        except ValidationError:
            errors.append("Логин: до 150 символов, только буквы, цифры и символы @ . + - _")
        else:
            if User.objects.filter(username__iexact=values["username"]).exists():
                errors.append("Пользователь с таким логином уже существует.")

    # ФИО
    full_name = " ".join(
        part for part in (values["last_name"], values["first_name"], values["patronymic"]) if part
    )
    if len(full_name) > 200 or len(values["last_name"]) > 150 or len(values["first_name"]) > 150:
        errors.append("ФИО слишком длинное.")

    # Дата рождения
    birth_date = None
    if values["birth_date"]:
        try:
            birth_date = date.fromisoformat(values["birth_date"])
        except ValueError:
            errors.append("Дата рождения указана неверно.")
        else:
            if not date(1900, 1, 1) <= birth_date <= date.today():
                errors.append("Дата рождения вне допустимого диапазона.")

    # Роль: администратор может выбрать любую
    role = None
    if values["role"]:
        role = roles.filter(pk=values["role"]).first() if values["role"].isdigit() else None
        if role is None:
            errors.append("Выбрана несуществующая роль.")

    # Требования Django к паролю
    if password and not errors:
        try:
            validate_password(
                password,
                user=User(username=values["username"], first_name=values["first_name"],
                          last_name=values["last_name"]),
            )
        except ValidationError as exc:
            errors.extend(exc.messages)

    if not errors:
        try:
            with transaction.atomic():
                User.objects.create_user(
                    username=values["username"],
                    password=password,
                    first_name=values["first_name"],
                    last_name=values["last_name"],
                    full_name=full_name,
                    birth_date=birth_date,
                    role=role,
                )
        except IntegrityError:
            errors.append("Пользователь с таким логином уже существует.")
        else:
            messages.success(request, "Пользователь создан.")
            return redirect("home")

    return render(request, "partners/user_create.html", {
        "roles": roles,
        "values": values,
        "error": " ".join(errors),
    })

@admin_only
def user_edit(request, pk):
    target = get_object_or_404(User, pk=pk)
    roles = Role.objects.order_by("name")
    ctx = {"roles": roles, "edit_user": target}

    if request.method == "GET":
        # Отчество отдельно не хранится: вычитаем "Фамилия Имя" из full_name
        prefix = f"{target.last_name} {target.first_name}".strip()
        patronymic = ""
        if target.full_name.startswith(prefix):
            patronymic = target.full_name[len(prefix):].strip()
        values = {
            "last_name": target.last_name,
            "first_name": target.first_name,
            "patronymic": patronymic,
            "birth_date": target.birth_date.isoformat() if target.birth_date else "",
            "role": str(target.role_id or ""),
            "username": target.username,
        }
        return render(request, "partners/user_create.html", {**ctx, "values": values, "error": None})

    post = request.POST
    values = {name: post.get(name, "").strip() for name in
              ("last_name", "first_name", "patronymic", "birth_date", "role", "username")}
    password = post.get("password", "")  # пустой пароль = не менять
    errors = []

    required = ("last_name", "first_name", "birth_date", "role", "username")
    if any(not values[name] for name in required):
        errors.append("Заполните все обязательные поля.")

    # Логин (свой текущий логин не считается занятым)
    if values["username"]:
        try:
            User._meta.get_field("username").run_validators(values["username"])
        except ValidationError:
            errors.append("Логин: до 150 символов, только буквы, цифры и символы @ . + - _")
        else:
            if User.objects.filter(username__iexact=values["username"]).exclude(pk=target.pk).exists():
                errors.append("Пользователь с таким логином уже существует.")

    full_name = " ".join(
        part for part in (values["last_name"], values["first_name"], values["patronymic"]) if part
    )
    if len(full_name) > 200 or len(values["last_name"]) > 150 or len(values["first_name"]) > 150:
        errors.append("ФИО слишком длинное.")

    birth_date = None
    if values["birth_date"]:
        try:
            birth_date = date.fromisoformat(values["birth_date"])
        except ValueError:
            errors.append("Дата рождения указана неверно.")
        else:
            if not date(1900, 1, 1) <= birth_date <= date.today():
                errors.append("Дата рождения вне допустимого диапазона.")

    role = None
    if values["role"]:
        role = roles.filter(pk=values["role"]).first() if values["role"].isdigit() else None
        if role is None:
            errors.append("Выбрана несуществующая роль.")

    if password and not errors:
        try:
            validate_password(password, user=target)
        except ValidationError as exc:
            errors.extend(exc.messages)

    if not errors:
        target.username = values["username"]
        target.first_name = values["first_name"]
        target.last_name = values["last_name"]
        target.full_name = full_name
        target.birth_date = birth_date
        target.role = role
        if password:
            target.set_password(password)
        try:
            with transaction.atomic():
                target.save()
        except IntegrityError:
            errors.append("Пользователь с таким логином уже существует.")
        else:
            if password and target.pk == request.user.pk:
                update_session_auth_hash(request, target)  # не выкидывать из сессии
            messages.success(request, "Данные пользователя сохранены.")
            return redirect("home")

    return render(request, "partners/user_edit.html", {
        **ctx, "values": values, "error": " ".join(errors),
    })