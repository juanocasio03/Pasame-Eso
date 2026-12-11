import hashlib
import re
import sqlite3
import zipfile
from pathlib import Path

#Regular expression to match course codes (4 capital letters and 4 digits)
COURSE_CODE_RE = re.compile(r"^[A-Z]{4}[0-9]{4}$")

#Allowed values according to db_schema.sql
ALLOWED_RESOURCE_TYPES = {
    "class_notes",
    "practice_exam",
    "study_guide",
    "practice_exercises",
    }
ALLOWED_STARS = {0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5, 5.0}

#Approved file types (FEAT-04, NFR-SEC-06): detected type -> file extensions allowed for it
ALLOWED_FILE_TYPES = {
    "pdf":  {"pdf"},
    "png":  {"png"},
    "jpg":  {"jpg", "jpeg"},
    "docx": {"docx"},
    "txt":  {"txt"},
    }

def detect_file_type(file_path: str | Path) -> str | None:
    #Identify the file by its first bytes (its "magic number"), not by its name.
    #Returns "pdf", "png", "jpg", "docx" or "txt", or None if it's none of them.
    path_obj = Path(file_path)
    with open(path_obj, "rb") as file_obj:
        head = file_obj.read(8)

    if head.startswith(b"%PDF-"):
        return "pdf"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if head.startswith(b"PK\x03\x04"):
        #.docx files are zip archives that contain word/document.xml
        try:
            with zipfile.ZipFile(path_obj) as archive:
                if "word/document.xml" in archive.namelist():
                    return "docx"
        except zipfile.BadZipFile:
            return None
        return None

    #Plain text: valid UTF-8 with no NUL bytes (binary files almost always have them)
    data = path_obj.read_bytes()
    if b"\x00" in data:
        return None
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return None
    return "txt"

def compute_file_sha256(file_path: str | Path, chunk_size: int = 65536) -> str:
    #Compute sha-256 hex digest by reading file in chunks
    digest = hashlib.sha256()
    with open(Path(file_path), "rb") as file_obj:
        while True:
            chunk = file_obj.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()

