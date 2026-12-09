from flask import Blueprint, abort, flash, redirect, render_template, request, session, url_for
from report_model import ReportModel
from post_routes import moderator_remove_post

#Blueprint for submitting user reports and managing mod queue
report_bp = Blueprint("report", __name__)

def _report_model():
    #Creates a Reportmodel instance in DB
    from app import get_db
    return ReportModel(get_db())

def _require_login():
    #Redirect logged out visitors to login page
    if "user_id" not in session:
        flash("Please log in first.")
        return redirect(url_for("login", next = request.path))
    return None

def _require_moderator():
    #User needs to be logged in and be a moderator
    guard = _require_login()
    if guard:
        return guard
    if session.get("role") != "moderator":
        abort(403)
    return None

@report_bp.route("/posts/<int:post_id>/report", methods=["POST"])
def submit_report(post_id: int):
    #Logged in users can submit one report per post
    guard = _require_login()
    if guard:
        return guard

    ok, msg = _report_model().create_report(
        reporter_id = int(session["user_id"]),
        post_id = post_id,
        reason = request.form.get("reason", ""),
        description = request.form.get("description", ""),
        )
    flash(msg)
    return redirect(url_for("post.post_detail", post_id = post_id))

@report_bp.route("/moderator/reports", methods=["GET"])
def moderator_queue():
    #Restrict dashboard for only moderators
    guard = _require_moderator()
    if guard:
        return guard

    #Status filter
    status_filter = request.args.get("status") or None
    ok, result = _report_model().list_reports(
        actor_role = session.get("role", ""),
        status = status_filter,
        )
    
    if not ok:
        abort(403)

    return render_template(
        "moderator_reports.html",
        reports = result,
        active_status = status_filter or "all",
        )

@report_bp.route("/moderator/reports/<int:report_id>/status", methods=["POST"])
def set_report_status(report_id: int):
    #Allow mods to update report status and delete offending posts
    guard = _require_moderator()
    if guard:
        return guard

    if request.form.get("remove_post") == "on":
        #Delete the reported post and email its author the reason
        report = _report_model().get_report(report_id)
        if not report:
            abort(404)
        ok, msg = moderator_remove_post(report["post_id"], request.form.get("reason", ""))
    else:
        ok, msg = _report_model().update_report_status(
            report_id = report_id,
            actor_role = session.get("role", ""),
            new_status = request.form.get("status", "viewed"),
            )
    flash(msg)
    return redirect(url_for("report.moderator_queue"))