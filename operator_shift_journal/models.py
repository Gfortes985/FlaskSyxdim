"""Модели SQLAlchemy."""
from datetime import datetime, timezone

from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()


class User(UserMixin, db.Model):
    """Пользователь приложения: оператор, мастер или администратор."""

    __tablename__ = "users"

    # Flask-Login использует id как стабильный идентификатор пользователя в сессии.
    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(128), nullable=False)
    username = db.Column(db.String(64), unique=True, nullable=False, index=True)
    # В поле хранится hash пароля, а не исходный пароль.
    password_hash = db.Column(db.String(256), nullable=False)
    # Роль определяет доступ к маршрутам и действиям в интерфейсе.
    role = db.Column(db.String(32), nullable=False, default="operator")

    # lazy="dynamic" возвращает запрос, чтобы можно было фильтровать отчёты
    # пользователя перед загрузкой из базы.
    shift_reports = db.relationship("ShiftReport", backref="operator", lazy="dynamic")

    def set_password(self, password: str) -> None:
        """Создать безопасный hash пароля и сохранить его в модель."""
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        """Сравнить введённый пароль с hash из базы."""
        return check_password_hash(self.password_hash, password)


class ProductionLine(db.Model):
    """Производственная линия, на которой создаются сменные отчёты."""

    __tablename__ = "production_lines"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(128), nullable=False)
    description = db.Column(db.Text)
    location = db.Column(db.String(256))
    status = db.Column(db.String(64), nullable=False, default="работает")

    # Оборудование является частью линии: при удалении линии ORM умеет удалить
    # дочерние записи, но маршруты дополнительно запрещают удаление с зависимостями.
    equipment = db.relationship(
        "Equipment", backref="line", lazy="dynamic", cascade="all, delete-orphan"
    )
    # Отчёты связаны с линией, но их история не должна пропадать случайно.
    shift_reports = db.relationship("ShiftReport", backref="line", lazy="dynamic")


class Equipment(db.Model):
    """Единица оборудования, закреплённая за производственной линией."""

    __tablename__ = "equipment"

    id = db.Column(db.Integer, primary_key=True)
    line_id = db.Column(
        db.Integer, db.ForeignKey("production_lines.id"), nullable=False
    )
    name = db.Column(db.String(128), nullable=False)
    equipment_type = db.Column(db.String(128))
    inventory_number = db.Column(db.String(64))
    status = db.Column(db.String(64), nullable=False, default="работает")
    last_service_date = db.Column(db.Date)

    # Аварии ссылаются на оборудование, поэтому перед удалением оборудования
    # приложение проверяет наличие связанных записей.
    accidents = db.relationship("Accident", backref="equipment", lazy="dynamic")


class ShiftReport(db.Model):
    """Сменный отчёт оператора с производственными показателями."""

    __tablename__ = "shift_reports"

    id = db.Column(db.Integer, primary_key=True)
    date = db.Column(db.Date, nullable=False)
    shift_type = db.Column(db.String(32), nullable=False)
    operator_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    line_id = db.Column(db.Integer, db.ForeignKey("production_lines.id"), nullable=False)
    planned_quantity = db.Column(db.Integer, nullable=False, default=0)
    actual_quantity = db.Column(db.Integer, nullable=False, default=0)
    defect_quantity = db.Column(db.Integer, nullable=False, default=0)
    downtime_minutes = db.Column(db.Integer, nullable=False, default=0)
    downtime_reason = db.Column(db.String(128))
    accidents_count = db.Column(db.Integer, nullable=False, default=0)
    comment = db.Column(db.Text)
    status = db.Column(db.String(32), nullable=False, default="Черновик")
    # Время создаётся в UTC, чтобы оно не зависело от часового пояса сервера.
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(
        db.DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    # Детальные аварии удаляются вместе с отчётом, потому что без отчёта они
    # теряют контекст смены.
    accidents = db.relationship(
        "Accident",
        backref="shift_report",
        lazy="dynamic",
        cascade="all, delete-orphan",
    )

    def plan_completion_percent(self):
        """Процент выполнения плана (0–100+), либо None при нулевом плане."""
        if not self.planned_quantity:
            return None
        return (self.actual_quantity / self.planned_quantity) * 100

    def good_quantity(self):
        """Годная продукция."""
        return max(0, self.actual_quantity - self.defect_quantity)

    def defect_percent(self):
        """Процент брака от фактического выпуска, либо None при нулевом факте."""
        if not self.actual_quantity:
            return None
        return (self.defect_quantity / self.actual_quantity) * 100

    def effective_work_minutes(self):
        """Эффективное время работы (смена 480 мин минус простой)."""
        return max(0, 480 - (self.downtime_minutes or 0))

    def effective_hours(self):
        """Эффективное время работы в часах."""
        return self.effective_work_minutes() / 60

    def productivity_per_hour(self):
        """Производительность, шт./ч."""
        eh = self.effective_hours()
        if eh == 0:
            return None
        return self.actual_quantity / eh

    def warnings(self):
        """Текстовые предупреждения для карточки отчёта."""
        messages = []
        # Предупреждения вычисляются на лету из полей отчёта и не хранятся в БД.
        pc = self.plan_completion_percent()
        if pc is not None and pc < 80:
            messages.append("Внимание: план выполнен менее чем на 80%")
        dp = self.defect_percent()
        if dp is not None and dp > 5:
            messages.append("Внимание: высокий процент брака")
        if (self.downtime_minutes or 0) > 60:
            messages.append("Внимание: простой превысил 1 час")
        if self.accidents_count and self.accidents_count > 0:
            messages.append("Внимание: за смену были аварийные ситуации")
        return messages


class Accident(db.Model):
    """Детальная запись об аварийной ситуации внутри сменного отчёта."""

    __tablename__ = "accidents"

    id = db.Column(db.Integer, primary_key=True)
    # Каждая авария обязательно относится к конкретному сменному отчёту.
    shift_report_id = db.Column(
        db.Integer, db.ForeignKey("shift_reports.id"), nullable=False
    )
    # Оборудование может быть неизвестно или не выбрано, поэтому связь nullable.
    equipment_id = db.Column(db.Integer, db.ForeignKey("equipment.id"), nullable=True)
    accident_time = db.Column(db.DateTime, nullable=False)
    severity = db.Column(db.String(32), nullable=False)
    description = db.Column(db.Text)
    actions_taken = db.Column(db.Text)
