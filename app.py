import os # NEW
import sqlite3
import bcrypt

from datetime import timedelta, datetime, timezone
from flask import Flask, flash,  g, redirect, render_template, request, session, url_for
from zoneinfo import ZoneInfo
# from flask_bootstrap import Bootstrap4 DELETE?


app = Flask(__name__)


app.secret_key = "dev-only-change-me"                 # signs the login cookie
                                                      # "dev-only-change-me" is placeholder for local testing.
app.permanent_session_lifetime = timedelta(minutes=30) # NFR-SEC-05

#NEW---------------
app.config["UPLOAD_FOLDER"] = os.path.join(app.root_path, "uploads")
app.config["MAX_CONTENT_LENGTH"] = 20 * 1024 * 1024   # 20 MB upload limit
os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
#--------------------

DATABASE = "pasameeso.db"

#Database connection functions
def get_db():
    if "db" not in g:                                  # one connection per request
        g.db = sqlite3.connect(DATABASE)
        g.db.row_factory = sqlite3.Row                 # lets you write user["email"]
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db

# Template filter to convert UTC time to local time
@app.template_filter("localtime")
def localtime(value):
    #"2026-12-08 23:15:00" (UTC) -> "12/08/2026 07:15 PM" (Puerto Rico)
    dt = datetime.strptime(value, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
    return dt.astimezone(ZoneInfo("America/Puerto_Rico")).strftime("%m/%d/%Y %I:%M %p")

# cleans up database connection after request is done
@app.teardown_appcontext
def close_db(error):
    db = g.pop("db", None)
    if db is not None:
        db.close()

#ROUTES

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        email = request.form["email"].strip().lower()
        username = request.form["username"].strip()
        password = request.form["password"]

        error = None
        if not email.endswith("@upr.edu"):
            error = "Use your @upr.edu email."
        elif not 8 <= len(password) <= 25:
            error = "Password must be 8-25 characters."
        # TODO: username length / allowed characters

        if error is None:
            #hash password with bcrypt
            password_hash = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()
            db = get_db()
            try:
                cur = db.execute(
                    'INSERT INTO "user" (email, username, password_hash) VALUES (?, ?, ?)',
                    (email, username, password_hash),
                )
                db.commit()
            except sqlite3.IntegrityError:            # your UNIQUE rules fired
                error = "Invalid email." # for already registered email or username?
            else:
                session.clear()
                session.permanent = True
                session["user_id"] = cur.lastrowid    # REQ.1.3: logged in right away
                session["username"] = username
                return redirect(url_for("post.home"))
        flash(error)
    return render_template("register.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        user_identifier = request.form["user_identifier"].strip().lower()
        password = request.form["password"]

        user = get_db().execute(
            'SELECT * FROM "user" WHERE email = ? OR username = ?',
            (user_identifier.lower(), user_identifier)
        ).fetchone()
        
        if (
            user is not None and (user["is_active"] == 1)
            and bcrypt.checkpw(password.encode(), user["password_hash"].encode())):

            session.clear()
            session.permanent = True
            session["user_id"] = user["id"]
            session["username"] = user["username"]
            session["role"] = user["role"] #NEW
        return redirect(url_for("post.home"))

        flash("The email/username or password is incorrect.")
    return render_template("login.html")

# @app.route("/home", methods=["GET"])
# def index():
#     return render_template("home.html") DELETE?


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("login"))  

from post_routes import post_bp
from report_routes import report_bp
app.register_blueprint(post_bp)
app.register_blueprint(report_bp)