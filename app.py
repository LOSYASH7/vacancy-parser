"""Веб-интерфейс парсера вакансий (Flask)."""
from __future__ import annotations

import csv
import io
import logging
import os

from flask import Flask, Response, flash, g, redirect, render_template, request, url_for

import db
from habr_parser import HabrParser, HabrUnavailable, SearchParams

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-secret-change-me")
app.config["PARSER_DELAY"] = float(os.environ.get("PARSER_DELAY", "1.0"))


def get_db():
    if "db" not in g:
        g.db = db.connect()
    return g.db


@app.teardown_appcontext
def close_db(exception=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


# Таблицы создаются при запуске приложения любым способом: flask run, python app.py, Docker
with app.app_context():
    db.init_db(get_db())


def _flag(name: str) -> bool:
    return request.values.get(name) in ("1", "on", "true")


def _filters_from_args() -> dict:
    return {
        "text": request.args.get("text", "").strip(),
        "city": request.args.get("city", "").strip(),
        "company": request.args.get("company", "").strip(),
        "skill": request.args.get("skill", "").strip(),
        "remote_only": _flag("remote_only"),
        "salary_only": _flag("salary_only"),
        "sort": request.args.get("sort", "new"),
    }


@app.template_filter("money")
def money(value):
    if value is None:
        return ""
    return f"{int(value):,}".replace(",", " ")


MONTHS = ["янв", "фев", "мар", "апр", "мая", "июн", "июл", "авг", "сен", "окт", "ноя", "дек"]


@app.template_filter("day")
def day_label(iso: str) -> str:
    """'2026-12-06' -> '6 дек'"""
    try:
        y, m, d = iso[:10].split("-")
        return f"{int(d)} {MONTHS[int(m) - 1]}"
    except (ValueError, IndexError):
        return iso


@app.template_global()
def area_chart(points, width=760, height=220, pad=8):
    """Готовит SVG-пути для плавного графика без JS-библиотек."""
    values = [v for _, v in points]
    if not values:
        return None
    top = max(max(values), 1)
    top = top + (-top % 4) or 4  # «красивый» максимум, делится на 4
    step = width / max(len(values) - 1, 1)
    xy = [(i * step, pad + (height - 2 * pad) * (1 - v / top)) for i, v in enumerate(values)]

    path = f"M{xy[0][0]:.1f},{xy[0][1]:.1f}"
    for i in range(len(xy) - 1):  # кривая Катмулла-Рома → кубические Безье
        p0 = xy[i - 1] if i else xy[i]
        p1, p2 = xy[i], xy[i + 1]
        p3 = xy[i + 2] if i + 2 < len(xy) else p2
        c1 = (p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6)
        c2 = (p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6)
        path += f" C{c1[0]:.1f},{c1[1]:.1f} {c2[0]:.1f},{c2[1]:.1f} {p2[0]:.1f},{p2[1]:.1f}"
    area = f"{path} L{xy[-1][0]:.1f},{height} L0,{height} Z"

    peak = max(range(len(values)), key=lambda i: values[i])
    every = max(len(points) // 6, 1)
    return {
        "width": width, "height": height, "line": path, "area": area,
        "ticks": [(round(top * k / 4), pad + (height - 2 * pad) * (1 - k / 4)) for k in range(5)],
        "labels": [(xy[i][0], points[i][0]) for i in range(0, len(points), every)],
        "peak": {"x": xy[peak][0], "y": xy[peak][1], "value": values[peak], "date": points[peak][0]},
    }


@app.route("/")
def index():
    conn = get_db()
    days = request.args.get("days", 30, type=int)
    days = days if days in (7, 14, 30, 90) else 30
    return render_template(
        "index.html",
        days=days,
        stats=db.stats(conn, days=days),
        searches=db.recent_searches(conn),
        latest=db.find_vacancies(conn, limit=8),
    )


@app.route("/search", methods=["POST"])
def search():
    job_title = request.form.get("job_title", "").strip()
    skills = request.form.get("skills", "").strip()
    try:
        max_pages = int(request.form.get("max_pages") or 5)
    except ValueError:
        max_pages = 5
    params = SearchParams(
        query=" ".join(x for x in (job_title, skills) if x),
        city=request.form.get("city", "").strip(),
        company=request.form.get("company", "").strip(),
        remote_only=_flag("remote_only"),
        salary_only=_flag("salary_only"),
        max_pages=max_pages,
    )
    if not (params.query or params.company):
        flash("Введите должность, навыки или компанию", "error")
        return redirect(url_for("index"))

    label = params.query or params.company
    if not params.query:
        params.query = params.company

    parser = HabrParser(delay=app.config["PARSER_DELAY"])
    try:
        found = parser.search(params)
    except HabrUnavailable:
        flash("Habr Career сейчас не отвечает. Проверьте интернет и попробуйте ещё раз.", "error")
        return redirect(url_for("index"))
    except Exception:  # сеть, изменение вёрстки и т.п. — не роняем страницу
        app.logger.exception("Ошибка парсинга")
        flash("Не получилось загрузить вакансии с Habr Career. Попробуйте ещё раз позже.", "error")
        return redirect(url_for("index"))

    conn = get_db()
    new_count = db.save_vacancies(conn, found, label)
    db.log_search(
        conn,
        label,
        {"city": params.city, "company": params.company, "remote_only": params.remote_only,
         "salary_only": params.salary_only},
        len(found),
        new_count,
    )
    if found:
        flash(f"Найдено вакансий: {len(found)}, из них новых: {new_count}", "success")
    else:
        flash("По этому запросу ничего не нашлось. Попробуйте убрать часть фильтров.", "error")
    return redirect(url_for("vacancies", query=label, city=params.city, company=params.company,
                            remote_only=int(params.remote_only), salary_only=int(params.salary_only)))


@app.route("/vacancies")
def vacancies():
    filters = _filters_from_args()
    query = request.args.get("query", "").strip()
    items = db.find_vacancies(get_db(), query=query, **filters)
    return render_template("vacancies.html", vacancies=items, filters=filters, query=query)


@app.route("/analytics")
def analytics():
    return render_template("analytics.html", stats=db.stats(get_db(), days=90))


@app.route("/export.csv")
def export_csv():
    items = db.find_vacancies(get_db(), query=request.args.get("query", "").strip(), **_filters_from_args())
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";")
    writer.writerow(["Должность", "Компания", "Город", "Удалённо", "Зарплата", "Уровень", "Навыки", "Дата", "Ссылка"])
    for v in items:
        writer.writerow([
            v["title"], v["company"], v["location"], "да" if v["remote"] else "", v["salary"],
            v["qualification"], ", ".join(v["skills"]), (v["published_at"] or "")[:10], v["link"],
        ])
    # BOM нужен, чтобы Excel правильно открыл кириллицу
    return Response(
        "﻿" + buf.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=vacancies.csv"},
    )


# Старые адреса продолжают работать
@app.route("/latest_vacancies")
def latest_vacancies():
    return redirect(url_for("vacancies"))


@app.route("/parsing_analysis")
def parsing_analysis():
    return redirect(url_for("analytics"))


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=os.environ.get("FLASK_DEBUG") == "1")
