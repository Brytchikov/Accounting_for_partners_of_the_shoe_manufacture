import re
from datetime import date

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render, resolve_url
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST, require_http_methods
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .models import Partner, PartnerType, Role, User, Sale, ProductType, Material
from .permissions import ADMIN, MANAGER, admin_only, admin_or_manager, role_required

# Имена маршрутов из urls.py: без суффикса — вход в раздел (pk=None),
# с _pk — конкретная запись. Держим строки здесь, чтобы не разъезжались
# с urlpatterns и не давали NoReverseMatch при redirect()
PARTNER_EDIT_URL = "partner_edit_pk"
USER_EDIT_URL = "user_edit_pk"

FIELDS = (
    "last_name", "first_name", "patronymic", "birth_date",
    "role", "username", "username2",
)

USER_FORM_FIELDS = ("last_name", "first_name", "patronymic", "birth_date", "role", "username")

PARTNER_FORM_FIELDS = (
    "partner_type", "name", "director_name", "phone",
    "email", "inn", "legal_address", "rating",
)

# ИНН юрлица — 10 цифр, ИП/физлица — 12 (то же правило, что в модели)
INN_RE = re.compile(r"^\d{10}(\d{2})?$")
PHONE_CHARS_RE = re.compile(r"^\+?[\d\s\-()]+$")

# Шкала рейтинга берётся из модели, чтобы форма и валидаторы не разъезжались
RATING_MIN, RATING_MAX = 0, Partner.RATING_MAX

PHONE_MAX_LEN = 30           # Partner.phone max_length
LEGAL_ADDRESS_MAX_LEN = 300  # Partner.legal_address max_length
DIRECTOR_NAME_MAX_LEN = 200  # Partner.director_name max_length

BIRTH_DATE_MIN = date(1900, 1, 1)


# ---------------------------------------------------------------- регистрация


@require_http_methods(["GET", "POST"])
def register(request):
    # Публичная регистрация выдаёт только роль менеджера.
    # Остальные роли назначает администратор.
    roles = Role.objects.filter(name=MANAGER).order_by("name")

    if request.method == "GET":
        return render(request, "partners/register.html",
                      {"roles": roles, "data": {}, "errors": []})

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

    # ФИО (отчество хранится отдельно, поэтому проверяем каждую часть)
    full_name = " ".join(
        part for part in (data["last_name"], data["first_name"], data["patronymic"]) if part
    )
    if (
        len(full_name) > 200
        or len(data["last_name"]) > 150
        or len(data["first_name"]) > 150
        or len(data["patronymic"]) > 100
    ):
        errors.append("ФИО слишком длинное.")

    # Дата рождения
    birth_date = None
    if data["birth_date"]:
        try:
            birth_date = date.fromisoformat(data["birth_date"])
        except ValueError:
            errors.append("Дата рождения указана неверно.")
        else:
            if not BIRTH_DATE_MIN <= birth_date <= date.today():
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
                    patronymic=data["patronymic"],
                    full_name=full_name,
                    birth_date=birth_date,
                    role=role,
                )
        except IntegrityError:
            errors.append("Пользователь с таким логином уже существует.")
        else:
            messages.success(request, "Аккаунт создан. Теперь войдите.")
            return redirect("login")

    # Пароли в форму не возвращаются
    return render(request, "partners/register.html",
                  {"roles": roles, "data": data, "errors": errors})


# ---------------------------------------------------------------- вход/выход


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
            # Переход на next только если он ведёт на этот же сайт
            if next_url and url_has_allowed_host_and_scheme(
                next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
            ):
                return redirect(next_url)
            return redirect(resolve_url(settings.LOGIN_REDIRECT_URL))

    # Пароль в форму не возвращается
    return render(request, "partners/login.html", {"errors": errors, "next": next_url})


@require_POST
def logout_view(request):
    logout(request)
    messages.success(request, "Вы вышли из системы.")
    return redirect("login")


# ---------------------------------------------------------------- общая фильтрация


