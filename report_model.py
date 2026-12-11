import sqlite3
from pathlib import Path
#Allowed values matching check constraints in schema
ALLOWED_REASONS = {"innapropriate", "incorrect", "plagiarism", "duplicate", "other"}
ALLOWED_STATUSES = {"pending", "viewed", "resolved"}

class ReportModel:
    #Logic for the 'report' table

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn


    def create_report(
        self,
        reporter_id: int,
        post_id: int,
        reason: str,
        description: str = "",
        ) -> tuple[bool, str]:
        #Submit a new report on a post from a logged in user
        clean_reason = reason.strip()
        clean_desc = description.strip()

        #Validate reason and description length according to schema constraints
        if clean_reason not in ALLOWED_REASONS:
            return False, "Invalid report reason."
        if len(clean_desc) > 300:
            return False, "Report description must be less than 300 characters."
        if clean_reason == "other" and not clean_desc:
            #REQ.5.1: the description is required when the reason is "Other"
            return False, "Please describe the problem when you choose \"Other\" as the reason."

        #Verify that target post exists before reporting
        post_exists = self.conn.execute(
            'SELECT id FROM "post" WHERE id = ?',
            (post_id,),
            ).fetchone()
        if not post_exists:
            return False, "Target post does not exist."

        try:
            self.conn.execute(
                """
                INSERT INTO "report" (reporter_id, post_id, reason, description, status)
                VALUES (?, ?, ?, ?, 'pending')
                """,
                (reporter_id, post_id, clean_reason, clean_desc),
                )
            self.conn.commit()
            return True, "Report submitted."
        except sqlite3.IntegrityError:
            #Triggered when reporting twice, dupe error
            return False, "You have already submitted a report for this post."

    def list_reports(
        self,
        actor_role: str,
        status: str | None = None,
        ) -> tuple[bool, str | list[dict]]:
        #Exclusively for moderators: returns all reports
        if actor_role != "moderator":
            return False, "Access denied: reports are only visible to moderators."

        if status:
            if status not in ALLOWED_STATUSES:
                return False, "Invalid report status."
            rows = self.conn.execute(
                """
                SELECT r.*,
                       p.title AS post_title,
                       p.course_code,
                       u.username AS reporter_username
                FROM "report" r
                JOIN "post" p ON p.id = r.post_id
                JOIN "user" u ON u.id = r.reporter_id
                WHERE r.status = ?
                ORDER BY r.create_date DESC, r.id DESC
                """,
                (status,),
                ).fetchall()
        else:
            rows = self.conn.execute(
                """
                SELECT r.*,
                        p.title AS post_title,
                        p.course_code,
                        u.username AS reporter_username
                FROM "report" r
                JOIN "post" p ON p.id = r.post_id
                JOIN "user" u on u.id = r.reporter_id
                ORDER BY r.create_date DESC, r.id DESC
                """
                ).fetchall()

        return True, [dict(r) for r in rows]

    def get_report(self, report_id: int) -> dict | None:
        #Get a single report by id
        row = self.conn.execute('SELECT * FROM "report" WHERE id = ?', (report_id,)).fetchone()
        return dict(row) if row else None

    def update_report_status(
        self,
        report_id: int,
        actor_role: str,
        new_status: str,
        remove_post: bool = False,
        ) -> tuple[bool, str]:
        #Allows moderators to update a reports status, as well as delete the reported post.
        if actor_role != "moderator":
            return False, "Access denied: only moderators can update reports."
        if new_status not in ALLOWED_STATUSES:
            return False, "Invalid status value."

        row = self.conn.execute(
            """
            SELECT r.id, r.post_id, p.file_path
            FROM "report" r
            JOIN "post" p ON p.id = r.post_id
            WHERE r.id = ?
            """,
            (report_id,),
            ).fetchone()
        if not row:
            return False, "Report not found."

        if remove_post:
            #Deleting the post also deletes all its reports (ON DELETE CASCADE)
            self.conn.execute('DELETE FROM "post" WHERE id = ?', (row["post_id"],))
            self.conn.commit()

            #Remove the uploaded file from disk
            file_path = Path(row["file_path"])
            if file_path.exists() and file_path.is_file():
                file_path.unlink()
            return True, "Post and its reports removed."

        self.conn.execute(
            'UPDATE "report" SET status = ? WHERE id = ?',
            (new_status, report_id),
            )
        self.conn.commit()
        return True, "Report updated."
