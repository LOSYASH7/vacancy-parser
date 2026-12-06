"""Парсер вакансий с Habr Career.

Сначала пробуем JSON-API, которым пользуется сам сайт (быстро и надёжно).
Если API недоступно или поменялось, разбираем обычную HTML-страницу.
Между страницами делаем паузу, чтобы не нагружать сайт и не получить бан.
"""
from __future__ import annotations

import logging
import os
import re
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

log = logging.getLogger(__name__)

BASE_URL = os.environ.get("HABR_BASE_URL", "https://career.habr.com")
API_URL = f"{BASE_URL}/api/frontend/vacancies"
HTML_URL = f"{BASE_URL}/vacancies"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
    ),
    "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8",
}


class HabrUnavailable(Exception):
    """Сайт не ответил (нет сети, блокировка, ошибка сервера)."""


@dataclass
class Vacancy:
    title: str
    link: str
    company: str = ""
    company_logo: str = ""
    location: str = ""
    remote: bool = False
    salary: str = ""
    salary_from: int | None = None
    salary_to: int | None = None
    currency: str = ""
    qualification: str = ""
    skills: list[str] = field(default_factory=list)
    published_at: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class SearchParams:
    query: str = ""
    city: str = ""
    company: str = ""
    remote_only: bool = False
    salary_only: bool = False
    max_pages: int = 5


# ---------- вспомогательные функции ----------

def _clean(text: str | None) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _parse_salary_text(text: str) -> tuple[int | None, int | None, str]:
    """'от 150 000 до 250 000 ₽' -> (150000, 250000, '₽')."""
    text = _clean(text).replace(" ", " ").replace("\xa0", " ")
    if not text:
        return None, None, ""
    currency = ""
    for sign in ("₽", "$", "€", "₸", "руб", "RUR", "USD", "EUR"):
        if sign in text:
            currency = "₽" if sign in ("руб", "RUR") else sign
            break
    numbers = [int(n.replace(" ", "")) for n in re.findall(r"\d[\d ]*\d|\d", text)]
    low = high = None
    if "от" in text and "до" in text and len(numbers) >= 2:
        low, high = numbers[0], numbers[1]
    elif "до" in text and numbers:
        high = numbers[0]
    elif numbers:
        low = numbers[0]
        if len(numbers) > 1:
            high = numbers[1]
    return low, high, currency


def matches(v: Vacancy, params: SearchParams) -> bool:
    """Фильтры, которые нельзя передать сайту напрямую."""
    if params.city:
        city = params.city.lower()
        if city not in v.location.lower() and not (v.remote and "удал" in city):
            return False
    if params.company and params.company.lower() not in v.company.lower():
        return False
    if params.remote_only and not v.remote:
        return False
    if params.salary_only and not (v.salary_from or v.salary_to):
        return False
    return True


# ---------- разбор ответа API ----------

def parse_api_item(item: dict) -> Vacancy:
    company = item.get("company") or {}
    salary = item.get("salary") or {}
    locations = item.get("locations") or []
    published = item.get("publishedDate") or {}
    qualification = item.get("salaryQualification") or {}
    return Vacancy(
        title=_clean(item.get("title")),
        link=urljoin(BASE_URL, item.get("href") or ""),
        company=_clean(company.get("title")),
        company_logo=company.get("logoUrl") or "",
        location=", ".join(_clean(loc.get("title")) for loc in locations if loc.get("title")),
        remote=bool(item.get("remoteWork")),
        salary=_clean(salary.get("formatted")),
        salary_from=salary.get("from"),
        salary_to=salary.get("to"),
        currency=salary.get("currency") or "",
        qualification=_clean(qualification.get("title")),
        skills=[_clean(s.get("title")) for s in item.get("skills") or [] if s.get("title")],
        published_at=published.get("date") or "",
    )


# ---------- разбор HTML (запасной вариант) ----------