def _filter_partners(request):
    """Партнёры по GET-параметрам — один источник правды для главной и экспорта.

    Возвращает (partners, query, selected_type). Экспорт обязан отдавать
    ровно то, что человек видит в таблице, поэтому фильтр живёт здесь.
    """
    query = (request.GET.get("q") or "").strip()
    ptype = (request.GET.get("type") or "").strip()

    # with_card_data() = select_related("partner_type") + prefetch discounts
    partners = Partner.objects.with_card_data()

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

    return partners, query, selected_type


# ---------------------------------------------------------------- главная


# Главная: администратор и менеджер. Без роли или с другой ролью: 403.
@role_required(ADMIN, MANAGER, back=False)
def home(request):
    partners, query, selected_type = _filter_partners(request)

    return render(request, "partners/home.html", {
        "partners": partners,
        "query": query,
        "selected_type": selected_type,
        "types": PartnerType.objects.order_by("name"),
    })


# ---------------------------------------------------------------- экспорт в Excel


EXPORT_HEADERS = [
    ("Тип партнёра", 24),
    ("Наименование партнёра", 32),
    ("ФИО директора", 28),
    ("Email", 24),
    ("Телефон", 18),
    ("Юридический адрес", 36),
    ("ИНН", 14),
    ("Рейтинг", 10),
    ("Рейтинг, %", 12),
    ("Скидка, %", 12),
]


