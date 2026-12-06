import importlib

import pytest

from habr_parser import Vacancy


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test.db"))
    import db
    importlib.reload(db)
    import app as app_module
    importlib.reload(app_module)
    app_module.app.config["TESTING"] = True

    def fake_search(self, params):
        return [
            Vacancy(title="Python dev", link="https://career.habr.com/vacancies/1", company="Яндекс",
                    location="Москва", salary="от 200 000 ₽", salary_from=200000, currency="rur",
                    skills=["Python", "Django"]),
            Vacancy(title="Go dev", link="https://career.habr.com/vacancies/2", company="Ozon",
                    location="Казань", remote=True, skills=["Go"]),
        ]

    monkeypatch.setattr(app_module.HabrParser, "search", fake_search)
    return app_module.app.test_client()


def test_pages_open(client):
    for url in ("/", "/vacancies", "/analytics"):
        assert client.get(url).status_code == 200


def test_search_saves_and_filters(client):
    r = client.post("/search", data={"job_title": "developer"}, follow_redirects=True)
    assert r.status_code == 200
    body = r.get_data(as_text=True)
    assert "Python dev" in body and "Go dev" in body

    body = client.get("/vacancies?city=Казань").get_data(as_text=True)
    assert "Go dev" in body and "Python dev" not in body

    body = client.get("/analytics").get_data(as_text=True)
    assert "Django" in body

    csv = client.get("/export.csv").get_data(as_text=True)
    assert "Python dev" in csv


def test_search_requires_input(client):
    r = client.post("/search", data={}, follow_redirects=True)
    assert "Введите должность" in r.get_data(as_text=True)


def test_old_urls_redirect(client):
    assert client.get("/latest_vacancies").status_code == 302
    assert client.get("/parsing_analysis").status_code == 302


def test_dashboard_chart_ranges(client):
    client.post("/search", data={"job_title": "developer"})
    for days in (7, 14, 30, 90):
        body = client.get(f"/?days={days}").get_data(as_text=True)
        assert "<svg" in body and "Публикации вакансий" in body