class PostModel:
    #Logic for post, rating and comments

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def create_post(
        self,
        user_id: int,
        title: str,
        resource_type: str,
        course_code: str,
        prof_name: str,
        description: str,
        file_path: str,
        file_format: str,
        file_size: int,
        ) -> tuple[bool, str | int]:
        clean_title = title.strip()
        clean_course = course_code.strip().upper()
        clean_prof = prof_name.strip()
        clean_desc = description.strip()

        #Validate fields against schema constraints
        if not clean_title or len(clean_title) > 100:
            return False, "Title is required and must be less than 100 characters."
        if resource_type not in ALLOWED_RESOURCE_TYPES:
            return False, "Invalid resource type."
        if not COURSE_CODE_RE.match(clean_course):
            return False, "Course code must follow format like CCOM4020."
        if not clean_prof or len(clean_prof) > 25:
            return False, "Professor name is required and must be less than 25 characters."
        if len(clean_desc) > 3000:
            return False, "Description must be less than 3000 characters."
        if int(file_size) <= 0:
            return False, "Uploaded file must not be empty."

        path_obj = Path(file_path)
        if not path_obj.exists() or not path_obj.is_file():
            return False, "Uploaded file not found."

        #Generate SHA-256 hash for integrity and duplicate checks
        file_hash = compute_file_sha256(path_obj)

        try:
            cur = self.conn.execute(
                """
                INSERT INTO "post" (
                    user_id, title, resource_type, course_code, prof_name,
                    description, file_path, file_hash, file_format, file_size
                    )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    clean_title,
                    resource_type,
                    clean_course,
                    clean_prof,
                    clean_desc,
                    str(path_obj),
                    file_hash,
                    file_format.strip().lower(),
                    int(file_size),
                    ),
                )
            self.conn.commit()
            return True, int(cur.lastrowid)

        except sqlite3.IntegrityError:
            return False, "A post with this same file already exists for this course."


    def find_duplicate(self, course_code: str, file_path: str | Path) -> int | None:
        #Id of a post in the same course with an identical file (same SHA-256), or None
        row = self.conn.execute(
            'SELECT id FROM "post" WHERE course_code = ? AND file_hash = ?',
            (course_code.strip().upper(), compute_file_sha256(file_path)),
            ).fetchone()
        return row["id"] if row else None

    def _clean_fields(self, title, resource_type, course_code, prof_name, description):
        #Same rules as create_post, returns (error, cleaned_values)
        clean = {
            "title": title.strip(),
            "resource_type": resource_type.strip(),
            "course_code": course_code.strip().upper(),
            "prof_name": prof_name.strip(),
            "description": description.strip(),
        }
        if not clean["title"] or len(clean["title"]) > 100:
            return "Title is required and must be less than 100 characters.", None
        if clean["resource_type"] not in ALLOWED_RESOURCE_TYPES:
            return "Invalid resource type.", None
        if not COURSE_CODE_RE.match(clean["course_code"]):
            return "Course code must follow format <DEPT><NUM>, example: 'CCOM4020'.", None
        if not clean["prof_name"] or len(clean["prof_name"]) > 25:
            return "Professor name is required and must be less than 25 characters.", None
        if len(clean["description"]) > 3000:
            return "Description must be less than 3000 characters.", None
        return None, clean

    def update_post(self, post_id, actor_id, actor_role, title, resource_type,
                    course_code, prof_name, description) -> tuple[bool, str]:
        #The post's author or a moderator can edit its details (not the file)
        row = self.conn.execute('SELECT user_id FROM "post" WHERE id = ?', (post_id,)).fetchone()
        if not row:
            return False, "Post not found."
        if row["user_id"] != actor_id and actor_role != "moderator":
            return False, "Only the author or a moderator can edit this post."

        error, clean = self._clean_fields(title, resource_type, course_code, prof_name, description)
        if error:
            return False, error

        try:
            cur = self.conn.execute(
                """
                UPDATE "post"
                SET title = ?, resource_type = ?, course_code = ?,
                    prof_name = ?, description = ?, update_date = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (clean["title"], clean["resource_type"], clean["course_code"],
                 clean["prof_name"], clean["description"], post_id),
                )
            self.conn.commit()
        except sqlite3.IntegrityError:
            #Changing the course can collide with the same file already posted there
            return False, "That course already has a post with this same file."

        if cur.rowcount == 0:
            return False, "Post not found."
        return True, "Post updated."

    def verify_post_file(self, post_id: int) -> dict:
        #Recompute SHA-256 on disk and compare vs stored file_hash
        row = self.conn.execute(
            'SELECT file_path, file_hash FROM "post" WHERE id = ?',
            (post_id,),
            ).fetchone()
        if not row:
            return {"status": "not_found", "valid":False}

        path_obj = Path(row["file_path"])
        if not path_obj.exists() or not path_obj.is_file():
            return {
                "status": "missing_file",
                "valid": False,
                "expected_hash": row["file_hash"],
                }

        actual_hash = compute_file_sha256(path_obj)
        is_valid = actual_hash.lower() == row["file_hash"].lower()
        return {
            "status": "verified" if is_valid else "hash_mismatch",
            "valid": is_valid,
            "expected_hash": row["file_hash"],
            "actual_hash": actual_hash,
            }

    def get_post(self, post_id: int) -> dict | None:
        #Get a single post with author name and rating
        row = self.conn.execute(
            """
            SELECT p.*,
                   u.username AS author_username,
                   COALESCE(AVG(r.stars), 0.0) AS avg_rating,
                   COUNT(DISTINCT r.user_id) AS rating_count
            FROM "post" p
            JOIN "user" u ON u.id = p.user_id
            LEFT JOIN "rating" r ON r.post_id = p.id
            WHERE p.id = ?
            GROUP BY p.id
            """,
            (post_id,),
            ).fetchone()
        return dict(row) if row else None

    def _build_filters(
        self,
        query: str = "",
        course_code: str = "",
        prof_name: str = "",
        resource_type: str = "",
        ) -> tuple[str, list]:
        #Builds the WHERE clause and its parameters for the feed filters
        #Shared by search_posts() and count_posts() so both always use the same filters
        clauses = ["1 = 1"]
        params: list = []

        if course_code.strip():
            clauses.append("UPPER(p.course_code) = UPPER(?)")
            params.append(course_code.strip())

        if prof_name.strip():
            clauses.append("LOWER(p.prof_name) LIKE LOWER(?)")
            params.append(f"%{prof_name.strip()}%")

        if resource_type.strip():
            clauses.append("p.resource_type = ?")
            params.append(resource_type.strip())

        if query.strip():
            term = f"%{query.strip()}%"
            clauses.append(
                """
                (p.title LIKE ? OR p.description LIKE ?
                OR p.course_code LIKE ? OR p.prof_name LIKE ?)
                """
            )
            params.extend([term, term, term, term])

        return " AND ".join(clauses), params

    def search_posts(
        self,
        query: str = "",
        course_code: str = "",
        prof_name: str = "",
        resource_type: str = "",
        limit: int | None = None,
        offset: int = 0,
        ) -> list[dict]:
        #Filtering posts by keyword, course code, professor or resource type
        where_sql, params = self._build_filters(query, course_code, prof_name, resource_type)

        sql = f"""
            SELECT p.*,
                   u.username AS author_username,
                   COALESCE(AVG(r.stars), 0.0) AS avg_rating,
                   COUNT(DISTINCT r.user_id) AS rating_count,
                   (SELECT COUNT(*) FROM "comment" c WHERE c.post_id = p.id) AS comment_count
                FROM "post" p
                JOIN "user" u ON u.id = p.user_id
                LEFT JOIN "rating" r ON r.post_id = p.id
                WHERE {where_sql}
                GROUP BY p.id
                ORDER BY avg_rating DESC, p.create_date DESC, p.id DESC
            """

        #Only one page of results when a limit is given
        if limit is not None:
            sql += " LIMIT ? OFFSET ?"
            params.extend([limit, offset])

        rows = self.conn.execute(sql, tuple(params)).fetchall()
        return [dict(r) for r in rows]

    def count_posts(
        self,
        query: str = "",
        course_code: str = "",
        prof_name: str = "",
        resource_type: str = "",
        ) -> int:
        #Number of posts matching the filters (for pagination)
        where_sql, params = self._build_filters(query, course_code, prof_name, resource_type)
        row = self.conn.execute(
            f'SELECT COUNT(*) FROM "post" p WHERE {where_sql}',
            tuple(params),
            ).fetchone()
        return row[0]  
    
