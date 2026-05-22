"""Приложение Flask — электронный журнал смен оператора."""
from __future__ import annotations

import csv
from datetime import date, datetime, timedelta
from functools import wraps
from io import StringIO

from dotenv import load_dotenv
from flask import (
    Flask,
    Response,
    abort,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import (
    LoginManager,
    current_user,
    login_required,
    login_user,
    logout_user,
)
from flask_wtf.csrf import CSRFProtect
from sqlalchemy import func
from wtforms.validators import Optional as WTOptional

from config import Config
from forms import (
    AccidentForm,
    LoginForm,
    ProductionLineForm,
    RegisterForm,
    ShiftReportForm,
    ShiftReportStatusForm,
    EquipmentForm,
)
from models import Accident, Equipment, ProductionLine, ShiftReport, User, db

load_dotenv()

# Экземпляр Flask создаётся один раз на модуль. Дальше к нему подключаются:
# конфигурация, база данных, CSRF-защита и менеджер авторизации.
app = Flask(__name__)
app.config.from_object(Config)
db.init_app(app)
csrf = CSRFProtect(app)

# Flask-Login хранит id пользователя в сессии и на каждом запросе восстанавливает
# объект User через функцию load_user ниже.
login_manager = LoginManager(app)
login_manager.login_view = "login"
login_manager.login_message = "Пожалуйста, войдите для доступа к этой странице."
login_manager.login_message_category = "warning"


@login_manager.user_loader
def load_user(user_id):
    """Вернуть пользователя по id, который Flask-Login достал из сессии."""
    return db.session.get(User, int(user_id))


# --- Права доступа ---


def admin_required(f):
    """Декоратор для маршрутов, доступных только администратору."""
    @wraps(f)
    def wrapped(*args, **kwargs):
        # current_user может быть анонимным, поэтому сначала проверяем авторизацию,
        # а уже затем роль пользователя.
        if not current_user.is_authenticated or current_user.role != "admin":
            flash("Недостаточно прав (нужна роль администратора).", "danger")
            return redirect(url_for("index"))
        return f(*args, **kwargs)

    return wrapped


def master_or_admin(f):
    """Декоратор для действий, которые разрешены мастеру и администратору."""
    @wraps(f)
    def wrapped(*args, **kwargs):
        if not current_user.is_authenticated or current_user.role not in (
            "master",
            "admin",
        ):
            flash("Недостаточно прав (нужна роль мастера или администратора).", "danger")
            return redirect(url_for("index"))
        return f(*args, **kwargs)

    return wrapped


def operator_can_edit_report(report: ShiftReport) -> bool:
    """Проверить, может ли текущий пользователь менять содержимое отчёта."""
    # Администратор имеет полный доступ к отчётам.
    if current_user.role == "admin":
        return True
    # Мастер участвует в согласовании, но не редактирует производственные цифры.
    if current_user.role == "master":
        return False  # мастер меняет только статус отдельной формой
    # Оператор может редактировать только собственные отчёты.
    if report.operator_id != current_user.id:
        return False
    # После отправки/проверки/закрытия отчёт становится недоступен для правки.
    return report.status in ("Черновик", "На доработку")


def operator_can_delete_report(report: ShiftReport) -> bool:
    """Проверить, может ли текущий пользователь удалить сменный отчёт."""
    if current_user.role == "admin":
        return True
    # Удаление для неадминистраторов разрешено только операторам.
    if current_user.role != "operator":
        return False
    if report.operator_id != current_user.id:
        return False
    # Удалять можно только рабочие версии отчёта, которые ещё не приняты в процесс.
    return report.status in ("Черновик", "На доработку")


# --- Jinja helpers ---


@app.context_processor
def inject_helpers():
    """Добавить в каждый шаблон функции для выбора Bootstrap-классов."""
    def report_status_badge_class(status: str) -> str:
        """Преобразовать статус отчёта в цвет badge Bootstrap."""
        return {
            "Черновик": "secondary",
            "Отправлен": "primary",
            "Проверен": "success",
            "На доработку": "warning text-dark",
            "Закрыт": "dark",
        }.get(status, "secondary")

    def line_equipment_badge_class(status: str) -> str:
        """Преобразовать статус линии/оборудования в цвет badge Bootstrap."""
        return {
            "работает": "success",
            "остановлена": "danger",
            "на обслуживании": "warning text-dark",
        }.get(status, "secondary")

    return dict(
        report_status_badge_class=report_status_badge_class,
        line_equipment_badge_class=line_equipment_badge_class,
    )


# --- Авторизация ---


@app.route("/register", methods=["GET", "POST"])
def register():
    """Показать форму регистрации и создать нового пользователя после POST."""
    # Авторизованному пользователю регистрационная страница уже не нужна.
    if current_user.is_authenticated:
        return redirect(url_for("index"))
    form = RegisterForm()
    if form.validate_on_submit():
        # Логин должен быть уникальным: по нему пользователь входит в систему.
        if User.query.filter_by(username=form.username.data).first():
            flash("Пользователь с таким именем уже существует.", "danger")
        else:
            user = User(
                full_name=form.full_name.data,
                username=form.username.data.strip(),
                role=form.role.data,
            )
            # Пароль никогда не сохраняется открытым текстом, в БД попадает hash.
            user.set_password(form.password.data)
            db.session.add(user)
            db.session.commit()
            flash("Регистрация прошла успешно. Войдите в систему.", "success")
            return redirect(url_for("login"))
    return render_template("register.html", form=form)


@app.route("/login", methods=["GET", "POST"])
def login():
    """Авторизовать пользователя по логину и паролю."""
    if current_user.is_authenticated:
        return redirect(url_for("index"))
    form = LoginForm()
    if form.validate_on_submit():
        # strip() убирает случайные пробелы вокруг логина, чтобы вход был стабильнее.
        user = User.query.filter_by(username=form.username.data.strip()).first()
        if user and user.check_password(form.password.data):
            login_user(user)
            flash(f"Добро пожаловать, {user.full_name}!", "success")
            next_page = request.args.get("next")
            # Flask-Login передаёт next для возврата на исходную страницу.
            # Разрешаем только относительные URL, чтобы не сделать open redirect.
            if next_page and next_page.startswith("/"):
                return redirect(next_page)
            return redirect(url_for("index"))
        flash("Неверное имя пользователя или пароль.", "danger")
    return render_template("login.html", form=form)


@app.route("/logout")
@login_required
def logout():
    """Завершить пользовательскую сессию."""
    logout_user()
    flash("Вы вышли из системы.", "info")
    return redirect(url_for("login"))


# --- Главная ---


@app.route("/")
@login_required
def index():
    """Главная панель с краткими показателями за текущую дату."""
    today = date.today()
    q = ShiftReport.query.filter(ShiftReport.date == today)

    # Отдельные агрегаты считаются в базе, чтобы не загружать все отчёты в Python.
    report_count = q.count()
    total_actual = db.session.scalar(
        db.select(func.coalesce(func.sum(ShiftReport.actual_quantity), 0)).where(
            ShiftReport.date == today
        )
    )
    total_defect = db.session.scalar(
        db.select(func.coalesce(func.sum(ShiftReport.defect_quantity), 0)).where(
            ShiftReport.date == today
        )
    )
    total_downtime = db.session.scalar(
        db.select(func.coalesce(func.sum(ShiftReport.downtime_minutes), 0)).where(
            ShiftReport.date == today
        )
    )

    accidents_today = db.session.scalar(
        db.select(func.coalesce(func.sum(ShiftReport.accidents_count), 0)).where(
            ShiftReport.date == today
        )
    )

    # Последние записи показываются как быстрый вход в карточки отчётов.
    recent = (
        ShiftReport.query.order_by(ShiftReport.created_at.desc()).limit(5).all()
    )

    return render_template(
        "index.html",
        today=today,
        report_count=report_count,
        total_actual=int(total_actual or 0),
        total_defect=int(total_defect or 0),
        total_downtime=int(total_downtime or 0),
        accidents_today=int(accidents_today or 0),
        recent_reports=recent,
    )


# --- Сменные отчёты ---


def _apply_shift_filters(query):
    """Применить GET-фильтры со страницы списка отчётов к SQLAlchemy-запросу."""
    date_from = request.args.get("date_from")
    date_to = request.args.get("date_to")
    shift_type = request.args.get("shift_type")
    line_id = request.args.get("line_id", type=int)
    status = request.args.get("status")
    if date_from:
        try:
            # Дата приходит из input[type=date] в формате YYYY-MM-DD.
            df = datetime.strptime(date_from, "%Y-%m-%d").date()
            query = query.filter(ShiftReport.date >= df)
        except ValueError:
            # Некорректная дата просто игнорируется: список останется доступным.
            pass
    if date_to:
        try:
            dt = datetime.strptime(date_to, "%Y-%m-%d").date()
            query = query.filter(ShiftReport.date <= dt)
        except ValueError:
            pass
    if shift_type:
        query = query.filter(ShiftReport.shift_type == shift_type)
    if line_id:
        query = query.filter(ShiftReport.line_id == line_id)
    if status:
        query = query.filter(ShiftReport.status == status)
    return query


def _fill_line_choices(form, filter_line_id=None):
    """Заполнить выпадающий список производственных линий в форме отчёта."""
    lines = ProductionLine.query.order_by(ProductionLine.name).all()
    form.line_id.choices = [(l.id, l.name) for l in lines]


@app.route("/shifts")
@login_required
def shifts_list():
    """Показать таблицу сменных отчётов с фильтрацией по GET-параметрам."""
    # join нужен, чтобы связанные оператор и линия были доступны при сортировке
    # и выводе без дополнительных ручных запросов в шаблоне.
    query = ShiftReport.query.join(ShiftReport.operator).join(ShiftReport.line)
    query = _apply_shift_filters(query)
    reports = query.order_by(ShiftReport.date.desc(), ShiftReport.id.desc()).all()
    # Список линий нужен фильтру над таблицей.
    lines = ProductionLine.query.order_by(ProductionLine.name).all()
    return render_template(
        "shifts.html",
        reports=reports,
        lines=lines,
        filters=request.args,
    )


@app.route("/shifts/new", methods=["GET", "POST"])
@login_required
def shifts_new():
    """Создать новый сменный отчёт."""
    # Мастер проверяет отчёты, но не создаёт их: ввод данных оставлен оператору
    # и администратору.
    if current_user.role not in ("operator", "admin"):
        flash("Создавать отчёты могут операторы и администраторы.", "warning")
        return redirect(url_for("shifts_list"))

    form = ShiftReportForm()
    _fill_line_choices(form)
    if not form.line_id.choices:
        # Без производственной линии отчёт некуда привязать.
        flash("Сначала добавьте производственную линию (администратор).", "warning")
        return redirect(url_for("shifts_list"))

    if current_user.role == "operator":
        # Оператор не выбирает статус в шаблоне, поэтому валидатор обязательности
        # снимается, а значение ниже принудительно ставится в "Черновик".
        form.status.validators = [WTOptional()]

    if form.validate_on_submit():
        status_val = (
            form.status.data
            if current_user.role == "admin" and form.status.data
            else "Черновик"
        )
        # Все значения берутся из валидированной WTForms-формы; operator_id
        # проставляется из текущей сессии, а не из пользовательского ввода.
        report = ShiftReport(
            date=form.date.data,
            shift_type=form.shift_type.data,
            operator_id=current_user.id,
            line_id=form.line_id.data,
            planned_quantity=form.planned_quantity.data,
            actual_quantity=form.actual_quantity.data,
            defect_quantity=form.defect_quantity.data,
            downtime_minutes=form.downtime_minutes.data,
            downtime_reason=form.downtime_reason.data or None,
            accidents_count=form.accidents_count.data,
            comment=form.comment.data,
            status=status_val,
        )
        db.session.add(report)
        db.session.commit()
        flash("Сменный отчёт создан.", "success")
        return redirect(url_for("shifts_detail", id=report.id))

    return render_template("shift_form.html", form=form, title="Новый сменный отчёт")


@app.route("/shifts/<int:id>")
@login_required
def shifts_detail(id):
    """Открыть карточку одного сменного отчёта."""
    report = db.session.get(ShiftReport, id)
    if report is None:
        abort(404)
    # Форма смены статуса используется только мастером/администратором,
    # но подготавливается здесь вместе с остальными данными карточки.
    status_form = ShiftReportStatusForm()
    status_form.status.data = report.status
    equipment_for_line = Equipment.query.filter_by(line_id=report.line_id).all()

    acc_form = AccidentForm()
    # В аварийной записи оборудование можно не указывать, поэтому добавляется
    # специальный вариант с id 0, который при сохранении превращается в None.
    acc_form.equipment_id.choices = [(0, "— не указано —")] + [
        (e.id, f"{e.name} ({e.inventory_number or 'б/н'})") for e in equipment_for_line
    ]

    return render_template(
        "shift_detail.html",
        report=report,
        status_form=status_form,
        accident_form=acc_form,
        can_edit_content=operator_can_edit_report(report),
        can_delete=operator_can_delete_report(report),
        show_status_master=current_user.role in ("master", "admin"),
    )


@app.route("/shifts/<int:id>/edit", methods=["GET", "POST"])
@login_required
def shifts_edit(id):
    """Изменить содержимое существующего сменного отчёта."""
    report = db.session.get(ShiftReport, id)
    if report is None:
        abort(404)
    if not operator_can_edit_report(report) and current_user.role != "admin":
        flash("Редактирование недоступно.", "danger")
        return redirect(url_for("shifts_detail", id=id))

    form = ShiftReportForm(obj=report)
    _fill_line_choices(form)
    if current_user.role == "operator":
        # Как и при создании, оператор не управляет статусом напрямую.
        form.status.validators = [WTOptional()]

    if form.validate_on_submit():
        # Обновляем только поля отчёта, которые присутствуют в форме.
        report.date = form.date.data
        report.shift_type = form.shift_type.data
        report.line_id = form.line_id.data
        report.planned_quantity = form.planned_quantity.data
        report.actual_quantity = form.actual_quantity.data
        report.defect_quantity = form.defect_quantity.data
        report.downtime_minutes = form.downtime_minutes.data
        report.downtime_reason = form.downtime_reason.data or None
        report.accidents_count = form.accidents_count.data
        report.comment = form.comment.data
        if current_user.role == "admin" and form.status.data:
            # Администратор может исправить статус прямо из формы редактирования.
            report.status = form.status.data
        db.session.commit()
        flash("Отчёт сохранён.", "success")
        return redirect(url_for("shifts_detail", id=id))

    return render_template(
        "shift_form.html",
        form=form,
        title="Редактирование отчёта",
        report=report,
    )


@app.route("/shifts/<int:id>/status", methods=["POST"])
@login_required
@master_or_admin
def shifts_status(id):
    """Обновить только статус отчёта без изменения производственных данных."""
    report = db.session.get(ShiftReport, id)
    if report is None:
        abort(404)
    form = ShiftReportStatusForm()
    if form.validate_on_submit():
        # Это отдельный маршрут для мастера: он согласует отчёт, но не меняет цифры.
        report.status = form.status.data
        db.session.commit()
        flash("Статус отчёта обновлён.", "success")
    else:
        flash("Не удалось обновить статус.", "danger")
    return redirect(url_for("shifts_detail", id=id))


@app.route("/shifts/<int:id>/accident", methods=["POST"])
@login_required
def shifts_accident_add(id):
    """Добавить детальную запись об аварийной ситуации к отчёту."""
    report = db.session.get(ShiftReport, id)
    if report is None:
        abort(404)
    if not operator_can_edit_report(report) and current_user.role not in (
        "master",
        "admin",
    ):
        flash("Недостаточно прав для добавления аварии.", "danger")
        return redirect(url_for("shifts_detail", id=id))

    form = AccidentForm()
    # Допустимое оборудование ограничено линией текущего отчёта.
    equipment_for_line = Equipment.query.filter_by(line_id=report.line_id).all()
    form.equipment_id.choices = [(0, "— не указано —")] + [
        (e.id, e.name) for e in equipment_for_line
    ]

    if form.validate_on_submit():
        eq_id = form.equipment_id.data or None
        if eq_id == 0:
            eq_id = None
        # Детальная авария хранится отдельно от сводного счётчика в ShiftReport.
        acc = Accident(
            shift_report_id=report.id,
            equipment_id=eq_id,
            accident_time=form.accident_time.data,
            severity=form.severity.data,
            description=form.description.data,
            actions_taken=form.actions_taken.data,
        )
        db.session.add(acc)
        # flush выдаёт acc.id и отправляет INSERT в текущей транзакции, но commit
        # ещё не делает. После этого можно посчитать все аварии отчёта.
        db.session.flush()
        detail_cnt = Accident.query.filter_by(shift_report_id=report.id).count()
        # Сводное поле не уменьшаем, если оператор указал число больше детальных
        # записей: оно может отражать аварии без подробного журнала.
        report.accidents_count = max(report.accidents_count or 0, detail_cnt)
        db.session.commit()
        flash("Запись об аварии добавлена.", "success")
    else:
        for err in form.errors.values():
            flash(err[0] if err else "Ошибка формы аварии.", "danger")
    return redirect(url_for("shifts_detail", id=id))


@app.route("/shifts/<int:id>/delete", methods=["POST"])
@login_required
def shifts_delete(id):
    """Удалить отчёт, если права и статус это позволяют."""
    report = db.session.get(ShiftReport, id)
    if report is None:
        abort(404)
    if not operator_can_delete_report(report):
        flash("Удаление недоступно.", "danger")
        return redirect(url_for("shifts_detail", id=id))
    db.session.delete(report)
    db.session.commit()
    flash("Отчёт удалён.", "info")
    return redirect(url_for("shifts_list"))


# --- Линии ---


@app.route("/lines")
@login_required
def lines_list():
    """Показать справочник производственных линий."""
    lines = ProductionLine.query.order_by(ProductionLine.name).all()
    return render_template("lines.html", lines=lines)


@app.route("/lines/new", methods=["GET", "POST"])
@login_required
@admin_required
def lines_new():
    """Добавить производственную линию в справочник."""
    form = ProductionLineForm()
    if form.validate_on_submit():
        line = ProductionLine(
            name=form.name.data,
            description=form.description.data,
            location=form.location.data,
            status=form.status.data,
        )
        db.session.add(line)
        db.session.commit()
        flash("Производственная линия добавлена.", "success")
        return redirect(url_for("lines_list"))
    return render_template("line_form.html", form=form, title="Новая линия")


@app.route("/lines/<int:id>/edit", methods=["GET", "POST"])
@login_required
@admin_required
def lines_edit(id):
    """Отредактировать карточку производственной линии."""
    line = db.session.get(ProductionLine, id)
    if line is None:
        abort(404)
    form = ProductionLineForm(obj=line)
    if form.validate_on_submit():
        # populate_obj копирует одноимённые поля формы в модель SQLAlchemy.
        form.populate_obj(line)
        db.session.commit()
        flash("Линия обновлена.", "success")
        return redirect(url_for("lines_list"))
    return render_template("line_form.html", form=form, title="Редактирование линии")


@app.route("/lines/<int:id>/delete", methods=["POST"])
@login_required
@admin_required
def lines_delete(id):
    """Удалить линию, если на неё не ссылаются отчёты и оборудование."""
    line = db.session.get(ProductionLine, id)
    if line is None:
        abort(404)
    # Запрещаем удаление справочника, который уже участвует в истории отчётов.
    if ShiftReport.query.filter_by(line_id=id).first():
        flash("Нельзя удалить линию: есть связанные сменные отчёты.", "danger")
        return redirect(url_for("lines_list"))
    # Оборудование удаляется отдельно, чтобы администратор явно видел зависимость.
    if Equipment.query.filter_by(line_id=id).first():
        flash("Нельзя удалить линию: сначала удалите оборудование.", "danger")
        return redirect(url_for("lines_list"))
    db.session.delete(line)
    db.session.commit()
    flash("Линия удалена.", "info")
    return redirect(url_for("lines_list"))


# --- Оборуд ---


@app.route("/equipment")
@login_required
def equipment_list():
    """Показать справочник оборудования по производственным линиям."""
    items = Equipment.query.join(Equipment.line).order_by(
        ProductionLine.name, Equipment.name
    ).all()
    return render_template("equipment.html", items=items)


@app.route("/equipment/new", methods=["GET", "POST"])
@login_required
@admin_required
def equipment_new():
    """Добавить оборудование и привязать его к производственной линии."""
    form = EquipmentForm()
    lines = ProductionLine.query.order_by(ProductionLine.name).all()
    form.line_id.choices = [(l.id, l.name) for l in lines]
    if not form.line_id.choices:
        # Оборудование обязательно принадлежит линии, поэтому сначала нужен
        # хотя бы один справочник ProductionLine.
        flash("Сначала добавьте производственную линию.", "warning")
        return redirect(url_for("lines_new"))
    if form.validate_on_submit():
        eq = Equipment(
            line_id=form.line_id.data,
            name=form.name.data,
            equipment_type=form.equipment_type.data,
            inventory_number=form.inventory_number.data,
            status=form.status.data,
            last_service_date=form.last_service_date.data,
        )
        db.session.add(eq)
        db.session.commit()
        flash("Оборудование добавлено.", "success")
        return redirect(url_for("equipment_list"))
    return render_template("equipment_form.html", form=form, title="Новое оборудование")


@app.route("/equipment/<int:id>/edit", methods=["GET", "POST"])
@login_required
@admin_required
def equipment_edit(id):
    """Изменить данные оборудования."""
    eq = db.session.get(Equipment, id)
    if eq is None:
        abort(404)
    form = EquipmentForm(obj=eq)
    lines = ProductionLine.query.order_by(ProductionLine.name).all()
    form.line_id.choices = [(l.id, l.name) for l in lines]
    if form.validate_on_submit():
        form.populate_obj(eq)
        db.session.commit()
        flash("Оборудование обновлено.", "success")
        return redirect(url_for("equipment_list"))
    return render_template(
        "equipment_form.html",
        form=form,
        title="Редактирование оборудования",
        item=eq,
    )


@app.route("/equipment/<int:id>/delete", methods=["POST"])
@login_required
@admin_required
def equipment_delete(id):
    """Удалить оборудование, если по нему нет записей аварий."""
    eq = db.session.get(Equipment, id)
    if eq is None:
        abort(404)
    # Историю аварий сохраняем непротиворечивой: запись не должна ссылаться
    # на уже удалённое оборудование.
    if Accident.query.filter_by(equipment_id=id).first():
        flash("Нельзя удалить оборудование: есть записи об авариях.", "danger")
        return redirect(url_for("equipment_list"))
    db.session.delete(eq)
    db.session.commit()
    flash("Оборудование удалено.", "info")
    return redirect(url_for("equipment_list"))


# --- Отчёты и API графиков ---


@app.route("/reports")
@login_required
def reports_page():
    """Показать страницу статистики за последние 30 календарных дней."""
    # Сводка за последние 30 дней: сегодня плюс 29 дней назад.
    end = date.today()
    start = end - timedelta(days=29)
    q = ShiftReport.query.filter(
        ShiftReport.date >= start,
        ShiftReport.date <= end,
    )
    total_actual = db.session.scalar(
        db.select(func.coalesce(func.sum(ShiftReport.actual_quantity), 0)).where(
            ShiftReport.date >= start,
            ShiftReport.date <= end,
        )
    )
    total_defect = db.session.scalar(
        db.select(func.coalesce(func.sum(ShiftReport.defect_quantity), 0)).where(
            ShiftReport.date >= start,
            ShiftReport.date <= end,
        )
    )
    total_downtime = db.session.scalar(
        db.select(func.coalesce(func.sum(ShiftReport.downtime_minutes), 0)).where(
            ShiftReport.date >= start,
            ShiftReport.date <= end,
        )
    )
    report_count = q.count()
    return render_template(
        "reports.html",
        period_start=start,
        period_end=end,
        report_count=report_count,
        total_actual=int(total_actual or 0),
        total_defect=int(total_defect or 0),
        total_downtime=int(total_downtime or 0),
    )


def _chart_date_range():
    """Единый период для всех графиков на странице статистики."""
    end = date.today()
    start = end - timedelta(days=29)
    return start, end


@app.route("/api/charts/production")
@login_required
def api_chart_production():
    """JSON для графика фактического выпуска по датам."""
    start, end = _chart_date_range()
    rows = (
        db.session.execute(
            db.select(ShiftReport.date, func.sum(ShiftReport.actual_quantity))
            .where(ShiftReport.date >= start, ShiftReport.date <= end)
            .group_by(ShiftReport.date)
            .order_by(ShiftReport.date)
        )
        .all()
    )
    # Chart.js ожидает отдельный массив подписей и массив значений.
    labels = [r[0].isoformat() for r in rows]
    data = [int(r[1] or 0) for r in rows]
    return jsonify({"labels": labels, "datasets": [{"label": "Факт, шт.", "data": data}]})


@app.route("/api/charts/defects")
@login_required
def api_chart_defects():
    """JSON для графика количества брака по датам."""
    start, end = _chart_date_range()
    rows = (
        db.session.execute(
            db.select(ShiftReport.date, func.sum(ShiftReport.defect_quantity))
            .where(ShiftReport.date >= start, ShiftReport.date <= end)
            .group_by(ShiftReport.date)
            .order_by(ShiftReport.date)
        )
        .all()
    )
    labels = [r[0].isoformat() for r in rows]
    data = [int(r[1] or 0) for r in rows]
    return jsonify({"labels": labels, "datasets": [{"label": "Брак, шт.", "data": data}]})


@app.route("/api/charts/downtime")
@login_required
def api_chart_downtime():
    """JSON для графика минут простоя по датам."""
    start, end = _chart_date_range()
    rows = (
        db.session.execute(
            db.select(ShiftReport.date, func.sum(ShiftReport.downtime_minutes))
            .where(ShiftReport.date >= start, ShiftReport.date <= end)
            .group_by(ShiftReport.date)
            .order_by(ShiftReport.date)
        )
        .all()
    )
    labels = [r[0].isoformat() for r in rows]
    data = [int(r[1] or 0) for r in rows]
    return jsonify(
        {
            "labels": labels,
            "datasets": [{"label": "Простой, мин", "data": data}],
        }
    )


@app.route("/api/charts/downtime-reasons")
@login_required
def api_chart_downtime_reasons():
    """JSON для круговой диаграммы причин простоев."""
    start, end = _chart_date_range()
    rows = (
        db.session.execute(
            db.select(ShiftReport.downtime_reason, func.count())
            .where(
                ShiftReport.date >= start,
                ShiftReport.date <= end,
                ShiftReport.downtime_reason.isnot(None),
                ShiftReport.downtime_reason != "",
            )
            .group_by(ShiftReport.downtime_reason)
        )
        .all()
    )
    # Пустые причины исключаются на уровне SQL, но запасное значение оставлено
    # на случай будущих изменений в запросе или данных.
    labels = [r[0] or "Не указано" for r in rows]
    data = [int(r[1]) for r in rows]
    return jsonify({"labels": labels, "data": data})


# --- CSV ---


@app.route("/export/shifts.csv")
@login_required
def export_shifts_csv():
    """Сформировать CSV-файл со всеми сменными отчётами."""
    # StringIO позволяет собрать CSV в памяти и вернуть его как HTTP-ответ.
    output = StringIO()
    writer = csv.writer(output, delimiter=";")
    writer.writerow(
        [
            "Дата",
            "Смена",
            "Оператор",
            "Линия",
            "План",
            "Факт",
            "Брак",
            "Годная продукция",
            "Процент брака",
            "Простой",
            "Причина простоя",
            "Аварии",
            "Статус",
            "Комментарий",
        ]
    )
    query = ShiftReport.query.join(ShiftReport.operator).join(ShiftReport.line).order_by(
        ShiftReport.date.desc(), ShiftReport.id.desc()
    )
    for r in query:
        dperc = r.defect_percent()
        # Строка с запятой и «%» — иначе Excel принимает «3.14» за дату
        if dperc is None:
            dperc_cell = ""
        else:
            dperc_cell = f"{dperc:.2f}".replace(".", ",") + " %"
        writer.writerow(
            [
                r.date.isoformat(),
                r.shift_type,
                r.operator.full_name,
                r.line.name,
                r.planned_quantity,
                r.actual_quantity,
                r.defect_quantity,
                r.good_quantity(),
                dperc_cell,
                r.downtime_minutes,
                r.downtime_reason or "",
                r.accidents_count,
                r.status,
                (r.comment or "").replace("\n", " "),
            ]
        )
    # BOM помогает Excel корректно распознать UTF-8 с русскими заголовками.
    bom = "\ufeff"
    data = bom + output.getvalue()
    return Response(
        data,
        mimetype="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": "attachment; filename=shifts.csv",
        },
    )


