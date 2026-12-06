"""Работа с базой SQLite."""
from __future__ import annotations

import json
import os
import sqlite3
from collections import Counter, defaultdict
from datetime import date, timedelta

from habr_parser import Vacancy, now_iso

DATABASE = os.environ.get("DATABASE_PATH", "data/vacancies.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS vacancies (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    link          TEXT UNIQUE NOT NULL,
    title         TEXT NOT NULL,
    company       TEXT,
    company_logo  TEXT,
    location      TEXT,
    remote        INTEGER DEFAULT 0,
    salary        TEXT,
    salary_from   INTEGER,
    salary_to     INTEGER,
    currency      TEXT,
    qualification TEXT,
    skills        TEXT,          -- JSON-список
    published_at  TEXT,
    search_query  TEXT,
    first_seen    TEXT,
    parsed_at     TEXT
);
CREATE INDEX IF NOT EXISTS idx_vacancies_parsed_at ON vacancies(parsed_at);

CREATE TABLE IF NOT EXISTS searches (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    query       TEXT,
    filters     TEXT,
    found       INTEGER,
    new_count   INTEGER,
    created_at  TEXT
);
"""


def connect(path: str | None = None) -> sqlite3.Connection:
    path = path or DATABASE
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.commit()


def save_vacancies(conn: sqlite3.Connection, vacancies: list[Vacancy], query: str) -> int:
    """Добавляет новые вакансии и обновляет старые. Возвращает число новых."""
    now = now_iso()
    new_count = 0
    for v in vacancies:
        exists = conn.execute("SELECT 1 FROM vacancies WHERE link = ?", (v.link,)).fetchone()
        if not exists:
            new_count += 1
        conn.execute(
            """
            INSERT INTO vacancies (link, title, company, company_logo, location, remote, salary,
                salary_from, salary_to, currency, qualification, skills, published_at,
                search_query, first_seen, parsed_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(link) DO UPDATE SET
                title=excluded.title, company=excluded.company, company_logo=excluded.company_logo,
                location=excluded.location, remote=excluded.remote, salary=excluded.salary,
                salary_from=excluded.salary_from, salary_to=excluded.salary_to,
                currency=excluded.currency, qualification=excluded.qualification,
                skills=excluded.skills, published_at=excluded.published_at,
                search_query=excluded.search_query, parsed_at=excluded.parsed_at
            """,
            (
                v.link, v.title, v.company, v.company_logo, v.location, int(v.remote), v.salary,
                v.salary_from, v.salary_to, v.currency, v.qualification,
                json.dumps(v.skills, ensure_ascii=False), v.published_at, query, now, now,
            ),
        )
    conn.commit()
    return new_count


def log_search(conn: sqlite3.Connection, query: str, filters: dict, found: int, new_count: int) -> None:
    conn.execute(
        "INSERT INTO searches (query, filters, found, new_count, created_at) VALUES (?, ?, ?, ?, ?)",
        (query, json.dumps(filters, ensure_ascii=False), found, new_count, now_iso()),
    )
    conn.commit()


def _row_to_dict(row: sqlite3.Row) -> dict:
    d = dict(row)
    d["skills"] = json.loads(d["skills"] or "[]")
    d["remote"] = bool(d["remote"])
    return d


def find_vacancies(
    conn: sqlite3.Connection,
    query: str = "",
    text: str = "",
    city: str = "",
    company: str = "",
    skill: str = "",
    remote_only: bool = False,
    salary_only: bool = False,
    sort: str = "new",
    limit: int | None = None,
) -> list[dict]:
    sql = "SELECT * FROM vacancies WHERE 1=1"
    params: list = []
    if query:
        sql += " AND search_query = ?"
        params.append(query)
    if text:
        sql += " AND (title LIKE ? OR skills LIKE ?)"
        params += [f"%{text}%", f"%{text}%"]
    if city:
        sql += " AND location LIKE ?"  # раньше город искался в названии — исправлено
        params.append(f"%{city}%")
    if company:
        sql += " AND company LIKE ?"
        params.append(f"%{company}%")
    if skill:
        sql += " AND skills LIKE ?"
        params.append(f"%{skill}%")
    if remote_only:
        sql += " AND remote = 1"
    if salary_only:
        sql += " AND (salary_from IS NOT NULL OR salary_to IS NOT NULL)"

    order = {
        "new": "COALESCE(published_at, parsed_at) DESC",
        "salary": "COALESCE(salary_to, salary_from, 0) DESC",
        "company": "company COLLATE NOCASE ASC",
    }.get(sort, "parsed_at DESC")
    sql += f" ORDER BY {order}"
    if limit:
        sql += " LIMIT ?"
        params.append(limit)
    return [_row_to_dict(r) for r in conn.execute(sql, params).fetchall()]


def recent_searches(conn: sqlite3.Connection, limit: int = 5) -> list[dict]:
    rows = conn.execute("SELECT * FROM searches ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def stats(conn: sqlite3.Connection, days: int = 30) -> dict:
    rows = [_row_to_dict(r) for r in conn.execute("SELECT * FROM vacancies").fetchall()]
    skills = Counter(s for r in rows for s in r["skills"])
    companies = Counter(r["company"] for r in rows if r["company"])
    cities = Counter(
        c.strip() for r in rows for c in (r["location"] or "").split(",") if c.strip()
    )
    levels = Counter(r["qualification"] for r in rows if r["qualification"])
    rub = [
        (r["salary_from"] or r["salary_to"], r["salary_to"] or r["salary_from"])
        for r in rows
        if r["currency"] in ("rur", "RUR", "₽", "") and (r["salary_from"] or r["salary_to"])
    ]
    mids = sorted((lo + hi) / 2 for lo, hi in rub)
    median = mids[len(mids) // 2] if mids else None
    # Сколько вакансий опубликовано по дням (для графика)
    per_day = Counter((r["published_at"] or r["parsed_at"] or "")[:10] for r in rows)
    end = date.today()
    by_day = [((end - timedelta(days=i)).isoformat(), 0) for i in range(days - 1, -1, -1)]
    by_day = [(d, per_day.get(d, 0)) for d, _ in by_day]
    week_ago = (end - timedelta(days=7)).isoformat()

    # Медианная зарплата по компаниям
    by_company = defaultdict(list)
    for r in rows:
        if r["company"] and (r["salary_from"] or r["salary_to"]):
            by_company[r["company"]].append(((r["salary_from"] or r["salary_to"]) + (r["salary_to"] or r["salary_from"])) / 2)
    company_salary = {c: sorted(v)[len(v) // 2] for c, v in by_company.items()}

    return {
        "total": len(rows),
        "new_week": sum(1 for r in rows if (r["published_at"] or r["parsed_at"] or "")[:10] >= week_ago),
        "by_day": by_day,
        "company_salary": company_salary,
        "with_salary": sum(1 for r in rows if r["salary_from"] or r["salary_to"]),
        "remote": sum(1 for r in rows if r["remote"]),
        "companies_count": len(companies),
        "median_salary": median,
        "top_skills": skills.most_common(15),
        "top_companies": companies.most_common(10),
        "top_cities": cities.most_common(10),
        "levels": levels.most_common(),
    }