######################################################################################

#old search wont delete yet
    # def old_search_posts(
    #     self,
    #     query: str = "",
    #     course_code: str = "",
    #     prof_name: str = "",
    #     resource_type: str = "",
    #     ) -> list[dict]:
    #     #Filtering posts by keyword, course code, professor or resource type
    #     clauses = ["1 = 1"]
    #     params: list = []

    #     if course_code.strip():
    #         clauses.append("UPPER(p.course_code) = UPPER(?)")
    #         params.append(course_code.strip())

    #     if prof_name.strip():
    #         clauses.append("LOWER(p.prof_name) LIKE LOWER(?)")
    #         params.append(f"%{prof_name.strip()}%")

    #     if resource_type.strip():
    #         clauses.append("p.resource_type = ?")
    #         params.append(resource_type.strip())

    #     if query.strip():
    #         term = f"%{query.strip()}%"
    #         clauses.append(
    #             """
    #             (p.title LIKE ? OR p.description LIKE ?
    #             OR p.course_code LIKE ? OR p.prof_name LIKE ?)
    #             """
    #         )
    #         params.extend([term, term, term, term])

    #     where_sql = " AND ".join(clauses)
    #     rows = self.conn.execute(
    #         f"""
    #         SELECT p.*,
    #                u.username AS author_username,
    #                COALESCE(AVG(r.stars), 0.0) AS avg_rating,
    #                COUNT(DISTINCT r.user_id) AS rating_count,
    #                (SELECT COUNT(*) FROM "comment" c WHERE c.post_id = p.id) AS comment_count
    #             FROM "post" p
    #             JOIN "user" u ON u.id = p.user_id
    #             LEFT JOIN "rating" r ON r.post_id = p.id
    #             WHERE {where_sql}
    #             GROUP BY p.id
    #             ORDER BY avg_rating DESC, p.create_date DESC
    #             """,
    #         tuple(params),
    #         ).fetchall()
    #     return [dict(r) for r in rows]

