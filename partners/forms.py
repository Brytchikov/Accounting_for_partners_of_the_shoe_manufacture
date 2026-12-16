import re

from django import forms

from .models import Partner

INN_RE = re.compile(r"^\d{10}(\d{2})?$")
PHONE_CHARS_RE = re.compile(r"^\+?[\d\s\-()]+$")
PHONE_MAX_LEN = 30  # Partner.phone max_length


class PartnerForm(forms.ModelForm):
    """Форма партнёра: bootstrap-виджеты и проверки из старого FBV."""

    class Meta:
        model = Partner
        fields = (
            "partner_type", "name", "director_name", "phone",
            "email", "inn", "legal_address", "rating",
        )
        widgets = {
            "partner_type": forms.Select(attrs={"class": "form-select"}),
            "name": forms.TextInput(attrs={
                "class": "form-control", "placeholder": "ООО «Ромашка»", "maxlength": 200,
            }),
            "director_name": forms.TextInput(attrs={
                "class": "form-control", "placeholder": "Иванов Иван Иванович", "maxlength": 200,
            }),
            "phone": forms.TextInput(attrs={
                "class": "form-control", "type": "tel", "placeholder": "+7 223 322 22 32",
                "maxlength": 30,
            }),
            "email": forms.EmailInput(attrs={"class": "form-control", "maxlength": 254}),
            "inn": forms.TextInput(attrs={
                "class": "form-control", "inputmode": "numeric",
                "placeholder": "10 или 12 цифр", "maxlength": 12,
            }),
            "legal_address": forms.TextInput(attrs={
                "class": "form-control", "placeholder": "Город, улица, дом", "maxlength": 300,
            }),
            "rating": forms.NumberInput(attrs={
                "class": "form-control", "min": 0, "max": Partner.RATING_MAX, "step": 1,
            }),
        }
        labels = {
            "partner_type": "Тип партнёра",
            "name": "Наименование партнёра",
            "director_name": "ФИО директора",
            "phone": "Телефон",
            "email": "Электронная почта",
            "inn": "ИНН",
            "legal_address": "Юридический адрес",
            "rating": "Рейтинг",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # В модели эти поля blank=True (данные могли прийти из 1С),
        # но по макету при ручном вводе они обязательны — как в старом FBV.
        for name in ("phone", "email", "inn", "legal_address"):
            self.fields[name].required = True
            self.fields[name].widget.attrs["required"] = True

    # --- отдельные поля ---

    def clean_phone(self):
        phone = (self.cleaned_data.get("phone") or "").strip()
        if len(phone) > PHONE_MAX_LEN:
            raise forms.ValidationError(f"Не более {PHONE_MAX_LEN} символов")
        if not PHONE_CHARS_RE.match(phone):
            raise forms.ValidationError("Допустимы цифры, пробелы и символы + - ( )")
        digits = re.sub(r"\D", "", phone)
        if not 10 <= len(digits) <= 15:
            raise forms.ValidationError("Телефон должен содержать от 10 до 15 цифр")
        return phone

    def clean_inn(self):
        inn = (self.cleaned_data.get("inn") or "").strip()
        if not INN_RE.match(inn):
            raise forms.ValidationError("ИНН должен содержать 10 или 12 цифр")
        return inn

    # --- проверка повторов (в модели нет UniqueConstraint) ---

    def clean(self):
        cleaned = super().clean()
        others = Partner.objects.all()
        if self.instance.pk:
            others = others.exclude(pk=self.instance.pk)

        inn = cleaned.get("inn")
        name = cleaned.get("name")
        if inn and others.filter(inn=inn).exists():
            self.add_error("inn", "Партнёр с таким ИНН уже существует.")
        if name and others.filter(name__iexact=name).exists():
            self.add_error("name", "Партнёр с таким наименованием уже существует.")
        return cleaned