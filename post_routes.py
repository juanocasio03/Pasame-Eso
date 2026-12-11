import os
import math
import uuid

from pathlib import Path
from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
    )
from werkzeug.utils import secure_filename
from post_model import PostModel, ALLOWED_FILE_TYPES, ALLOWED_STARS, detect_file_type
from notifications import notify_post_removed

MAX_REASON_LENGTH = 500
PER_PAGE = 5

#Blueprint for study note feed, uploads, reviews and comments
post_bp = Blueprint("post", __name__)

def _post_model():
    #Creates a PostModel instance in DB
    from app import get_db
    return PostModel(get_db())

def _require_login():
    #Redirect users to login page
    if "user_id" not in session:
        flash("Please log in first.")
        return redirect(url_for("login", next = request.path))
    return None

def _require_moderator():
    #User must be logged in and be a moderator
    guard = _require_login()
    if guard:
        return guard
    if session.get("role") != "moderator":
        abort(403)
    return None

@post_bp.route("/", methods=["GET"])
def home():
    #Read optional search parameters
    model = _post_model()
    q = request.args.get("q", "")
    course_code = request.args.get("course_code", "")
    prof_name = request.args.get("prof_name", "")
    resource_type = request.args.get("resource_type", "")
    courses = model.get_courses_list()
    professors = model.get_professors_list()

    #how many pages the filtered results need (at least 1)
    total = model.count_posts(
        query = q,
        course_code = course_code,
        prof_name = prof_name,
        resource_type = resource_type,
        )
    total_pages = max(1, math.ceil(total / PER_PAGE)) 

    #Page number from the URL (?page=2); invalid or missing means page 1
    page = request.args.get("page", 1, type=int)
    page = max(page, 1)                                     # no page 0 or negative pages
    offset = (page - 1) * PER_PAGE                          # page 1 skips 0, page 2 skips 5, and so on

    #Get filtered posts ranked by rating and creation time
    posts = model.search_posts(
        query = q,
        course_code = course_code,
        prof_name = prof_name,
        resource_type = resource_type,
        offset = offset,
        limit = PER_PAGE
        )
    #Current filters without "page", so page links keep the filters
    filter_args = {k: v for k, v in request.args.items() if k != "page"}   # creates filter_args
    
    return render_template(
        "home.html",
        posts = posts,
        q = q,
        course_code = course_code,
        prof_name = prof_name,
        resource_type = resource_type,
        courses = courses,
        professors = professors,
        page = page,
        total_pages = total_pages,
        filter_args = filter_args,
        )

@post_bp.route("/posts/new", methods = ["GET", "POST"])
def create_post():
    #Only logged in users can post
    guard = _require_login()
    if guard:
        return guard

    if request.method == "POST":
        uploaded = request.files.get("file")
        if not uploaded or not uploaded.filename:
            flash("Please attach a study resource file.")
            return render_template("post_form.html"), 400

        #Save uploaded file locally
        upload_dir = Path(current_app.config["UPLOAD_FOLDER"])
        safe_name = secure_filename(uploaded.filename)
        dest_path = upload_dir / f"{uuid.uuid4().hex}_{safe_name}"
        uploaded.save(dest_path)

        file_size = os.path.getsize(dest_path)
        extension = Path(safe_name).suffix.lstrip(".").lower()
        model = _post_model()

        #Size limit (NFR-PERF-04, NFR-USE-03)
        max_mb = current_app.config["MAX_FILE_SIZE"] // (1024 * 1024)
        if file_size > current_app.config["MAX_FILE_SIZE"]:
            dest_path.unlink()
            flash(f"File exceeds {max_mb} MB limit. Upload a smaller file.")
            return render_template("post_form.html"), 400

        #File type by content, not only by name (NFR-SEC-06, REQ.4.2)
        file_format = detect_file_type(dest_path)
        if file_format is None or extension not in ALLOWED_FILE_TYPES[file_format]:
            dest_path.unlink()
            flash("This file type isn't allowed, or its contents don't match its extension. "
                  "Upload a PDF, DOCX, PNG, JPG or TXT file.")
            return render_template("post_form.html"), 400

        #Same file already posted for this course: link to it (REQ.4.2)
        duplicate_id = model.find_duplicate(request.form.get("course_code", ""), dest_path)
        if duplicate_id:
            dest_path.unlink()
            return render_template("post_form.html", duplicate_id = duplicate_id), 400

        #Compute SHA-256 hash and save post in SQLite
        ok, result = model.create_post(
            user_id = int(session["user_id"]),
            title = request.form.get("title", ""),
            resource_type = request.form.get("resource_type", ""),
            course_code = request.form.get("course_code", ""),
            prof_name = request.form.get("prof_name", ""),
            description = request.form.get("description", ""),
            file_path = str(dest_path),
            file_format = file_format,
            file_size = file_size,
            )
        if not ok:
            #Remove saved file if validation fails
            if dest_path.exists():
                dest_path.unlink()
            flash(str(result))
            return render_template("post_form.html"), 400

        flash("Study post created.")
        return redirect(url_for("post.post_detail", post_id=int(result)))

    return render_template("post_form.html")

@post_bp.route("/posts/<int:post_id>", methods=["GET"])
def post_detail(post_id: int):
    #Fetch post details, comments and current file status
    model = _post_model()
    post = model.get_post(post_id)
    if not post:
        abort(404)

    comments = model.get_comments(post_id)
    integrity = model.verify_post_file(post_id)

    #The logged-in user's own rating, so the page can show it (UI-06)
    user_rating = None
    if "user_id" in session:
        user_rating = model.get_user_rating(int(session["user_id"]), post_id)

    return render_template(
        "post_detail.html",
        post = post,
        comments = comments,
        integrity = integrity,
        user_rating = user_rating,
        )

