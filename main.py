"""Запуск парсера из командной строки.

Пример:
    python main.py "Python developer" --city Москва --pages 3
"""
import argparse
import logging

import db
from habr_parser import HabrParser, SearchParams


def main() -> None:
    ap = argparse.ArgumentParser(description="Парсер вакансий с Habr Career")
    ap.add_argument("query", help="что искать, например 'Python developer'")
    ap.add_argument("--city", default="", help="город, например Москва")
    ap.add_argument("--company", default="", help="название компании")
    ap.add_argument("--remote", action="store_true", help="только удалённая работа")
    ap.add_argument("--salary", action="store_true", help="только с указанной зарплатой")
    ap.add_argument("--pages", type=int, default=5, help="сколько страниц смотреть (по умолчанию 5)")
    ap.add_argument("--delay", type=float, default=1.0, help="пауза между страницами, сек")
    args = ap.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    params = SearchParams(args.query, args.city, args.company, args.remote, args.salary, args.pages)
    vacancies = HabrParser(delay=args.delay).search(params)

    conn = db.connect()
    db.init_db(conn)
    new_count = db.save_vacancies(conn, vacancies, args.query)
    db.log_search(conn, args.query, {"city": args.city, "company": args.company}, len(vacancies), new_count)

    for v in vacancies:
        salary = f" · {v.salary}" if v.salary else ""
        print(f"• {v.title} — {v.company} ({v.location or 'город не указан'}){salary}\n  {v.link}")
    print(f"\nВсего: {len(vacancies)}, новых: {new_count}. База: {db.DATABASE}")


if __name__ == "__main__":
    main()
