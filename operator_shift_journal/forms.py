"""Формы WTForms."""
from flask_wtf import FlaskForm
from wtforms import (
    DateField,
    DateTimeLocalField,
    IntegerField,
    PasswordField,
    SelectField,
    StringField,
    SubmitField,
    TextAreaField,
)
from wtforms.validators import DataRequired, Length, NumberRange, Optional


# Наборы choices вынесены в константы, чтобы формы и шаблоны использовали
# одинаковые допустимые значения для смен, статусов и ролей.
SHIFT_TYPES = [
    ("Утренняя", "Утренняя"),
    ("Дневная", "Дневная"),
    ("Вечерняя", "Вечерняя"),
    ("Ночная", "Ночная"),
]

DOWNTIME_REASONS = [
    ("", "— не указано —"),
    ("Поломка оборудования", "Поломка оборудования"),
    ("Нет сырья", "Нет сырья"),
    ("Переналадка", "Переналадка"),
    ("Плановое обслуживание", "Плановое обслуживание"),
    ("Настройка датчиков", "Настройка датчиков"),
    ("Аварийная остановка", "Аварийная остановка"),
    ("Другая причина", "Другая причина"),
]

REPORT_STATUSES = [
    ("Черновик", "Черновик"),
    ("Отправлен", "Отправлен"),
    ("Проверен", "Проверен"),
    ("На доработку", "На доработку"),
    ("Закрыт", "Закрыт"),
]

LINE_STATUSES = [
    ("работает", "работает"),
    ("остановлена", "остановлена"),
    ("на обслуживании", "на обслуживании"),
]

USER_ROLES = [
    ("operator", "Оператор"),
    ("master", "Мастер"),
    ("admin", "Администратор"),
]

SEVERITY_LEVELS = [
    ("Низкий", "Низкий"),
    ("Средний", "Средний"),
    ("Высокий", "Высокий"),
    ("Критический", "Критический"),
]


class LoginForm(FlaskForm):
    """Форма входа: логин и пароль проверяются в маршруте login."""

    username = StringField("Имя пользователя", validators=[DataRequired(), Length(max=64)])
    password = PasswordField("Пароль", validators=[DataRequired()])
    submit = SubmitField("Войти")


class RegisterForm(FlaskForm):
    """Форма регистрации нового пользователя в учебном режиме приложения."""

    full_name = StringField("ФИО", validators=[DataRequired(), Length(max=128)])
    username = StringField("Имя пользователя", validators=[DataRequired(), Length(max=64)])
    password = PasswordField("Пароль", validators=[DataRequired(), Length(min=4)])
    role = SelectField("Роль", choices=USER_ROLES, validators=[DataRequired()])
    submit = SubmitField("Зарегистрироваться")


class ShiftReportForm(FlaskForm):
    """Основная форма создания и редактирования сменного отчёта."""

    # DateField ожидает строку YYYY-MM-DD, которую браузер отправляет из input date.
    date = DateField("Дата", validators=[DataRequired()], format="%Y-%m-%d")
    shift_type = SelectField("Тип смены", choices=SHIFT_TYPES, validators=[DataRequired()])
    # coerce=int превращает выбранное значение из HTML-строки в id линии.
    line_id = SelectField("Производственная линия", coerce=int, validators=[DataRequired()])
    planned_quantity = IntegerField(
        "План выпуска", validators=[DataRequired(), NumberRange(min=0)]
    )
    actual_quantity = IntegerField(
        "Фактический выпуск", validators=[DataRequired(), NumberRange(min=0)]
    )
    defect_quantity = IntegerField(
        "Количество брака", validators=[DataRequired(), NumberRange(min=0)]
    )
    downtime_minutes = IntegerField(
        # 1440 минут ограничивают простой пределами суток.
        "Простой, мин", validators=[DataRequired(), NumberRange(min=0, max=1440)]
    )
    downtime_reason = SelectField("Причина простоя", choices=DOWNTIME_REASONS)
    accidents_count = IntegerField(
        # Это сводное число может быть больше количества детальных записей аварий.
        "Количество аварий (сводно)", validators=[DataRequired(), NumberRange(min=0)]
    )
    comment = TextAreaField("Комментарий", validators=[Optional(), Length(max=4000)])
    status = SelectField("Статус отчёта", choices=REPORT_STATUSES, validators=[DataRequired()])
    submit = SubmitField("Сохранить")


class ShiftReportStatusForm(FlaskForm):
    """Узкая форма для смены статуса мастером или администратором."""

    status = SelectField("Новый статус", choices=REPORT_STATUSES, validators=[DataRequired()])
    submit = SubmitField("Обновить статус")


class ProductionLineForm(FlaskForm):
    """Форма справочника производственных линий."""

    name = StringField("Название", validators=[DataRequired(), Length(max=128)])
    description = TextAreaField("Описание", validators=[Optional(), Length(max=4000)])
    location = StringField("Расположение", validators=[Optional(), Length(max=256)])
    status = SelectField("Статус", choices=LINE_STATUSES, validators=[DataRequired()])
    submit = SubmitField("Сохранить")


class EquipmentForm(FlaskForm):
    """Форма справочника оборудования."""

    line_id = SelectField("Производственная линия", coerce=int, validators=[DataRequired()])
    name = StringField("Название", validators=[DataRequired(), Length(max=128)])
    equipment_type = StringField("Тип оборудования", validators=[Optional(), Length(max=128)])
    inventory_number = StringField("Инвентарный номер", validators=[Optional(), Length(max=64)])
    status = SelectField("Статус", choices=LINE_STATUSES, validators=[DataRequired()])
    last_service_date = DateField(
        # Поле необязательное, но если заполнено, должно прийти в формате input date.
        "Дата последнего обслуживания",
        validators=[Optional()],
        format="%Y-%m-%d",
    )
    submit = SubmitField("Сохранить")


class AccidentForm(FlaskForm):
    """Форма добавления аварийной ситуации в карточке сменного отчёта."""

    equipment_id = SelectField(
        "Оборудование",
        coerce=int,
        validators=[Optional()],
    )
    accident_time = DateTimeLocalField(
        # DateTimeLocalField соответствует HTML input datetime-local.
        "Время аварии",
        format="%Y-%m-%dT%H:%M",
        validators=[DataRequired()],
    )
    severity = SelectField("Уровень", choices=SEVERITY_LEVELS, validators=[DataRequired()])
    description = TextAreaField("Описание", validators=[Optional(), Length(max=4000)])
    actions_taken = TextAreaField("Принятые меры", validators=[Optional(), Length(max=4000)])
    submit = SubmitField("Добавить запись об аварии")
