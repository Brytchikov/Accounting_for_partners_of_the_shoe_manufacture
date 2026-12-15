from django.contrib.auth.models import AbstractUser
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.utils import timezone


def percent_validators():
    """0–100 для полей, хранящих проценты."""
    return [MinValueValidator(0), MaxValueValidator(100)]


# ---------- Пользователи и роли ----------

class Role(models.Model):
    name = models.CharField("наименование роли", max_length=100, unique=True)

    class Meta:
        db_table = "role"
        verbose_name = "роль"
        verbose_name_plural = "справочник ролей"
        ordering = ["name"]

    def __str__(self):
        return self.name


class User(AbstractUser):
    # логин = username, пароль_хэш = password (оба уже есть в AbstractUser)
    full_name = models.CharField("ФИО", max_length=200, blank=True)
    patronymic = models.CharField("отчество", max_length=100, blank=True)
    birth_date = models.DateField("дата рождения", null=True, blank=True)
    role = models.ForeignKey(
        Role, verbose_name="роль", on_delete=models.PROTECT,
        related_name="users", null=True, blank=True,
    )

    class Meta:
        db_table = "app_user"
        verbose_name = "пользователь"
        verbose_name_plural = "пользователи"

    def __str__(self):
        return self.full_name or self.username

    def save(self, *args, **kwargs):
        # full_name собирается из частей ФИО, если его не задали явно —
        # иначе при создании через админку/скрипт он останется пустым
        if not self.full_name:
            parts = (self.last_name, self.first_name, self.patronymic)
            self.full_name = " ".join(
                p.strip() for p in parts if p and p.strip()
            )[:200]
        super().save(*args, **kwargs)


# ---------- Партнёры ----------

class PartnerType(models.Model):
    name = models.CharField("наименование типа", max_length=100, unique=True)

    class Meta:
        db_table = "partner_type"
        verbose_name = "тип партнёра"
        verbose_name_plural = "типы партнёров"
        ordering = ["name"]

    def __str__(self):
        return self.name


class PartnerQuerySet(models.QuerySet):
    def with_card_data(self):
        """Данные для карточек главной страницы: тип партнёра и его скидки."""
        return self.select_related("partner_type").prefetch_related(
            "discounts__discount_level"
        )


class Partner(models.Model):
    RATING_MAX = 100  # верхняя граница шкалы рейтинга (валидаторы: 0–100)

    partner_type = models.ForeignKey(
        PartnerType, verbose_name="тип партнёра", on_delete=models.PROTECT,
        related_name="partners",
    )
    name = models.CharField("наименование", max_length=200)
    director_name = models.CharField("ФИО директора", max_length=200)
    email = models.EmailField("email", blank=True)
    phone = models.CharField("телефон", max_length=30, blank=True)
    legal_address = models.CharField("юридический адрес", max_length=300, blank=True)
    inn = models.CharField(
        "ИНН", max_length=12, blank=True,
        validators=[
            # ИНН юрлица — 10 цифр, ИП/физлица — 12
            RegexValidator(
                regex=r"^\d{10}(\d{2})?$",
                message="ИНН должен состоять из 10 или 12 цифр.",
            )
        ],
    )
    rating = models.PositiveSmallIntegerField(
        "рейтинг", default=0,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )

    objects = PartnerQuerySet.as_manager()

    class Meta:
        db_table = "partner"
        verbose_name = "партнёр"
        verbose_name_plural = "партнёры"
        ordering = ["-rating", "name"]

    def __str__(self):
        return self.name

    # --- рейтинг в процентах (то, что выводится в карточке) ---

    @property
    def rating_percent(self):
        """Рейтинг, приведённый к процентам от максимума шкалы.

        При RATING_MAX = 100 совпадает с самим рейтингом; при шкале 0–5
        достаточно поменять RATING_MAX, и 4 превратится в 80.
        Целочисленная арифметика — без «10.00%» и запятых в шаблоне.
        """
        return self.rating * 100 // self.RATING_MAX

    # --- скидки ---

    @property
    def current_discount(self):
        """Самая свежая уже вступившая в силу скидка (PartnerDiscount) или None."""
        today = timezone.localdate()
        # перебор по .all() берёт данные из prefetch_related, без запросов на карточку
        for discount in self.discounts.all():  # ordering: -calc_date
            if discount.calc_date <= today:
                return discount
        return None

    @property
    def current_discount_percent(self):
        discount = self.current_discount
        return discount.discount_level.percent if discount else None


class DiscountLevel(models.Model):
    min_volume = models.DecimalField(
        "минимальный объём", max_digits=14, decimal_places=2,
        validators=[MinValueValidator(0)],
    )
    max_volume = models.DecimalField(
        "максимальный объём", max_digits=14, decimal_places=2,
        validators=[MinValueValidator(0)],
    )
    percent = models.DecimalField(
        "процент скидки", max_digits=5, decimal_places=2,
        validators=percent_validators(),
    )

    class Meta:
        db_table = "discount_level"
        verbose_name = "уровень скидки"
        verbose_name_plural = "уровни скидки"
        ordering = ["min_volume"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(max_volume__gte=models.F("min_volume")),
                name="discount_level_max_gte_min",
            ),
        ]

    def __str__(self):
        return f"{self.percent}% ({self.min_volume}–{self.max_volume})"


