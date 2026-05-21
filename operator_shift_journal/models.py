"""Модели SQLAlchemy."""
from datetime import datetime, timezone

from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(128), nullable=False)
    username = db.Column(db.String(64), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(256), nullable=False)
    role = db.Column(db.String(32), nullable=False, default="operator")

    shift_reports = db.relationship("ShiftReport", backref="operator", lazy="dynamic")

    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)


class ProductionLine(db.Model):
    __tablename__ = "production_lines"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(128), nullable=False)
    description = db.Column(db.Text)
    location = db.Column(db.String(256))
    status = db.Column(db.String(64), nullable=False, default="работает")

    equipment = db.relationship(
        "Equipment", backref="line", lazy="dynamic", cascade="all, delete-orphan"
    )
    shift_reports = db.relationship("ShiftReport", backref="line", lazy="dynamic")


class Equipment(db.Model):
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

    accidents = db.relationship("Accident", backref="equipment", lazy="dynamic")


class ShiftReport(db.Model):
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
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(
        db.DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    accidents = db.relationship(
        "Accident",
        backref="shift_report",
        lazy="dynamic",
        cascade="all, delete-orphan",
    )

    def plan_completion_percent(self):
        """Процент выполнения плана (0–100+)."""
        if not self.planned_quantity:
            return None
        return (self.actual_quantity / self.planned_quantity) * 100

    def good_quantity(self):
        """Годная продукция."""
        return max(0, self.actual_quantity - self.defect_quantity)

    def defect_percent(self):
        """Процент брака от фактического выпуска."""
        if not self.actual_quantity:
            return None
        return (self.defect_quantity / self.actual_quantity) * 100

    def effective_work_minutes(self):
        """Эффективное время работы (смена 480 мин минус простой)."""
        return max(0, 480 - (self.downtime_minutes or 0))

    def effective_hours(self):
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
    __tablename__ = "accidents"

    id = db.Column(db.Integer, primary_key=True)
    shift_report_id = db.Column(
        db.Integer, db.ForeignKey("shift_reports.id"), nullable=False
    )
    equipment_id = db.Column(db.Integer, db.ForeignKey("equipment.id"), nullable=True)
    accident_time = db.Column(db.DateTime, nullable=False)
    severity = db.Column(db.String(32), nullable=False)
    description = db.Column(db.Text)
    actions_taken = db.Column(db.Text)