def parse_html_card(card) -> Vacancy | None:
    title_link = card.select_one("a.vacancy-card__title-link") or card.select_one(
        ".vacancy-card__title a[href]"
    )
    if not title_link:
        return None

    company_el = card.select_one(".vacancy-card__company-title") or card.select_one(
        ".vacancy-card__company"
    )
    logo_el = card.select_one(".vacancy-card__icon")
    salary_el = card.select_one(".vacancy-card__salary")
    skills_el = card.select_one(".vacancy-card__skills")
    meta_el = card.select_one(".vacancy-card__meta")
    time_el = card.select_one("time[datetime]")

    # Локации на сайте — ссылки с city_id внутри блока meta
    location_parts: list[str] = []
    remote = False
    if meta_el:
        location_parts = [_clean(a.get_text()) for a in meta_el.select('a[href*="city_id"]')]
        meta_text = meta_el.get_text(" ").lower()
        remote = "удал" in meta_text
        if not location_parts:
            first = _clean(meta_el.get_text(" ").split("•")[0])
            if first and "удал" not in first.lower():
                location_parts = [first]

    skills: list[str] = []
    qualification = ""
    if skills_el:
        nodes = skills_el.select("a") or skills_el.select("span.preserve-line")
        items = list(dict.fromkeys(_clean(x.get_text()) for x in nodes))
        items = [x for x in items if x and x != "•"]
        if not items:
            items = [_clean(x) for x in skills_el.get_text("•").split("•") if _clean(x)]
        # Первый элемент часто — квалификация (Junior/Middle/…)
        if items and re.search(r"\((Intern|Junior|Middle|Senior|Lead)\)", items[0]):
            qualification = items.pop(0)
        skills = items

    salary = _clean(salary_el.get_text(" ")) if salary_el else ""
    low, high, currency = _parse_salary_text(salary)

    return Vacancy(
        title=_clean(title_link.get_text()),
        link=urljoin(BASE_URL, title_link["href"]),
        company=_clean(company_el.get_text()) if company_el else "",
        company_logo=logo_el.get("src", "") if logo_el else "",
        location=", ".join(dict.fromkeys(location_parts)),
        remote=remote,
        salary=salary,
        salary_from=low,
        salary_to=high,
        currency=currency,
        qualification=qualification,
        skills=skills,
        published_at=time_el["datetime"] if time_el else "",
    )


def parse_html_page(html: str) -> list[Vacancy]:
    soup = BeautifulSoup(html, "html.parser")
    result = []
    for card in soup.select("div.vacancy-card"):
        v = parse_html_card(card)
        if v:
            result.append(v)
    return result


# ---------- сам парсер ----------

class HabrParser:
    def __init__(self, delay: float = 1.0, timeout: float = 15, session: requests.Session | None = None):
        self.delay = delay
        self.timeout = timeout
        self.session = session or requests.Session()
        self.session.headers.update(HEADERS)
        self.use_api = True

    def _get(self, url: str, params: dict, attempts: int = 3) -> requests.Response | None:
        for attempt in range(1, attempts + 1):
            try:
                resp = self.session.get(url, params=params, timeout=self.timeout)
                if resp.status_code == 200:
                    return resp
                if resp.status_code in (429, 500, 502, 503, 504):
                    log.warning("HTTP %s, попытка %s/%s", resp.status_code, attempt, attempts)
                    if attempt < attempts:
                        time.sleep(self.delay * 2 * attempt)
                    continue
                log.warning("HTTP %s для %s", resp.status_code, resp.url)
                return None
            except requests.RequestException as exc:
                log.warning("Ошибка сети (%s), попытка %s/%s", exc, attempt, attempts)
                if attempt < attempts:
                    time.sleep(self.delay * 2 * attempt)
        return None

    def fetch_page(self, query: str, page: int, remote_only: bool) -> tuple[list[Vacancy] | None, int | None]:
        """Возвращает вакансии со страницы и (если известно) общее число страниц.

        None вместо списка значит, что сайт не ответил.
        """
        params = {"q": query, "type": "all", "page": page}
        if remote_only:
            params["remote"] = "true"

        if self.use_api:
            resp = self._get(API_URL, {**params, "per_page": 25})
            if resp is not None:
                try:
                    data = resp.json()
                    items = data["list"]
                    total_pages = (data.get("meta") or {}).get("totalPages")
                    return [parse_api_item(i) for i in items], total_pages
                except (ValueError, KeyError, TypeError):
                    log.info("API ответило неожиданно, переключаюсь на HTML")
            self.use_api = False

        resp = self._get(HTML_URL, params)
        if resp is None:
            return None, None
        return parse_html_page(resp.text), None

    def search(self, params: SearchParams) -> list[Vacancy]:
        seen: set[str] = set()
        found: list[Vacancy] = []
        max_pages = max(1, min(params.max_pages, 50))

        for page in range(1, max_pages + 1):
            vacancies, total_pages = self.fetch_page(params.query, page, params.remote_only)
            if vacancies is None and page == 1:
                raise HabrUnavailable("Habr Career не отвечает")
            if not vacancies:
                break
            for v in vacancies:
                if v.link in seen:
                    continue
                seen.add(v.link)
                if matches(v, params):
                    found.append(v)
            log.info("Страница %s: %s вакансий, подходит всего %s", page, len(vacancies), len(found))
            if total_pages is not None and page >= total_pages:
                break
            if page < max_pages:
                time.sleep(self.delay)  # пауза между страницами
        return found


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