# --- CLI ---


@app.cli.command("init-db")
def init_db_command():
    """Создать папку instance и таблицы БД."""
    import os

    # instance_path находится вне пакета приложения и подходит для SQLite-файла.
    os.makedirs(app.instance_path, exist_ok=True)
    db.create_all()
    print("База данных инициализирована.")


@app.cli.command("seed-db")
def seed_db_command():
    """Заполнить БД демонстрационными данными (очищает существующие записи)."""
    import os

    # Команда пересоздаёт таблицы целиком, поэтому её стоит запускать только
    # для учебной/демонстрационной базы.
    os.makedirs(app.instance_path, exist_ok=True)
    db.drop_all()
    db.create_all()

    # Демо-пользователи покрывают все роли, чтобы можно было проверить права.
    users_data = [
        ("Администратор Системы", "admin", "admin123", "admin"),
        ("Иванов Пётр Сергеевич", "master", "master123", "master"),
        ("Сидоров Алексей Николаевич", "operator", "operator123", "operator"),
    ]
    users = []
    for full, uname, pwd, role in users_data:
        u = User(full_name=full, username=uname, role=role)
        u.set_password(pwd)
        db.session.add(u)
        users.append(u)
    db.session.flush()

    lines_data = [
        ("Линия упаковки А", "Упаковка готовой продукции", "Цех 1", "работает"),
        ("Линия сборки B", "Сборка узлов", "Цех 2", "работает"),
        ("Контроль качества C", "Финальный контроль", "Цех 3", "на обслуживании"),
    ]
    lines = []
    for name, desc, loc, st in lines_data:
        # flush ниже нужен, чтобы у линий появились id до создания оборудования.
        ln = ProductionLine(
            name=name, description=desc, location=loc, status=st
        )
        db.session.add(ln)
        lines.append(ln)
    db.session.flush()

    equipment_specs = [
        (0, "Упаковочный автомат ПА-1", "автомат", "INV-1001", "работает"),
        (0, "Конвейер К-12", "транспорт", "INV-1002", "работает"),
        (1, "Робот-манипулятор R-7", "робот", "INV-2001", "работает"),
        (1, "Пресс П-3", "пресс", "INV-2002", "остановлена"),
        (1, "Тестер электрический", "измерение", "INV-2003", "работает"),
        (2, "Сортировочный стол", "участок", "INV-3001", "на обслуживании"),
        (2, "Датчик отклонений D-1", "датчик", "INV-3002", "работает"),
        (2, "Компрессор ЦК-4", "вспомогательное", "INV-3003", "работает"),
    ]
    eq_objs = []
    for lid, name, etype, inv, st in equipment_specs:
        # lid здесь индекс в списке lines, а в модель записывается реальный id БД.
        e = Equipment(
            line_id=lines[lid].id,
            name=name,
            equipment_type=etype,
            inventory_number=inv,
            status=st,
            last_service_date=date.today() - timedelta(days=30 * (1 + lid)),
        )
        db.session.add(e)
        eq_objs.append(e)
    db.session.flush()

    operator = next(u for u in users if u.username == "operator")
    shift_types = ["Утренняя", "Дневная", "Вечерняя", "Ночная"]
    reasons = [
        "Поломка оборудования",
        "Нет сырья",
        "Переналадка",
        "Плановое обслуживание",
        "Настройка датчиков",
        "Аварийная остановка",
        "Другая причина",
        "",
    ]
    statuses_cycle = [
        "Черновик",
        "Отправлен",
        "Проверен",
        "На доработку",
        "Закрыт",
    ]

    base = date.today() - timedelta(days=14)
    reports = []
    for i in range(10):
        # Даты и значения немного варьируются, чтобы графики и предупреждения
        # на карточке отчёта показывали разные сценарии.
        d = base + timedelta(days=i % 7 + (i // 7) * 2)
        if i == 0:
            d = date.today()
        sr = ShiftReport(
            date=d,
            shift_type=shift_types[i % len(shift_types)],
            operator_id=operator.id,
            line_id=lines[i % 3].id,
            planned_quantity=800 + i * 25,
            actual_quantity=720 + i * 20 + (20 if i % 3 == 0 else 0),
            defect_quantity=15 + i * 2,
            downtime_minutes=[0, 30, 45, 70, 90, 20, 15, 55, 120, 10][i],
            downtime_reason=reasons[i % len(reasons)] or None,
            accidents_count=1 if i in (2, 5, 8) else 0,
            comment=f"Автоматически сгенерированный отчёт #{i + 1}",
            status=statuses_cycle[i % len(statuses_cycle)],
        )
        db.session.add(sr)
        reports.append(sr)
    db.session.flush()

    # детальные аварии для части отчётов
    if reports:
        acc_times = [
            (2, 0, "Средний", "Сбой датчика положения", "Перезапуск линии"),
            (5, 3, "Высокий", "Заклинивание пресса", "Остановка, вызван механик"),
            (8, 6, "Низкий", "Ложная тревога", "Сброшено оператором"),
        ]
        for idx, eq_idx, sev, desc, act in acc_times:
            if idx < len(reports):
                a = Accident(
                    shift_report_id=reports[idx].id,
                    equipment_id=eq_objs[eq_idx].id,
                    accident_time=datetime.combine(
                        reports[idx].date, datetime.min.time(),
                    )
                    + timedelta(hours=2 + idx),
                    severity=sev,
                    description=desc,
                    actions_taken=act,
                )
                db.session.add(a)

    db.session.commit()
    print("База заполнена демо-данными (admin/master/operator).")
