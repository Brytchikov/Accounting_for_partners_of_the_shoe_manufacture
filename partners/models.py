from django.contrib.auth.models import AbstractUser
from django.db import models


# ---------- Пользователи и роли ----------

class Role(models.Model):
    name = models.CharField("наименование роли", max_length=100, unique=True)

    class Meta:
        db_table = "role"
        verbose_name = "роль"
        verbose_name_plural = "справочник ролей"

    def __str__(self):
        return self.name


class User(AbstractUser):
    # логин = username, пароль_хэш = password (оба уже есть в AbstractUser)
    full_name = models.CharField("ФИО", max_length=200, blank=True)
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


# ---------- Партнёры ----------

class PartnerType(models.Model):
    name = models.CharField("наименование типа", max_length=100, unique=True)

    class Meta:
        db_table = "partner_type"
        verbose_name = "тип партнёра"
        verbose_name_plural = "типы партнёров"

    def __str__(self):
        return self.name


class Partner(models.Model):
    partner_type = models.ForeignKey(
        PartnerType, verbose_name="тип партнёра", on_delete=models.PROTECT,
        related_name="partners",
    )
    name = models.CharField("наименование", max_length=200)
    director_name = models.CharField("ФИО директора", max_length=200)
    email = models.EmailField("email", blank=True)
    phone = models.CharField("телефон", max_length=30, blank=True)
    legal_address = models.CharField("юридический адрес", max_length=300, blank=True)
    inn = models.CharField("ИНН", max_length=12, blank=True)
    rating = models.PositiveSmallIntegerField("рейтинг", default=0)

    class Meta:
        db_table = "partner"
        verbose_name = "партнёр"
        verbose_name_plural = "партнёры"
        ordering = ["-rating"]

    def __str__(self):
        return self.name


class DiscountLevel(models.Model):
    min_volume = models.DecimalField("минимальный объём", max_digits=14, decimal_places=2)
    max_volume = models.DecimalField("максимальный объём", max_digits=14, decimal_places=2)
    percent = models.DecimalField("процент скидки", max_digits=5, decimal_places=2)

    class Meta:
        db_table = "discount_level"
        verbose_name = "уровень скидки"
        verbose_name_plural = "уровни скидки"
        ordering = ["min_volume"]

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
    sales_volume = models.DecimalField("объём продаж", max_digits=14, decimal_places=2)
    calc_date = models.DateField("дата расчёта")

    class Meta:
        db_table = "partner_discount"
        verbose_name = "скидка партнёра"
        verbose_name_plural = "скидки партнёров"
        ordering = ["-calc_date"]

    def __str__(self):
        return f"{self.partner} — {self.discount_level.percent}%"


# ---------- Продукция ----------

class ProductType(models.Model):
    name = models.CharField("наименование типа", max_length=100, unique=True)
    coefficient = models.DecimalField("коэффициент типа", max_digits=6, decimal_places=3, default=1)

    class Meta:
        db_table = "product_type"
        verbose_name = "тип продукции"
        verbose_name_plural = "типы продукции"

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
        "минимальная стоимость для партнёра", max_digits=12, decimal_places=2
    )

    class Meta:
        db_table = "product"
        verbose_name = "продукция"
        verbose_name_plural = "продукция"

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
    quantity = models.PositiveIntegerField("количество")
    sale_date = models.DateField("дата продажи")

    class Meta:
        db_table = "sale"
        verbose_name = "реализация продукции"
        verbose_name_plural = "реализация продукции"
        ordering = ["-sale_date"]

    def __str__(self):
        return f"{self.sale_date}: {self.product} × {self.quantity}"


# ---------- Материалы ----------

class MaterialType(models.Model):
    name = models.CharField("наименование типа", max_length=100, unique=True)
    defect_percent = models.DecimalField("процент брака", max_digits=5, decimal_places=2, default=0)

    class Meta:
        db_table = "material_type"
        verbose_name = "тип материала"
        verbose_name_plural = "типы материалов"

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
        "количество на единицу", max_digits=10, decimal_places=3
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