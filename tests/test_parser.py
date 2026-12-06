from habr_parser import (
    HabrParser, SearchParams, Vacancy, _parse_salary_text, matches, parse_api_item, parse_html_page,
)

API_ITEM = {
    "href": "/vacancies/1000123",
    "title": "Python-разработчик",
    "company": {"title": "Яндекс", "logoUrl": "https://example.com/logo.png"},
    "salary": {"from": 200000, "to": 300000, "currency": "rur", "formatted": "от 200 000 до 300 000 ₽"},
    "locations": [{"title": "Москва"}, {"title": "Санкт-Петербург"}],
    "remoteWork": True,
    "salaryQualification": {"title": "Средний (Middle)"},
    "skills": [{"title": "Python"}, {"title": "Django"}],
    "publishedDate": {"date": "2026-12-01T10:00:00+03:00"},
}

HTML = """
<div class="vacancy-card">
  <img class="vacancy-card__icon" src="https://example.com/l.png">
  <div class="vacancy-card__date"><time datetime="2026-12-02T09:00:00+03:00">2 декабря</time></div>
  <div class="vacancy-card__title"><a class="vacancy-card__title-link" href="/vacancies/1000555">Backend developer</a></div>
  <div class="vacancy-card__company-title"><a href="/companies/x">Ozon</a></div>
  <div class="vacancy-card__meta">
    <a href="/vacancies?city_id=678">Москва</a> • <span>Можно удалённо</span> • <span>Полный рабочий день</span>
  </div>
  <div class="vacancy-card__salary"><div class="basic-salary">от 150 000 ₽</div></div>
  <div class="vacancy-card__skills">
    <span class="preserve-line"><a href="#">Старший (Senior)</a></span>
    <span class="preserve-line"><a href="#">Go</a></span>
    <span class="preserve-line"><a href="#">PostgreSQL</a></span>
  </div>
</div>
<div class="vacancy-card"><div class="vacancy-card__title">без ссылки</div></div>
"""


def test_parse_api_item():
    v = parse_api_item(API_ITEM)
    assert v.link == "https://career.habr.com/vacancies/1000123"
    assert v.company == "Яндекс"
    assert v.location == "Москва, Санкт-Петербург"
    assert v.remote is True
    assert v.salary_from == 200000 and v.salary_to == 300000
    assert v.skills == ["Python", "Django"]
    assert v.qualification == "Средний (Middle)"


def test_parse_html_page():
    items = parse_html_page(HTML)
    assert len(items) == 1  # карточка без ссылки пропускается, а не падает
    v = items[0]
    assert v.title == "Backend developer"
    assert v.company == "Ozon"
    assert v.location == "Москва"
    assert v.remote is True
    assert v.salary_from == 150000 and v.salary_to is None
    assert v.qualification == "Старший (Senior)"
    assert v.skills == ["Go", "PostgreSQL"]
    assert v.published_at.startswith("2026-12-02")


def test_salary_text():
    assert _parse_salary_text("от 100 000 до 200 000 ₽") == (100000, 200000, "₽")
    assert _parse_salary_text("до 3 000 $") == (None, 3000, "$")
    assert _parse_salary_text("") == (None, None, "")


def test_city_filter_uses_location_not_title():
    v = Vacancy(title="Разработчик в Москве", link="x", location="Казань")
    assert not matches(v, SearchParams(city="Москва"))
    assert matches(v, SearchParams(city="казань"))


class FakeResponse:
    def __init__(self, data, status=200):
        self._data, self.status_code, self.text, self.url = data, status, "", "fake"

    def json(self):
        return self._data


class FakeSession:
    def __init__(self, pages):
        self.pages, self.headers, self.calls = pages, {}, 0

    def get(self, url, params, timeout):
        self.calls += 1
        page = params["page"]
        items = self.pages[page - 1] if page <= len(self.pages) else []
        return FakeResponse({"list": items, "meta": {"totalPages": len(self.pages)}})


def test_search_paginates_dedups_and_stops(monkeypatch):
    sleeps = []
    monkeypatch.setattr("habr_parser.time.sleep", lambda s: sleeps.append(s))
    other = {**API_ITEM, "href": "/vacancies/2", "locations": [{"title": "Казань"}], "remoteWork": False}
    session = FakeSession([[API_ITEM, other], [API_ITEM]])  # дубль на второй странице
    found = HabrParser(delay=0.5, session=session).search(SearchParams(query="python", max_pages=10))
    assert [v.link for v in found] == [
        "https://career.habr.com/vacancies/1000123", "https://career.habr.com/vacancies/2",
    ]
    assert session.calls == 2  # дальше totalPages не идём
    assert sleeps == [0.5]     # пауза между страницами


def test_search_with_city(monkeypatch):
    monkeypatch.setattr("habr_parser.time.sleep", lambda s: None)
    other = {**API_ITEM, "href": "/vacancies/2", "locations": [{"title": "Казань"}]}
    found = HabrParser(session=FakeSession([[API_ITEM, other]])).search(SearchParams(query="python", city="Казань"))
    assert [v.location for v in found] == ["Казань"]


def test_site_unavailable_raises(monkeypatch):
    import pytest
    import requests
    from habr_parser import HabrUnavailable

    monkeypatch.setattr("habr_parser.time.sleep", lambda s: None)

    class DeadSession:
        headers = {}

        def get(self, *a, **kw):
            raise requests.ConnectionError("нет сети")

    with pytest.raises(HabrUnavailable):
        HabrParser(session=DeadSession()).search(SearchParams(query="python"))
