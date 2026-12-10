# PasameEso

PasameEso is a crowd-sourced repository of class notes, practice exams and study guides, organized by course. UPR students upload study resources, find them by course or professor, rate and comment on them, and report content that is wrong or inappropriate. Moderators review those reports. It was built for CCOM4030 (Software Engineering) at UPR Río Piedras.

**Main features**
- Registration with an `@upr.edu` email, login, and two roles: *contributor* and *moderator*
- Uploading files (up to 20 MB) with a title, course code, professor, type and description. A SHA-256 hash blocks uploading the same file twice to the same course and is checked again before every download.
- A feed with keyword search, filters by course, professor and type, and 5 posts per page
- Star ratings (0.5–5) and comments
- Reporting posts, and a moderator dashboard for reviewing reports
- Moderators can edit a post's details or remove the post. Removing a post requires a reason, which is emailed to its author.

## Tech stack

| Component | Role |
|---|---|
| **Python + Flask 3** | Backend: routes, sessions, server-rendered pages |
| **Jinja2 templates + CSS** | Frontend: HTML rendered by Flask, styled with `static/css/style.css`. No JavaScript build step. |
| **SQLite** | Database, stored in a single file (`pasameeso.db`) |
| **bcrypt** | Password hashing |
| **gunicorn** | Production web server used inside the Docker container |
| **Docker + Docker Compose** | Packages and runs the app with a persistent data volume |
| **SMTP** (`smtplib`) | Sends removal notification emails (optional) |

## Project structure

```
Pasame-Eso/
├── app.py               # Flask app: config, database connection, register/login/logout, registers blueprints
├── post_routes.py       # Feed, upload, post view, download, rating, comments, edit, delete
├── post_model.py        # Database logic for posts, ratings and comments
├── report_routes.py     # Reporting posts and the moderator queue
├── report_model.py      # Database logic for reports
├── notifications.py     # Sends emails, or prints them to the logs if no mail settings are configured
├── db.py                # Creates the database tables from db_schema.sql (safe to run more than once)
├── db_schema.sql        # Tables: user, post, rating, comment, report
├── templates/           # Jinja2 HTML pages (base.html is the shared layout)
├── static/css/          # Stylesheet
├── requirements.txt     # Python dependencies
├── Dockerfile           # Builds the app image (Python 3.12, gunicorn on port 8000)
├── compose.yaml         # Runs the container: port 8000, data volume, optional .env
└── .dockerignore        # Keeps .env, the venv, the database and uploads out of the image
```

The database and uploaded files are stored in the folder given by `DATA_DIR`: the project folder when running locally, and `/app/data` in Docker.

## Prerequisites

You need **Git**, and then either set of tools below.

**With Docker** (recommended)
- **Linux:** Docker Engine with the Compose plugin, version **2.24 or newer**. One way to install both:
  ```bash
  curl -fsSL https://get.docker.com | sudo sh
  sudo usermod -aG docker $USER      # then log out and back in
  ```