@role_required(ADMIN, MANAGER, back=False)  # права те же, что на главной
def partners_export(request):
    """Выгрузка отфильтрованного списка партнёров в xlsx."""
    partners, query, selected_type = _filter_partners(request)

    wb = Workbook()
    ws = wb.active
    ws.title = "Партнёры"

    # --- шапка ---
    ws.append([title for title, _ in EXPORT_HEADERS])
    header_font = Font(bold=True)
    header_fill = PatternFill("solid", fgColor="DDEBF7")
    for cell in ws[1]:
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for idx, (_, width) in enumerate(EXPORT_HEADERS, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = width

    # --- данные ---
    # Считаем строки в том же проходе: partners.count() после итерации
    # сделал бы лишний запрос и вернул бы то же самое число
    exported = 0
    for partner in partners:
        discount = partner.current_discount_percent
        ws.append([
            partner.partner_type.name,
            partner.name,
            partner.director_name,
            partner.email,
            partner.phone,
            partner.legal_address,
            partner.inn,
            partner.rating,
            # те же property, что в карточках на главной — числа совпадут
            partner.rating_percent,
            # Decimal кладём числом; None даёт пустую ячейку, а не строку "None"
            float(discount) if discount is not None else None,
        ])
        exported += 1

    for row in ws.iter_rows(min_row=2):
        row[8].alignment = Alignment(horizontal="center")
        row[9].number_format = "0.00"
        row[9].alignment = Alignment(horizontal="center")

    ws.freeze_panes = "A2"
    if ws.max_row > 1:
        ws.auto_filter.ref = f"A1:{get_column_letter(len(EXPORT_HEADERS))}{ws.max_row}"

    # --- условия выгрузки на отдельном листе ---
    info = wb.create_sheet("Условия выгрузки")
    info.append(["Выгружено", timezone.localtime().strftime("%d.%m.%Y %H:%M")])
    info.append(["Поиск", query or "—"])
    info.append(["Тип партнёра", selected_type.name if selected_type else "Все типы"])
    info.append(["Найдено", exported])
    info.column_dimensions["A"].width = 16
    info.column_dimensions["B"].width = 40
    for cell in info["A"]:
        cell.font = header_font

    response = HttpResponse(
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    response["Content-Disposition"] = (
        f'attachment; filename="partners_{timezone.localdate():%Y-%m-%d}.xlsx"'
    )
    wb.save(response)
    return response


# ---------------------------------------------------------------- менеджер и администратор


@admin_or_manager
def realization(request):
    sales = Sale.objects.select_related("product").order_by("-sale_date", "-pk")
    return render(request, "partners/realization.html", {
        "sales": sales,
        "total": sales.count(),
    })


# ---------------------------------------------------------------- расчёт материала

MATERIAL_UNITS = ("кг", "м", "м²", "м³", "л", "шт", "т", "пог. м")
MATERIAL_UNIT_DEFAULT = "кг"

MATERIAL_FORM_FIELDS = (
    "product_type_id", "material_id", "quantity",
    "defect_rate", "consumption_rate", "unit",
)


def _material_form_values(post=None):
    """Значения формы: пустая при GET, из POST при отправке."""
    values = {name: "" for name in MATERIAL_FORM_FIELDS}
    values["unit"] = MATERIAL_UNIT_DEFAULT
    if post is not None:
        for name in MATERIAL_FORM_FIELDS:
            values[name] = (post.get(name) or "").strip()
        if not values["unit"]:
            values["unit"] = MATERIAL_UNIT_DEFAULT
    return values


def _parse_material_form(post):
    """Читает и проверяет форму расчёта.

    Возвращает (values, cleaned, errors), errors — словарь {поле: текст},
    чтобы шаблон подсветил конкретный input, как на макете.
    """
    values = _material_form_values(post)
    errors = {}

    # ID типа продукции
    product_type = None
    raw = values["product_type_id"]
    if not raw:
        errors["product_type_id"] = "Обязательное поле"
    elif not raw.isdigit():
        errors["product_type_id"] = "ID — целое положительное число"
    else:
        product_type = ProductType.objects.filter(pk=int(raw)).first()
        if product_type is None:
            errors["product_type_id"] = (
                f"Ошибка: типа продукции с ID {raw} нет в справочнике"
            )

    # ID материала
    material = None
    raw = values["material_id"]
    if not raw:
        errors["material_id"] = "Обязательное поле"
    elif not raw.isdigit():
        errors["material_id"] = "ID — целое положительное число"
    else:
        material = Material.objects.filter(pk=int(raw)).first()
        if material is None:
            errors["material_id"] = f"Ошибка: материал с ID {raw} не найден"

    # Количество изделий — целое больше нуля
    quantity = None
    raw = values["quantity"]
    if not raw:
        errors["quantity"] = "Обязательное поле"
    else:
        try:
            quantity = int(raw)
        except ValueError:
            errors["quantity"] = "Количество: целое число"
        else:
            if quantity <= 0:
                errors["quantity"] = "Ошибка: количество должно быть больше нуля"

    # Коэффициент брака — не отрицательный
    defect_rate = None
    raw = values["defect_rate"]
    if not raw:
        errors["defect_rate"] = "Обязательное поле"
    else:
        try:
            defect_rate = float(raw.replace(",", "."))
        except ValueError:
            errors["defect_rate"] = "Коэффициент брака: число"
        else:
            if defect_rate < 0:
                errors["defect_rate"] = "Ошибка: брак не может быть отрицательным"

    # Норма расхода — больше нуля
    consumption_rate = None
    raw = values["consumption_rate"]
    if not raw:
        errors["consumption_rate"] = "Обязательное поле"
    else:
        try:
            consumption_rate = float(raw.replace(",", "."))
        except ValueError:
            errors["consumption_rate"] = "Норма расхода: число"
        else:
            if consumption_rate <= 0:
                errors["consumption_rate"] = "Ошибка: норма расхода должна быть больше нуля"

    # Единица измерения — только из справочника
    unit = values["unit"]
    if unit not in MATERIAL_UNITS:
        errors["unit"] = "Выберите единицу из списка"

    cleaned = {
        "product_type": product_type,
        "material": material,
        "quantity": quantity,
        "defect_rate": defect_rate,
        "consumption_rate": consumption_rate,
        "unit": unit,
    }
    return values, cleaned, errors


@admin_or_manager
@require_http_methods(["GET", "POST"])
def material_calc(request):
    """Расчёт потребности в материале.

    Метод calc_material_demand(): количество × норма расхода × (1 + брак / 100).
    В БД ничего не пишем — страница только считает и показывает результат.
    """
    values = _material_form_values()
    errors = {}
    result = None

    if request.method == "POST":
        values, cleaned, errors = _parse_material_form(request.POST)
        if not errors:
            result = round(
                cleaned["quantity"]
                * cleaned["consumption_rate"]
                * (1 + cleaned["defect_rate"] / 100),
                3,
            )

    return render(request, "partners/material_calc.html", {
        "values": values,
        "errors": errors,
        "result": result,
        "units": MATERIAL_UNITS,
    })
# ---------------------------------------------------------------- партнёры (только администратор)


def _empty_partner_values():
    return {name: "" for name in PARTNER_FORM_FIELDS}


def _partner_values(partner):
    """Значения для формы из объекта БД (вкладка «Изменить партнёра»)."""
    return {
        "partner_type": str(partner.partner_type_id or ""),
        "name": partner.name or "",
        "director_name": partner.director_name or "",
        "phone": partner.phone or "",
        "email": partner.email or "",
        "inn": partner.inn or "",
        "legal_address": partner.legal_address or "",
        "rating": "" if partner.rating is None else str(partner.rating),
    }


def _find_partner_duplicate(cleaned, exclude_pk=None):
    """Проверка повторов перед сохранением.

    В модели Partner нет UniqueConstraint на name/inn, поэтому IntegrityError
    в старом коде никогда не наступал, а ветка с сообщением была мёртвой.
    Проверяем явно — поведение совпадает с текстом ошибки.
    """
    others = Partner.objects.all()
    if exclude_pk is not None:
        others = others.exclude(pk=exclude_pk)

    if cleaned["inn"] and others.filter(inn=cleaned["inn"]).exists():
        return "Партнёр с таким ИНН уже существует."
    if cleaned["name"] and others.filter(name__iexact=cleaned["name"]).exists():
        return "Партнёр с таким наименованием уже существует."
    return None


def _parse_partner_form(post, types):
    """Читает и проверяет форму партнёра.

    Возвращает (values, cleaned, errors), где errors — словарь {поле: текст},
    чтобы шаблон мог подсветить конкретный input, как на макете.
    """
    values = {name: post.get(name, "").strip() for name in PARTNER_FORM_FIELDS}
    errors = {}

    # Тип партнёра
    partner_type = None
    raw_type = values["partner_type"]
    if not raw_type:
        errors["partner_type"] = "Обязательное поле"
    elif not raw_type.isdigit():
        errors["partner_type"] = "Выберите тип из списка"
    else:
        partner_type = types.filter(pk=raw_type).first()
        if partner_type is None:
            errors["partner_type"] = "Выберите тип из списка"

    # Текстовые поля — пределы взяты из моделей
    for field, label, limit in (
        ("name", "Наименование", 200),
        ("director_name", "ФИО директора", DIRECTOR_NAME_MAX_LEN),
        ("legal_address", "Юридический адрес", LEGAL_ADDRESS_MAX_LEN),
    ):
        if not values[field]:
            errors[field] = "Обязательное поле"
        elif len(values[field]) > limit:
            errors[field] = f"Не более {limit} символов"

    # Телефон
    phone = values["phone"]
    if not phone:
        errors["phone"] = "Обязательное поле"
    elif len(phone) > PHONE_MAX_LEN:
        errors["phone"] = f"Не более {PHONE_MAX_LEN} символов"
    elif not PHONE_CHARS_RE.match(phone):
        errors["phone"] = "Допустимы цифры, пробелы и символы + - ( )"
    else:
        digits = re.sub(r"\D", "", phone)
        if not 10 <= len(digits) <= 15:
            errors["phone"] = "Телефон должен содержать от 10 до 15 цифр"

    # Электронная почта
    email = values["email"]
    if not email:
        errors["email"] = "Обязательное поле"
    elif len(email) > 254:
        errors["email"] = "Слишком длинный адрес"
    else:
        try:
            validate_email(email)
        except ValidationError:
            errors["email"] = "Некорректный адрес электронной почты"

    # ИНН — 10 цифр у юрлица, 12 у ИП/физлица
    inn = values["inn"]
    if not inn:
        errors["inn"] = "Обязательное поле"
    elif not INN_RE.match(inn):
        errors["inn"] = "ИНН должен содержать 10 или 12 цифр"

    # Рейтинг
    rating = None
    raw_rating = values["rating"]
    if not raw_rating:
        errors["rating"] = "Обязательное поле"
    else:
        try:
            rating = int(raw_rating)
        except ValueError:
            errors["rating"] = f"Рейтинг: целое число от {RATING_MIN} до {RATING_MAX}"
        else:
            if not RATING_MIN <= rating <= RATING_MAX:
                errors["rating"] = f"Рейтинг: целое число от {RATING_MIN} до {RATING_MAX}"

    cleaned = {
        "partner_type": partner_type,
        "name": values["name"],
        "director_name": values["director_name"],
        "phone": phone,
        "email": email,
        "inn": inn,
        "legal_address": values["legal_address"],
        "rating": rating,
    }
    return values, cleaned, errors


def _render_partner_form(request, mode, types, values, errors, partner):
    return render(request, "partners/partner_form.html", {
        "mode": mode,
        "types": types,
        "values": values,
        "errors": errors,
        "partner": partner,
    })


@admin_only
@require_http_methods(["GET", "POST"])
def partner_add(request):
    types = PartnerType.objects.order_by("name")

    if request.method == "GET":
        return _render_partner_form(request, "add", types, _empty_partner_values(), {}, None)

    values, cleaned, errors = _parse_partner_form(request.POST, types)

    if not errors:
        duplicate = _find_partner_duplicate(cleaned)
        if duplicate:
            errors["name"] = duplicate
        else:
            try:
                with transaction.atomic():
                    Partner.objects.create(**cleaned)
            except IntegrityError:
                errors["name"] = "Не удалось сохранить партнёра (проверьте ИНН)."
            else:
                messages.success(request, "Партнёр добавлен.")
                return redirect("home")

    return _render_partner_form(request, "add", types, values, errors, None)


@admin_only
@require_http_methods(["GET", "POST"])
def partner_edit(request, pk=None):
    types = PartnerType.objects.order_by("name")

    # /partners/edit/ без id открывает первого партнёра из списка.
    # Маршрут с pk называется partner_edit_pk — именно туда и редиректим.
    if pk is None:
        first = Partner.objects.order_by("name").first()
        if first is None:
            messages.error(request, "Партнёров нет. Сначала добавьте партнёра.")
            return redirect("partner_add")
        return redirect(PARTNER_EDIT_URL, pk=first.pk)

    target = get_object_or_404(Partner, pk=pk)

    if request.method == "GET":
        return _render_partner_form(request, "edit", types, _partner_values(target), {}, target)

    values, cleaned, errors = _parse_partner_form(request.POST, types)

    if not errors:
        duplicate = _find_partner_duplicate(cleaned, exclude_pk=target.pk)
        if duplicate:
            errors["name"] = duplicate
        else:
            for field, value in cleaned.items():
                setattr(target, field, value)
            try:
                with transaction.atomic():
                    target.save()
            except IntegrityError:
                errors["name"] = "Не удалось сохранить партнёра (проверьте ИНН)."
            else:
                messages.success(request, "Данные партнёра сохранены.")
                return redirect("home")

    return _render_partner_form(request, "edit", types, values, errors, target)


# ---------------------------------------------------------------- скидки


@admin_only
def discounts(request):
    return HttpResponse("Скидки партнёрам")


# ---------------------------------------------------------------- пользователи (только администратор)


def _user_form_values(user):
    """Значения для формы редактирования из объекта User.

    Отчество — отдельное поле модели, вычитывать его из full_name не нужно.
    """
    return {
        "last_name": user.last_name,
        "first_name": user.first_name,
        "patronymic": user.patronymic,
        "birth_date": user.birth_date.isoformat() if user.birth_date else "",
        "role": str(user.role_id or ""),
        "username": user.username,
    }


def _parse_user_form(post, roles, exclude_pk=None, password_required=True):
    """Читает и проверяет форму пользователя.

    Возвращает (values, password, cleaned, errors).
    """
    values = {name: post.get(name, "").strip() for name in USER_FORM_FIELDS}
    password = post.get("password", "")
    errors = []

    required = ("last_name", "first_name", "birth_date", "role", "username")
    if any(not values[name] for name in required) or (password_required and not password):
        errors.append("Заполните все обязательные поля.")

    # Логин (при редактировании свой текущий логин не считается занятым)
    if values["username"]:
        try:
            User._meta.get_field("username").run_validators(values["username"])
        except ValidationError:
            errors.append("Логин: до 150 символов, только буквы, цифры и символы @ . + - _")
        else:
            taken = User.objects.filter(username__iexact=values["username"])
            if exclude_pk is not None:
                taken = taken.exclude(pk=exclude_pk)
            if taken.exists():
                errors.append("Пользователь с таким логином уже существует.")

    # ФИО — пределы как у полей модели (last/first 150, patronymic 100, full_name 200)
    full_name = " ".join(
        part for part in (values["last_name"], values["first_name"], values["patronymic"]) if part
    )
    if (
        len(full_name) > 200
        or len(values["last_name"]) > 150
        or len(values["first_name"]) > 150
        or len(values["patronymic"]) > 100
    ):
        errors.append("ФИО слишком длинное.")

    # Дата рождения
    birth_date = None
    if values["birth_date"]:
        try:
            birth_date = date.fromisoformat(values["birth_date"])
        except ValueError:
            errors.append("Дата рождения указана неверно.")
        else:
            if not BIRTH_DATE_MIN <= birth_date <= date.today():
                errors.append("Дата рождения вне допустимого диапазона.")

    # Роль: администратор может выбрать любую
    role = None
    if values["role"]:
        role = roles.filter(pk=values["role"]).first() if values["role"].isdigit() else None
        if role is None:
            errors.append("Выбрана несуществующая роль.")

    cleaned = {
        "username": values["username"],
        "first_name": values["first_name"],
        "last_name": values["last_name"],
        "patronymic": values["patronymic"],
        "full_name": full_name,
        "birth_date": birth_date,
        "role": role,
    }
    return values, password, cleaned, errors


@admin_only
@require_http_methods(["GET", "POST"])
def user_create(request):
    roles = Role.objects.order_by("name")

    if request.method == "GET":
        return render(request, "partners/user_create.html",
                      {"roles": roles, "values": {}, "error": None})

    values, password, cleaned, errors = _parse_user_form(request.POST, roles)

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
                    username=cleaned["username"],
                    password=password,
                    first_name=cleaned["first_name"],
                    last_name=cleaned["last_name"],
                    patronymic=cleaned["patronymic"],
                    full_name=cleaned["full_name"],
                    birth_date=cleaned["birth_date"],
                    role=cleaned["role"],
                )
        except IntegrityError:
            errors.append("Пользователь с таким логином уже существует.")
        else:
            messages.success(request, "Пользователь создан.")
            return redirect("home")

    return render(request, "partners/user_create.html", {
        "roles": roles, "values": values, "error": " ".join(errors),
    })


@admin_only
@require_http_methods(["GET", "POST"])
def user_edit(request, pk=None):
    # /users/edit/ без id открывает первого пользователя из списка.
    # Маршрут с pk называется user_edit_pk — именно туда и редиректим.
    if pk is None:
        first = User.objects.order_by("last_name", "first_name").first()
        if first is None:
            messages.error(request, "Пользователей нет.")
            return redirect("home")
        return redirect(USER_EDIT_URL, pk=first.pk)

    target = get_object_or_404(User, pk=pk)
    roles = Role.objects.order_by("name")
    ctx = {
        "roles": roles,
        "users": User.objects.order_by("last_name", "first_name"),
        "edit_user": target,
    }

    if request.method == "GET":
        return render(request, "partners/user_edit.html",
                      {**ctx, "values": _user_form_values(target), "error": None})

    # Пустой пароль = не менять
    values, password, cleaned, errors = _parse_user_form(
        request.POST, roles, exclude_pk=target.pk, password_required=False
    )

    if password and not errors:
        try:
            validate_password(password, user=target)
        except ValidationError as exc:
            errors.extend(exc.messages)

    if not errors:
        for field, value in cleaned.items():
            setattr(target, field, value)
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