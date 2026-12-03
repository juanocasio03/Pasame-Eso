--PasameEso database schema (System Design, Section 5)
--Made by: Juan Ocasio
--Date: 11/23/2026

-- Change the database ONLY by editing this file and deleting 

BEGIN TRANSACTION;

--Table for user comments on posts
CREATE TABLE IF NOT EXISTS "comment" (
	"id"		INTEGER,
	"user_id"	INTEGER NOT NULL,
	"post_id"	INTEGER NOT NULL,
	"body"		TEXT NOT NULL,
	"create_date"	TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
	PRIMARY KEY("id" AUTOINCREMENT),
	FOREIGN KEY("post_id") REFERENCES "post"("id") ON DELETE CASCADE,
	FOREIGN KEY("user_id") REFERENCES "user"("id") ON DELETE CASCADE
);

--Table for posts 
CREATE TABLE IF NOT EXISTS "post" (
	"id"	INTEGER,
	"user_id"	INTEGER NOT NULL,
	"title"	TEXT NOT NULL CHECK(length("title") <= 100),
	"resource_type"	TEXT NOT NULL CHECK("resource_type" IN ('class_notes', 'practice_exam', 'study_guide', 'practice_exercises')),
	"course_code"	TEXT NOT NULL CHECK("course_code" GLOB '[A-Z][A-Z][A-Z][A-Z][0-9][0-9][0-9][0-9]'), -- match UPR coursecode format e.g CCOM4020
	"prof_name"	TEXT NOT NULL CHECK(length("prof_name") <= 25),
	"description"	TEXT CHECK(length("prof_name") <= 3000),
	"file_path"	TEXT NOT NULL,
	"file_hash"	TEXT NOT NULL,
	"file_format"	TEXT NOT NULL,
	"file_size"	INTEGER NOT NULL,
	"create_date"	TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
	"update_date"	TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
	UNIQUE("course_code","file_hash"),
	PRIMARY KEY("id" AUTOINCREMENT),
	FOREIGN KEY("user_id") REFERENCES "user"("id") ON DELETE CASCADE
);

--Table for user ratings on posts
CREATE TABLE IF NOT EXISTS "rating" (
	"user_id"	INTEGER NOT NULL,
	"post_id"	INTEGER NOT NULL,
	"stars"	REAL NOT NULL CHECK("stars" IN (0.5, 1, 1.5, 2, 2.5, 3, 3.5, 4, 4.5, 5)),
	"create_date"	TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
	PRIMARY KEY("user_id","post_id"),
	FOREIGN KEY("post_id") REFERENCES "post"("id") ON DELETE CASCADE,
	FOREIGN KEY("user_id") REFERENCES "user"("id") ON DELETE CASCADE
);

--Table for user accounts
CREATE TABLE IF NOT EXISTS "report" (
	"id"	INTEGER,
	"reporter_id"	INTEGER NOT NULL,
	"post_id"	INTEGER NOT NULL,
	"reason"	TEXT NOT NULL CHECK("reason" IN ('innapropriate', 'incorrect', 'plagiarism', 'duplicate', 'other')),
	"description"	TEXT CHECK(length("description") <= 300),
	"status"	TEXT NOT NULL DEFAULT 'pending' CHECK("status" IN ('pending', 'viewed', 'resolved')),
	"create_date"	TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
	PRIMARY KEY("id" AUTOINCREMENT),
	UNIQUE("post_id","reporter_id"),
	FOREIGN KEY("post_id") REFERENCES "post"("id") ON DELETE CASCADE,
	FOREIGN KEY("reporter_id") REFERENCES "user"("id") ON DELETE CASCADE
);

--Table for user accounts
CREATE TABLE IF NOT EXISTS "user" (
	"id"	INTEGER,
	"email"	TEXT NOT NULL CHECK(length("email") <= 64) UNIQUE,
	"username"	TEXT NOT NULL CHECK(length("username") <= 32) UNIQUE,
	"password_hash"	 NOT NULL,
	"role"	TEXT NOT NULL DEFAULT 'contributor' CHECK("role" IN ('contributor', 'moderator')),
	"is_active"	INTEGER NOT NULL DEFAULT 1,
	"failed_log_attempts"	INTEGER NOT NULL DEFAULT 0,
	"lock_until"	TIMESTAMP,
	"create_date"	TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
	PRIMARY KEY("id" AUTOINCREMENT)
);

--indexes for faster searching
--index for searching posts by course code, professor, and creation date
CREATE INDEX IF NOT EXISTS "idx_posts_course" ON "post" (
	"course_code"
);
CREATE INDEX IF NOT EXISTS "idx_posts_created" ON "post" (
	"create_date"
);
CREATE INDEX IF NOT EXISTS "idx_posts_professor" ON "post" (
	"prof_name"
);
CREATE INDEX IF NOT EXISTS "idx_report_status" ON "report" (
	"status"
);
COMMIT;
