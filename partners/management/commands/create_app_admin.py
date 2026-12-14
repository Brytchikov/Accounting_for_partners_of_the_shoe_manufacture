from getpass import getpass

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError

from partners.models import Role, User
from partners.permissions import ADMIN


class Command(BaseCommand):
    help = "Создаёт пользователя с ролью «Администратор» (без is_superuser)"

    def add_arguments(self, parser):
        parser.add_argument("username")

    def handle(self, *args, username, **options):
        try:
            role = Role.objects.get(name=ADMIN)
        except Role.DoesNotExist:
            raise CommandError(f"Роль «{ADMIN}» не найдена в таблице role.")

        if User.objects.filter(username__iexact=username).exists():
            raise CommandError("Такой логин уже существует.")

        password = getpass("Пароль: ")
        if password != getpass("Повторите пароль: "):
            raise CommandError("Пароли не совпадают.")
        try:
            validate_password(password, user=User(username=username))
        except ValidationError as exc:
            raise CommandError(" ".join(exc.messages))

        User.objects.create_user(username=username, password=password, role=role)
        self.stdout.write(self.style.SUCCESS(f"Администратор {username} создан."))