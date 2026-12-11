import os
import math
import sqlite3
import hashlib
import bcrypt

from datetime import timedelta, datetime, timezone
from flask import Flask, flash,  g, redirect, render_template, request, session, url_for
from zoneinfo import ZoneInfo
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired   # comes with Flask
from notifications import send_password_reset


app = Flask(__name__)


app.secret_key = os.environ.get("SECRET_KEY", "dev-only-change-me") # signs the login cookie
app.permanent_session_lifetime = timedelta(minutes=30) # NFR-SEC-05

DATA_DIR = os.environ.get("DATA_DIR", app.root_path)
app.config["UPLOAD_FOLDER"] = os.path.join(DATA_DIR, "uploads")
app.config["MAX_FILE_SIZE"] = 25 * 1024 * 1024        # 25 MB per file (NFR-PERF-04)
app.config["MAX_CONTENT_LENGTH"] = 26 * 1024 * 1024   # whole request: the file plus the form fields
os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

DATABASE = os.path.join(DATA_DIR, "pasameeso.db")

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

# Request bigger than MAX_CONTENT_LENGTH: show a clear message instead of a raw 413 page (NFR-USE-03)
@app.errorhandler(413)
def file_too_large(error):
    max_mb = app.config["MAX_FILE_SIZE"] // (1024 * 1024)
    flash(f"File exceeds {max_mb} MB limit. Upload a smaller file.")
    return redirect(request.url)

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