######################################################################################

    def set_rating(self, user_id: int, post_id: int, stars: float) -> tuple[bool, str]:
        #Add or update a users star rating on a post
        if stars not in ALLOWED_STARS:
            return False, "Rating must be between 0.5 and 5.0 in 0.5 increments."

        post = self.conn.execute('SELECT id FROM "post" WHERE id = ?', (post_id,)).fetchone()
        if not post:
            return False, "Post not found."

        self.conn.execute(
            """
            INSERT INTO "rating" (user_id, post_id, stars)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id, post_id) DO UPDATE SET
                stars = excluded.stars,
                create_date = CURRENT_TIMESTAMP
            """,
            (user_id, post_id, stars),
            )
        self.conn.commit()
        return True, "Rating saved."

    def get_user_rating(self, user_id: int, post_id: int) -> float | None:
        #The rating this user gave this post, or None if they haven't rated it
        row = self.conn.execute(
            'SELECT stars FROM "rating" WHERE user_id = ? AND post_id = ?',
            (user_id, post_id),
            ).fetchone()
        return row["stars"] if row else None

    def add_comment(self, user_id: int, post_id: int, body: str) -> tuple[bool, str | int]:
        #Add comment to posts
        clean_body = body.strip()
        if not clean_body:
            return False, "Comment cannot be empty."

        post = self.conn.execute('SELECT id FROM "post" WHERE id = ?', (post_id,)).fetchone()
        if not post:
            return False, "Post not found."

        cur = self.conn.execute(
            """
            INSERT INTO "comment" (user_id, post_id, body)
            VALUES (?, ?, ?)
            """,
            (user_id, post_id, clean_body),
            )
        self.conn.commit()
        return True, int(cur.lastrowid)

    def get_comments(self, post_id: int) -> list[dict]:
        #Gets comments for a post in chronological order
        rows = self.conn.execute(
            """
            SELECT c.*, u.username, r.stars AS user_stars
            FROM "comment" c
            JOIN "user" u ON u.id = c.user_id
            LEFT JOIN "rating" r ON r.user_id = c.user_id AND r.post_id = c.post_id
            WHERE c.post_id = ?
            ORDER BY c.create_date ASC, c.id ASC
            """,
            (post_id,),
            ).fetchall()
        return[dict(r) for r in rows]

        #query to get the post owner and their contact info for notifications
    def get_post_owner(self, post_id: int) -> dict | None:
        #Post title plus the author's contact info, used for notifications
        row = self.conn.execute(
            """
            SELECT p.id, p.title, p.course_code, p.user_id, u.username, u.email
            FROM "post" p
            JOIN "user" u ON u.id = p.user_id
            WHERE p.id = ?
            """,
            (post_id,),
            ).fetchone()
        return dict(row) if row else None

    def delete_post(self, post_id: int, actor_id: int, actor_role: str) -> tuple[bool, str]:
        #Delete a post if requested by original poster or moderator
        row = self.conn.execute(
            'SELECT id, user_id, file_path FROM "post" WHERE id = ?',
            (post_id,),
            ).fetchone()
        if not row:
            return False, "Post not found."
        if row["user_id"] != actor_id and actor_role != "moderator":
            return False, "Not authorized to delete this post."

        self.conn.execute('DELETE FROM "post" WHERE id = ?', (post_id,))
        self.conn.commit()

        #Remove stored file on disk if it still exists
        file_path = Path(row["file_path"])
        if file_path.exists() and file_path.is_file():
            file_path.unlink()

        return True, "Post deleted."

    def get_courses_list(self) -> list[str]:
        #Get distinct course codes from posts
        rows = self.conn.execute(
            'SELECT DISTINCT course_code FROM "post" ORDER BY course_code'
            ).fetchall()
        return [r["course_code"] for r in rows]   

    def get_professors_list(self) -> list[str]:
        #Get distinct professor names from posts
        rows = self.conn.execute(
            'SELECT DISTINCT prof_name FROM "post" ORDER BY prof_name'
            ).fetchall()
        return [p["prof_name"] for p in rows]