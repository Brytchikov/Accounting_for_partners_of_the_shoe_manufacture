from datetime import date

from django.contrib import messages
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from .models import Role, User

FIELDS = (
    "last_name", "first_name", "patronymic", "birth_date",
    "role", "username", "username2",
)


@require_http_methods(["GET", "POST"])
def register(request):
    roles = Role.objects.order_by("name")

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

    # Роль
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
            messages.success(request, "Аккаунт создан.")
            return redirect("register")

    # Пароли в форму не возвращаем
    return render(request, "partners/register.html", {"roles": roles, "data": data, "errors": errors})