#Account lockout (NFR-SEC-03): 5 failed logins in a row lock the account for 15 minutes
MAX_FAILED_LOGINS = 5
LOCK_MINUTES = 15

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        user_identifier = request.form["user_identifier"].strip()
        password = request.form["password"]

        #Emails are stored in lowercase; usernames are stored exactly as typed
        user = get_db().execute(
            'SELECT * FROM "user" WHERE email = ? OR username = ?',
            (user_identifier.lower(), user_identifier)
        ).fetchone()

        db = get_db()
        now = datetime.now(timezone.utc)

        #Locked accounts can't log in until the lock expires, even with the right password (NFR-SEC-03)
        if user is not None and user["lock_until"]:
            lock_until = datetime.strptime(user["lock_until"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
            if lock_until > now:
                minutes_left = math.ceil((lock_until - now).total_seconds() / 60)
                flash(f"This account is locked after {MAX_FAILED_LOGINS} failed attempts. "
                      f"Try again in {minutes_left} minute{'s' if minutes_left != 1 else ''}, "
                      "or reset your password.")
                return render_template("login.html")

        if (
            user is not None and (user["is_active"] == 1)
            and bcrypt.checkpw(password.encode(), user["password_hash"].encode())):

            #Correct password: clear any failed attempts
            db.execute(
                'UPDATE "user" SET failed_log_attempts = 0, lock_until = NULL WHERE id = ?',
                (user["id"],),
            )
            db.commit()

            session.clear()
            session.permanent = True
            session["user_id"] = user["id"]
            session["username"] = user["username"]
            session["role"] = user["role"]
            return redirect(url_for("post.home"))   #only when the password is correct

        if user is not None:
            #Wrong password for an existing account: count it, and lock on the 5th in a row
            attempts = user["failed_log_attempts"] + 1
            if attempts >= MAX_FAILED_LOGINS:
                lock_until = (now + timedelta(minutes=LOCK_MINUTES)).strftime("%Y-%m-%d %H:%M:%S")
                db.execute(
                    'UPDATE "user" SET failed_log_attempts = 0, lock_until = ? WHERE id = ?',
                    (lock_until, user["id"]),
                )
                db.commit()
                flash(f"Too many failed attempts. This account is locked for {LOCK_MINUTES} minutes. "
                      "Reset your password to unlock it sooner.")
                return render_template("login.html")

            db.execute(
                'UPDATE "user" SET failed_log_attempts = ? WHERE id = ?',
                (attempts, user["id"]),
            )
            db.commit()
            remaining = MAX_FAILED_LOGINS - attempts
            if remaining <= 2:
                flash(f"The email/username or password is incorrect. "
                      f"{remaining} attempt{'s' if remaining != 1 else ''} left before the account is locked.")
                return render_template("login.html")

        flash("The email/username or password is incorrect.")
    return render_template("login.html")

@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("login"))  


## ------------ROUTES FOR PASSWORD RECOVERY---------->

#PASSWORD RECOVERY
RESET_LINK_MINUTES = 10

#Creates and checks the signed, time-limited tokens used in reset links
reset_serializer = URLSafeTimedSerializer(app.secret_key, salt="password-reset")

def _password_fingerprint(password_hash):
    #Changes whenever the password changes, so each reset link only works once
    return hashlib.sha256(password_hash.encode()).hexdigest()[:16]

def _mask_email(email):
    #"juan.ocasio@upr.edu" -> "j*********@upr.edu"
    name, _, domain = email.partition("@")
    return f"{name[:1]}{'*' * max(len(name) - 1, 1)}@{domain}"

def _user_from_reset_token(token):
    #Returns (user, None) for a valid link, or (None, error message)
    try:
        data = reset_serializer.loads(token, max_age=RESET_LINK_MINUTES * 60)
    except SignatureExpired:
        return None, "This reset link has expired. Request a new one below."
    except BadSignature:
        return None, "This reset link is not valid. Request a new one below."

    user = get_db().execute(
        'SELECT * FROM "user" WHERE id = ?', (data.get("uid"),)
    ).fetchone()
    if (user is None or user["is_active"] != 1
            or data.get("pw") != _password_fingerprint(user["password_hash"])):
        return None, "This reset link was already used. Request a new one below."
    return user, None

@app.route("/password-recovery", methods=["GET", "POST"])
def password_recovery():
    if request.method == "POST":
        user_identifier = request.form["user_identifier"].strip()

        #Same lookup as login: emails are lowercase, usernames are exact
        user = get_db().execute(
            'SELECT * FROM "user" WHERE email = ? OR username = ?',
            (user_identifier.lower(), user_identifier)
        ).fetchone()

        if user is None or user["is_active"] != 1:
            flash("We couldn't find an account with that email or username.", "error")
        else:
            token = reset_serializer.dumps(
                {"uid": user["id"], "pw": _password_fingerprint(user["password_hash"])}
            )
            link = url_for("reset_password", token=token, _external=True)

            if send_password_reset(user, link, RESET_LINK_MINUTES):
                flash(f"We sent a reset link to {_mask_email(user['email'])}. "
                      f"It expires in {RESET_LINK_MINUTES} minutes.", "success")
                return redirect(url_for("password_recovery"))
            flash("We couldn't send the email right now. Please try again later.", "error")

    return render_template("password_recovery.html")

@app.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token):
    user, error = _user_from_reset_token(token)
    if error:
        flash(error, "error")
        return redirect(url_for("password_recovery"))
    ##The user is valid and the link is not expired, so show the form to set a new password
    if request.method == "POST":
        password = request.form["password"]
        confirm = request.form["confirm_password"]

        if not 8 <= len(password) <= 25:
            flash("Password must be 8-25 characters.", "error")
        elif password != confirm:
            flash("The passwords don't match.", "error")
        else:
            new_hash = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()
            db = get_db()
            db.execute(
                'UPDATE "user" SET password_hash = ?, failed_log_attempts = 0, lock_until = NULL WHERE id = ?',
                (new_hash, user["id"]),
            )
            db.commit()
            session.clear()
            flash("Your password was updated. You can log in now.", "success")
            return redirect(url_for("login"))

    return render_template("reset_password.html", token=token)

from post_routes import post_bp
from report_routes import report_bp
app.register_blueprint(post_bp)
app.register_blueprint(report_bp)