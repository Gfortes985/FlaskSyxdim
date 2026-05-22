"""Конфигурация приложения."""
import os
from pathlib import Path


basedir = Path(__file__).resolve().parent


class Config:
    """Настройки Flask, SQLAlchemy и Flask-WTF."""

    # SECRET_KEY нужен Flask для подписи cookie-сессий и CSRF-токенов.
    # В production его нужно передавать через переменную окружения.
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret-key-change-in-production")
    # DATABASE_URL позволяет переключиться на внешнюю БД без изменения кода.
    # Если переменная не задана, используется локальная SQLite-база в instance.
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL",
        "sqlite:///" + str(basedir / "instance" / "database.db"),
    )
    # Отключает дорогую систему сигналов SQLAlchemy, которая здесь не нужна.
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    # Включает CSRF-защиту для всех Flask-WTF форм.
    WTF_CSRF_ENABLED = True