class PartnerDiscount(models.Model):
    partner = models.ForeignKey(
        Partner, verbose_name="партнёр", on_delete=models.CASCADE,
        related_name="discounts",
    )
    discount_level = models.ForeignKey(
        DiscountLevel, verbose_name="уровень скидки", on_delete=models.PROTECT,
        related_name="partner_discounts",
    )
    sales_volume = models.DecimalField(
        "объём продаж", max_digits=14, decimal_places=2,
        validators=[MinValueValidator(0)],
    )
    calc_date = models.DateField("дата расчёта")

    class Meta:
        db_table = "partner_discount"
        verbose_name = "скидка партнёра"
        verbose_name_plural = "скидки партнёров"
        ordering = ["-calc_date"]
        constraints = [
            models.UniqueConstraint(
                fields=["partner", "calc_date"], name="uniq_discount_partner_date"
            )
        ]

    def __str__(self):
        return f"{self.partner} — {self.discount_level.percent}%"


# ---------- Продукция ----------

class ProductType(models.Model):
    name = models.CharField("наименование типа", max_length=100, unique=True)
    coefficient = models.DecimalField(
        "коэффициент типа", max_digits=6, decimal_places=3, default=1,
        validators=[MinValueValidator(0)],
    )

    class Meta:
        db_table = "product_type"
        verbose_name = "тип продукции"
        verbose_name_plural = "типы продукции"
        ordering = ["name"]

    def __str__(self):
        return self.name


class Product(models.Model):
    product_type = models.ForeignKey(
        ProductType, verbose_name="тип продукции", on_delete=models.PROTECT,
        related_name="products",
    )
    name = models.CharField("наименование", max_length=200)
    article = models.CharField("артикул", max_length=50, unique=True)
    min_price_for_partner = models.DecimalField(
        "минимальная стоимость для партнёра", max_digits=12, decimal_places=2,
        validators=[MinValueValidator(0)],
    )

    class Meta:
        db_table = "product"
        verbose_name = "продукция"
        verbose_name_plural = "продукция"
        ordering = ["article"]

    def __str__(self):
        return f"{self.article} — {self.name}"


class Sale(models.Model):  # Реализация_продукции
    partner = models.ForeignKey(
        Partner, verbose_name="партнёр", on_delete=models.CASCADE,
        related_name="sales",
    )
    product = models.ForeignKey(
        Product, verbose_name="продукция", on_delete=models.PROTECT,
        related_name="sales",
    )
    quantity = models.PositiveIntegerField(
        "количество", validators=[MinValueValidator(1)]
    )
    sale_date = models.DateField("дата продажи")

    class Meta:
        db_table = "sale"
        verbose_name = "реализация продукции"
        verbose_name_plural = "реализация продукции"
        ordering = ["-sale_date"]
        indexes = [
            models.Index(fields=["partner", "-sale_date"], name="sale_partner_date_idx"),
        ]

    def __str__(self):
        return f"{self.sale_date}: {self.product} × {self.quantity}"


# ---------- Материалы ----------

class MaterialType(models.Model):
    name = models.CharField("наименование типа", max_length=100, unique=True)
    defect_percent = models.DecimalField(
        "процент брака", max_digits=5, decimal_places=2, default=0,
        validators=percent_validators(),
    )

    class Meta:
        db_table = "material_type"
        verbose_name = "тип материала"
        verbose_name_plural = "типы материалов"
        ordering = ["name"]

    def __str__(self):
        return self.name


class Material(models.Model):
    material_type = models.ForeignKey(
        MaterialType, verbose_name="тип материала", on_delete=models.PROTECT,
        related_name="materials",
    )
    name = models.CharField("наименование", max_length=200)
    unit = models.CharField("единица измерения", max_length=20)

    class Meta:
        db_table = "material"
        verbose_name = "материал"
        verbose_name_plural = "материалы"
        ordering = ["name"]

    def __str__(self):
        return f"{self.name}, {self.unit}"


class ConsumptionRate(models.Model):  # Норма_расхода
    product_type = models.ForeignKey(
        ProductType, verbose_name="тип продукции", on_delete=models.CASCADE,
        related_name="consumption_rates",
    )
    material = models.ForeignKey(
        Material, verbose_name="материал", on_delete=models.PROTECT,
        related_name="consumption_rates",
    )
    quantity_per_unit = models.DecimalField(
        "количество на единицу", max_digits=10, decimal_places=3,
        validators=[MinValueValidator(0)],
    )

    class Meta:
        db_table = "consumption_rate"
        verbose_name = "норма расхода"
        verbose_name_plural = "нормы расхода"
        constraints = [
            models.UniqueConstraint(
                fields=["product_type", "material"], name="uniq_rate_type_material"
            )
        ]

    def __str__(self):
        return f"{self.product_type}: {self.material} — {self.quantity_per_unit}"


# ---------- Журнал ----------

class AdminLoginLog(models.Model):
    username = models.CharField("логин", max_length=150)
    full_name = models.CharField("ФИО", max_length=200, blank=True)
    role_name = models.CharField("роль", max_length=100, blank=True)
    ip_address = models.GenericIPAddressField("IP-адрес", null=True, blank=True)
    logged_at = models.DateTimeField("время входа", auto_now_add=True)

    class Meta:
        db_table = "admin_login_log"
        verbose_name = "запись журнала входа"
        verbose_name_plural = "журнал входа администраторов"
        ordering = ["-logged_at"]