- **macOS:** [Docker Desktop](https://www.docker.com/products/docker-desktop/).

Check your installation with `docker compose version`.

**Without Docker**
- **Python 3.10 or newer**, with `pip` and `venv`
  - Ubuntu/Debian: `sudo apt install python3 python3-venv python3-pip`
  - macOS: install Python from [python.org](https://www.python.org/downloads/) or with `brew install python`

## Installation

```bash
git clone https://github.com/juanocasio03/Pasame-Eso.git
cd Pasame-Eso
git checkout feature/docker
```

### Configure `.env` (optional)

The app runs without a `.env` file. Without one, it uses a development secret key and prints notification emails to the logs instead of sending them. To configure it, create `.env` in the project folder:

```
SECRET_KEY=replace-with-a-random-value
MAIL_SERVER=smtp.gmail.com
MAIL_PORT=587
MAIL_USERNAME=your-account@gmail.com
MAIL_PASSWORD=your-app-password
MAIL_SENDER=PasameEso <your-account@gmail.com>
```

| Variable | Purpose | Default |
|---|---|---|
| `SECRET_KEY` | Signs session cookies. Generate one with `python3 -c "import secrets; print(secrets.token_hex(32))"` | `dev-only-change-me` |
| `MAIL_SERVER`, `MAIL_USERNAME`, `MAIL_PASSWORD` | SMTP account for notification emails. All three are needed to send email. | unset (emails are printed) |
| `MAIL_PORT` | SMTP port (STARTTLS) | `587` |
| `MAIL_SENDER` | "From" address | `MAIL_USERNAME` |

For Gmail, `MAIL_PASSWORD` must be an [app password](https://myaccount.google.com/apppasswords), written without spaces. App passwords require 2-Step Verification on the account. `.env` is git-ignored: **never commit it**.

No database setup is needed. SQLite has no server or credentials, and the tables are created as described below.

## Running with Docker (recommended)

```bash
docker compose up --build
```

Open **http://localhost:8000** once the logs show `Booting worker`.

On every start, the container runs `python db.py`, which creates any missing tables without touching existing data. It then starts gunicorn on port 8000.

| Task | Command |
|---|---|
| Build the image only | `docker compose build` |
| Start in the background | `docker compose up -d --build` |
| Follow the logs | `docker compose logs -f` |
| Stop | `docker compose down` |
| Rebuild after code or `requirements.txt` changes | `docker compose up --build` |
| Open a shell in the container | `docker compose exec web sh` |

**Persistent data:** the database and uploads are stored in the named volume `pasameeso-data`, mounted at `/app/data`. They are kept across `down`, restarts and rebuilds, and are only deleted by `docker compose down -v`.

## Running without Docker (local development)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python db.py                       # creates pasameeso.db (only needed once)
flask --app app run --debug
```

Open **http://127.0.0.1:5000**. Debug mode reloads the app every time you save a file. Flask reads `.env` automatically when `python-dotenv` is installed, which it is through `requirements.txt`.

Start the app with `flask --app app run`, not `python app.py`. The route modules import `get_db` from a module named `app`, so the app has to be loaded under that name.

## Moderator accounts

There is no way to become a moderator from the app. Register an account normally, then change its role. Replace `USERNAME` with the account's username:

```bash
# Docker
docker compose exec web python -c 'import sqlite3; c = sqlite3.connect("/app/data/pasameeso.db"); c.execute("UPDATE user SET role = ? WHERE username = ?", ("moderator", "USERNAME")); c.commit()'

# Local
python -c 'import sqlite3; c = sqlite3.connect("pasameeso.db"); c.execute("UPDATE user SET role = ? WHERE username = ?", ("moderator", "USERNAME")); c.commit()'
```

Log out and back in for the new role to apply. The role is read at login.

## Troubleshooting

| Problem | Solution |
|---|---|
| `Cannot connect to the Docker daemon` | Start Docker: `sudo systemctl start docker` on Linux, `sudo service docker start` in WSL, or open Docker Desktop on macOS. |
| `permission denied ... docker.sock` | Your user isn't in the `docker` group: `sudo usermod -aG docker $USER`, then log out and back in. |
| `env_file` error mentioning `required` or `path` | Docker Compose is older than 2.24. Update Docker. |
| `port is already allocated` (Docker) | Port 8000 is in use. Change the left side of the port mapping in `compose.yaml` (e.g. `"8080:8000"`) and open that port instead. |
| Port 5000 already in use (macOS, local) | macOS's AirPlay Receiver uses port 5000. Run `flask --app app run --debug --port 5001`. |
| `ModuleNotFoundError` (local) | Activate the venv (`source .venv/bin/activate`) and run `pip install -r requirements.txt`. |
| `sqlite3.OperationalError: no such table` (local) | Run `python db.py`. |
| Code changes don't appear in Docker | Rebuild with `docker compose up --build`. |
| Emails are printed instead of sent | `MAIL_SERVER`, `MAIL_USERNAME` and `MAIL_PASSWORD` must all be set in `.env`. Restart the app after editing it. |
| Email sending fails | The post is still removed. Check the logs for `Email to ... failed:` (usually a wrong app password, or port 587 blocked by the network). |

## Additional information

**Logs**
- Docker: `docker compose logs -f`. Shows request logs, errors and printed emails.
- Local: shown in the terminal running Flask.

**Resetting all data**
- Docker: `docker compose down -v`
- Local: delete `pasameeso.db` and `uploads/`, then run `python db.py`

**Where to make changes**

| To change... | Edit |
|---|---|
| Pages and layout | `templates/` (shared layout in `base.html`) and `static/css/style.css` |
| Feed, upload, post pages, edit and delete | `post_routes.py` (routes) and `post_model.py` (queries and validation) |
| Reports and the moderator queue | `report_routes.py` and `report_model.py` |
| Register, login, logout, app settings | `app.py` |
| Database tables | `db_schema.sql`. `db.py` only adds missing tables, so changes to existing tables require resetting the data. |
| Email content or sending | `notifications.py` |
| Container setup | `Dockerfile`, `compose.yaml` |

## Sources

- [Flask documentation](https://flask.palletsprojects.com/en/stable/)
- [Deploying Flask with gunicorn](https://flask.palletsprojects.com/en/stable/deploying/gunicorn/)
- [Docker Compose documentation](https://docs.docker.com/compose/)
