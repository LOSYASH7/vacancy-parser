# Vacancy Parser

A small web app that collects job vacancies from [Habr Career](https://career.habr.com), stores them in SQLite and shows simple analytics: which companies and positions appear most often.

![Screenshot of the search page](docs/screenshot.png)
<!-- Add a screenshot: save it as docs/screenshot.png -->

## Features

- **Search**: enter a job title, skills, city or company and the app parses all matching vacancies.
- **Filter**: narrow down the saved results without parsing again.
- **Latest vacancies**: the 10 most recently parsed vacancies.
- **Analytics**: number of vacancies by company and by job title.

## Tech stack

- Python 3, Flask
- Requests + BeautifulSoup (web scraping)
- SQLite
- Docker, Docker Compose

## Run with Docker

```bash
git clone https://github.com/LOSYASH7/vacancy-parser.git
cd vacancy-parser
docker compose up --build
```

Then open http://localhost:5000 in your browser.

## Run locally (without Docker)

```bash
python -m venv venv
source venv/bin/activate      # Windows: venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

## Project structure

```
app.py            # Flask app: routes, parsing, database
main.py           # Command-line version of the parser
templates/        # HTML pages
Dockerfile
docker-compose.yml
requirements.txt
```

## How it works

1. The app builds a search URL from your query and goes through result pages one by one.
2. For each vacancy it saves the title, company, skills and link.
3. The data is stored in `vacancies.db` (SQLite) and shown on the results and analytics pages.

## Plans

- [ ] Parse more job sites
- [ ] Export results to CSV
- [ ] Charts on the analytics page

## Author

Anatoly · [GitHub](https://github.com/LOSYASH7)
