# Vacancy Parser

A web app that collects job vacancies from [Habr Career](https://career.habr.com), stores them in SQLite and shows analytics: which skills, companies and cities appear most often, and what salaries are offered.

![Search page](docs/screenshot.png)

| Vacancies with filters | Analytics |
|---|---|
| ![Vacancies](docs/vacancies.png) | ![Analytics](docs/analytics.png) |

## Features

- **Search**: job title, skills, city, company, "remote only" and "with salary only". You choose how many pages to scan.
- **Rich vacancy cards**: company logo, salary, city, remote work, level (Junior/Middle/Senior), skills, publication date.
- **Filters and sorting** over saved vacancies: by text, city, company, skill; sort by date, salary or company.
- **Analytics**: top skills, companies, cities, levels, median salary, share of remote jobs.
- **CSV export** of the current list (opens correctly in Excel).
- **Search history** on the main page.
- Dark dashboard design with a sidebar, an SVG chart of publications by day (no JS libraries), works on mobile.

## How the parser works

1. It first asks the JSON API that Habr Career's own frontend uses. If the API is unavailable or changes, it falls back to parsing the HTML page.
2. It waits between pages (`PARSER_DELAY`, 1 second by default) and retries on errors with a growing pause, so the site isn't overloaded.
3. It stops at the last page instead of requesting empty pages.
4. Duplicates are skipped. Saved vacancies are updated instead of wiping the table on every search, so the database grows over time.
5. City and company filters are checked against the vacancy's location and company fields (not the title).

## Tech stack

- Python 3.12, Flask
- Requests + BeautifulSoup
- SQLite
- Docker, Docker Compose
- pytest

## Run with Docker

```bash
git clone https://github.com/LOSYASH7/vacancy-parser.git
cd vacancy-parser
docker compose up --build
```

Then open http://localhost:5000. The database is saved to `data/vacancies.db`.

## Run locally (without Docker)

```bash
python -m venv venv
source venv/bin/activate      # Windows: venv\Scripts\activate
pip install -r requirements.txt
flask --app app run           # or: python app.py
```

## Command-line version

```bash
python main.py "Python developer" --city Москва --pages 3 --remote
```

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

## Settings (environment variables)

| Variable | Default | Meaning |
|---|---|---|
| `DATABASE_PATH` | `data/vacancies.db` | where SQLite database is stored |
| `PARSER_DELAY` | `1.0` | pause between pages, seconds |
| `SECRET_KEY` | `dev-secret-change-me` | Flask secret key |
| `FLASK_DEBUG` | — | `1` turns on debug mode |

## Project structure

```
app.py             # Flask app: pages and routes
habr_parser.py     # parser: Habr Career API + HTML fallback
db.py              # SQLite: schema, saving, search, statistics
main.py            # command-line version
templates/         # HTML pages (Jinja2)
static/style.css   # styles
tests/             # pytest tests
docs/              # screenshots
```

## Plans

- [x] Export results to CSV
- [x] Charts on the analytics page
- [ ] Parse more job sites (hh.ru)
- [ ] Run searches in the background with a progress bar

## Author

Anatoly · [GitHub](https://github.com/LOSYASH7)
