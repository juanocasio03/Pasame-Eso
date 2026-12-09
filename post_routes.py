import os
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
from post_model import PostModel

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

    #Get filtered posts ranked by rating and creation time
    posts = model.search_posts(
        query = q,
        course_code = course_code,
        prof_name = prof_name,
        resource_type = resource_type,
        )
    return render_template(
        "home.html",
        posts = posts,
        q = q,
        course_code = course_code,
        prof_name = prof_name,
        resource_type = resource_type,
        courses = courses,
        professors = professors,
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
        dest_path = upload_dir / f"{session['user_id']}{safe_name}"
        uploaded.save(dest_path)

        file_size = os.path.getsize(dest_path)
        file_format = Path(safe_name).suffix.lstrip(".").lower() or "bin"

        #Compute SHA-256 hash and save post in SQLite
        model = _post_model()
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
    return render_template(
        "post_detail.html",
        post = post,
        comments = comments,
        integrity = integrity,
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

    ok, result = _post_model().add_comment(
        user_id = int(session["user_id"]),
        post_id = post_id,
        body = request.form.get("body", ""),
        )
    flash("Comment added." if ok else str(result))
    return redirect(url_for("post.post_detail", post_id = post_id))

@post_bp.route("/posts/<int:post_id>/delete", methods=["POST"])
def delete_post(post_id: int):
    #Only allow original poster or moderator to delete
    guard = _require_login()
    if guard:
        return guard

    ok, msg = _post_model().delete_post(
        post_id = post_id,
        actor_id = int(session["user_id"]),
        actor_role = session.get("role", "contributor"),
        )
    flash(msg)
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