@post_bp.route("/posts/<int:post_id>/download", methods=["GET"])
def download_file(post_id: int):
    #Verify SHA-256 hash before downloading
    model = _post_model()
    post = model.get_post(post_id)
    if not post:
        abort(404)

    integrity = model.verify_post_file(post_id)
    if not integrity["valid"]:
        flash(f"File integrity check failed ({integrity['status']}).")
        return redirect(url_for("post.post_detail", post_id=post_id))

    return send_file(post["file_path"], as_attachment = True)

@post_bp.route("/posts/<int:post_id>/rate", methods=["POST"])
def rate_post(post_id: int):
    #Save/update users star rating
    guard = _require_login()
    if guard:
        return guard

    try:
        stars = float(request.form.get("stars", "0"))
    except ValueError:
        flash("Invalid star rating.")
        return redirect(url_for("post.post_detail", post_id = post_id))

    ok, msg = _post_model().set_rating(
        user_id = int(session["user_id"]),
        post_id = post_id,
        stars = stars,
        )
    flash(msg)
    return redirect(url_for("post.post_detail", post_id = post_id))

@post_bp.route("/posts/<int:post_id>/comments", methods = ["POST"])
def add_comment(post_id: int):
    #Add comment to post from a logged in user
    guard = _require_login()
    if guard:
        return guard

    model = _post_model()
    user_id = int(session["user_id"])

    #Optional rating sent with the comment (FEAT-07, UI-07); check it before saving anything
    stars_text = request.form.get("stars", "").strip()
    stars = None
    if stars_text:
        try:
            stars = float(stars_text)
        except ValueError:
            stars = -1
        if stars not in ALLOWED_STARS:
            flash("Rating must be between 0.5 and 5.0 in 0.5 increments.")
            return redirect(url_for("post.post_detail", post_id = post_id))

    ok, result = model.add_comment(
        user_id = user_id,
        post_id = post_id,
        body = request.form.get("body", ""),
        )
    if not ok:
        flash(str(result))
        return redirect(url_for("post.post_detail", post_id = post_id))

    if stars is not None:
        model.set_rating(user_id = user_id, post_id = post_id, stars = stars)
        flash("Comment and rating added.")
    else:
        flash("Comment added.")
    return redirect(url_for("post.post_detail", post_id = post_id, _anchor = "discussion"))

def moderator_remove_post(post_id: int, reason: str) -> tuple[bool, str]:
    #Delete someone else's post as a moderator and email the author the reason
    reason = reason.strip()
    if not reason:
        return False, "Please give a reason for removing this post."
    if len(reason) > MAX_REASON_LENGTH:
        return False, f"The reason must be {MAX_REASON_LENGTH} characters or less."

    model = _post_model()
    owner = model.get_post_owner(post_id)
    if not owner:
        return False, "Post not found."

    ok, msg = model.delete_post(
        post_id = post_id,
        actor_id = int(session["user_id"]),
        actor_role = session.get("role", ""),
        )
    if not ok:
        return False, msg

    if notify_post_removed(owner, reason):
        return True, f"Post removed. {owner['username']} was notified by email."
    return True, "Post removed, but the notification email could not be sent."

@post_bp.route("/posts/<int:post_id>/delete", methods=["POST"])
def delete_post(post_id: int):
    #Authors delete their own posts; moderators must give a reason
    guard = _require_login()
    if guard:
        return guard

    model = _post_model()
    owner = model.get_post_owner(post_id)
    if not owner:
        abort(404)

    if owner["user_id"] == session["user_id"]:
        #Deleting your own post: no reason or email needed
        ok, msg = model.delete_post(
            post_id = post_id,
            actor_id = int(session["user_id"]),
            actor_role = session.get("role", "contributor"),
            )
    elif session.get("role") == "moderator":
        ok, msg = moderator_remove_post(post_id, request.form.get("reason", ""))
    else:
        abort(403)

    flash(msg)
    if not ok:
        return redirect(url_for("post.post_detail", post_id = post_id))
    return redirect(url_for("post.home"))
    
#added route to serve files inline for browser display
@post_bp.route("/posts/<int:post_id>/file", methods=["GET"])
def view_file(post_id: int):
    #Serve the file inline so the browser can display it
    model = _post_model()
    post = model.get_post(post_id)
    if not post:
        abort(404)

    integrity = model.verify_post_file(post_id)
    if not integrity["valid"]:
        abort(404)

    return send_file(post["file_path"])

#route to edit post details: the post's author or a moderator (FEAT-04, SRS 2.2)
@post_bp.route("/posts/<int:post_id>/edit", methods=["GET", "POST"])
def edit_post(post_id: int):
    guard = _require_login()
    if guard:
        return guard

    model = _post_model()
    post = model.get_post(post_id)
    if not post:
        abort(404)

    #Anyone else gets "403 Forbidden"
    is_owner = post["user_id"] == session["user_id"]
    if not is_owner and session.get("role") != "moderator":
        abort(403)

    if request.method == "POST":
        ok, msg = model.update_post(
            post_id = post_id,
            actor_id = int(session["user_id"]),
            actor_role = session.get("role", ""),
            title = request.form.get("title", ""),
            resource_type = request.form.get("resource_type", ""),
            course_code = request.form.get("course_code", ""),
            prof_name = request.form.get("prof_name", ""),
            description = request.form.get("description", ""),
            )
        flash(msg)
        if ok:
            return redirect(url_for("post.post_detail", post_id = post_id))
        #Keep what the moderator typed so they can fix it
        post.update(request.form.to_dict())
        return render_template("post_form.html", post = post, editing = True), 400

    return render_template("post_form.html", post = post, editing = True)