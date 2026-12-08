"""Main Flask application for the Resume Screening and Candidate Ranking System."""

import json
import os
import uuid
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

from flask import (
    Flask,
    abort,
    flash,
    redirect,
    render_template,
    request,
    send_from_directory,
    url_for,
)
from werkzeug.exceptions import RequestEntityTooLarge
from werkzeug.utils import secure_filename

from db import BASE_DIR, DATABASE_PATH, get_connection, init_db, utc_now_iso
from matcher import (
    evaluate_candidate_against_job,
    extract_skills_from_text,
    parse_required_skills,
)
from resume_processor import (
    MAX_FILE_SIZE_BYTES,
    ResumeExtractionError,
    ResumeValidationError,
    extract_candidate_info,
    extract_resume_text,
    validate_file_upload,
)

UPLOAD_FOLDER = os.path.join(BASE_DIR, "uploads")
VALID_STATUSES = ("Screened", "Shortlisted", "Under Review", "Rejected")

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get(
    "FLASK_SECRET_KEY", "resume-screening-local-dev-key"
)
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
app.config["MAX_CONTENT_LENGTH"] = 50 * 1024 * 1024  # 50 MB total batch limit

os.makedirs(UPLOAD_FOLDER, exist_ok=True)
init_db(DATABASE_PATH)


def _safe_json_loads(raw_value: Optional[str], default: Any) -> Any:
    """Parse JSON safely, returning default on empty or malformed input."""
    if not raw_value:
        return default
    try:
        return json.loads(raw_value)
    except (TypeError, ValueError):
        return default


def _format_file_size(size_bytes: int) -> str:
    """Format byte count as a human-readable KB or MB string."""
    if size_bytes < 1024:
        return f"{size_bytes} B"
    if size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    return f"{size_bytes / (1024 * 1024):.2f} MB"


def _is_safe_local_redirect(target: Optional[str]) -> bool:
    """Allow redirects only to relative local paths on the same host."""
    if not target:
        return False
    parsed = urlparse(target)
    return not parsed.scheme and not parsed.netloc and target.startswith("/")


def _hydrate_screening_row(row: Any) -> Dict[str, Any]:
    """Convert a SQLite screening row into a template-ready dictionary."""
    item = dict(row)
    item["matched_skills_list"] = _safe_json_loads(item.get("matched_skills"), [])
    item["missing_skills_list"] = _safe_json_loads(item.get("missing_skills"), [])
    item["extracted_skills_list"] = _safe_json_loads(item.get("extracted_skills"), [])
    item["explanation_dict"] = _safe_json_loads(item.get("score_explanation"), {})
    return item


@app.context_processor
def inject_globals() -> Dict[str, Any]:
    """Expose common constants and helper functions to all Jinja templates."""
    return {
        "valid_statuses": VALID_STATUSES,
        "format_file_size": _format_file_size,
        "max_file_mb": MAX_FILE_SIZE_BYTES // (1024 * 1024),
    }


@app.errorhandler(RequestEntityTooLarge)
def handle_large_upload(_error: RequestEntityTooLarge):
    """Handle requests exceeding the global upload size limit."""
    flash(
        "Total upload size exceeds the 50 MB request limit. Please upload fewer or smaller files.",
        "error",
    )
    return redirect(url_for("upload_resumes"))


@app.errorhandler(404)
def handle_not_found(_error: Any):
    """Render clean 404 message and return to dashboard."""
    flash("The requested page or record was not found.", "error")
    return redirect(url_for("dashboard"))


@app.route("/")
def dashboard():
    """Render the main HR dashboard with live SQLite statistics."""
    conn = get_connection()
    try:
        stats = {
            "total_resumes": conn.execute("SELECT COUNT(*) FROM resumes").fetchone()[0],
            "total_jobs": conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0],
            "total_candidates": conn.execute("SELECT COUNT(*) FROM candidates").fetchone()[0],
            "total_screenings": conn.execute("SELECT COUNT(*) FROM screening_results").fetchone()[0],
            "shortlisted_count": conn.execute(
                "SELECT COUNT(*) FROM screening_results WHERE status = 'Shortlisted'"
            ).fetchone()[0],
            "avg_score": conn.execute(
                "SELECT COALESCE(ROUND(AVG(match_percentage), 1), 0) FROM screening_results"
            ).fetchone()[0],
        }

        score_summary = conn.execute(
            """
            SELECT
                COALESCE(SUM(CASE WHEN match_percentage >= 75 THEN 1 ELSE 0 END), 0) AS strong_count,
                COALESCE(SUM(CASE WHEN match_percentage >= 40 AND match_percentage < 75 THEN 1 ELSE 0 END), 0) AS moderate_count,
                COALESCE(SUM(CASE WHEN match_percentage < 40 THEN 1 ELSE 0 END), 0) AS low_count
            FROM screening_results
            """
        ).fetchone()

        recent_rows = conn.execute(
            """
            SELECT
                sr.id AS screening_id,
                sr.match_percentage,
                sr.matched_skills,
                sr.missing_skills,
                sr.score_explanation,
                sr.status,
                sr.screened_at,
                c.id AS candidate_id,
                c.name AS candidate_name,
                c.email AS candidate_email,
                c.extracted_skills,
                j.id AS job_id,
                j.title AS job_title,
                r.original_filename
            FROM screening_results sr
            JOIN candidates c ON sr.candidate_id = c.id
            JOIN jobs j ON sr.job_id = j.id
            JOIN resumes r ON c.resume_id = r.id
            ORDER BY sr.screened_at DESC, sr.id DESC
            LIMIT 8
            """
        ).fetchall()
        recent_activity = [_hydrate_screening_row(row) for row in recent_rows]

        job_summaries = conn.execute(
            """
            SELECT
                j.id,
                j.title,
                j.min_experience,
                COUNT(sr.id) AS candidate_count,
                COALESCE(ROUND(AVG(sr.match_percentage), 1), 0) AS avg_match,
                COALESCE(SUM(CASE WHEN sr.status = 'Shortlisted' THEN 1 ELSE 0 END), 0) AS shortlisted
            FROM jobs j
            LEFT JOIN screening_results sr ON j.id = sr.job_id
            GROUP BY j.id
            ORDER BY j.created_at DESC
            LIMIT 6
            """
        ).fetchall()
    finally:
        conn.close()

    return render_template(
        "index.html",
        stats=stats,
        score_summary=dict(score_summary) if score_summary else {"strong_count": 0, "moderate_count": 0, "low_count": 0},
        recent_activity=recent_activity,
        job_summaries=[dict(j) for j in job_summaries],
    )


@app.route("/jobs", methods=["GET"])
def jobs_page():
    """List all job descriptions and optionally populate an edit form."""
    edit_id = request.args.get("edit", type=int)
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT
                j.*,
                COUNT(sr.id) AS applicant_count,
                COALESCE(ROUND(AVG(sr.match_percentage), 1), 0) AS avg_score
            FROM jobs j
            LEFT JOIN screening_results sr ON j.id = sr.job_id
            GROUP BY j.id
            ORDER BY j.created_at DESC, j.id DESC
            """
        ).fetchall()

        jobs_list = []
        edit_job = None
        for row in rows:
            job_dict = dict(row)
            job_dict["skills_list"] = parse_required_skills(job_dict["required_skills"])
            jobs_list.append(job_dict)
            if edit_id and job_dict["id"] == edit_id:
                edit_job = job_dict

        if edit_id and edit_job is None:
            flash("The job you tried to edit could not be found.", "error")
    finally:
        conn.close()

    return render_template("jobs.html", jobs=jobs_list, edit_job=edit_job)


def _validate_job_form() -> Optional[Dict[str, Any]]:
    """Validate create/edit job form inputs and flash errors on invalid data."""
    title = request.form.get("title", "").strip()
    description = request.form.get("description", "").strip()
    required_skills_raw = request.form.get("required_skills", "").strip()
    min_exp_raw = request.form.get("min_experience", "0").strip()

    if not title:
        flash("Job title is required.", "error")
        return None
    if len(title) > 150:
        flash("Job title must be 150 characters or fewer.", "error")
        return None
    if not description:
        flash("Job description is required.", "error")
        return None

    skills_list = parse_required_skills(required_skills_raw)
    if not skills_list:
        flash("Please enter at least one required skill (comma-separated).", "error")
        return None

    try:
        min_experience = int(min_exp_raw)
        if min_experience < 0 or min_experience > 50:
            raise ValueError
    except ValueError:
        flash("Minimum experience must be a whole number between 0 and 50.", "error")
        return None

    return {
        "title": title,
        "description": description,
        "required_skills": ", ".join(skills_list),
        "min_experience": min_experience,
    }


@app.route("/jobs/create", methods=["POST"])
def create_job():
    """Create a new job description in SQLite."""
    payload = _validate_job_form()
    if not payload:
        return redirect(url_for("jobs_page"))

    now = utc_now_iso()
    conn = get_connection()
    try:
        conn.execute(
            """
            INSERT INTO jobs (title, description, required_skills, min_experience, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                payload["title"],
                payload["description"],
                payload["required_skills"],
                payload["min_experience"],
                now,
                now,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    flash(f"Job '{payload['title']}' created successfully.", "success")
    return redirect(url_for("jobs_page"))


@app.route("/jobs/<int:job_id>/edit", methods=["POST"])
def edit_job(job_id: int):
    """Update an existing job and recalculate screening scores for its candidates."""
    payload = _validate_job_form()
    if not payload:
        return redirect(url_for("jobs_page", edit=job_id))

    now = utc_now_iso()
    conn = get_connection()
    try:
        existing = conn.execute("SELECT id FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if not existing:
            flash("Job description not found.", "error")
            return redirect(url_for("jobs_page"))

        conn.execute(
            """
            UPDATE jobs
            SET title = ?, description = ?, required_skills = ?, min_experience = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                payload["title"],
                payload["description"],
                payload["required_skills"],
                payload["min_experience"],
                now,
                job_id,
            ),
        )

        linked_screenings = conn.execute(
            """
            SELECT sr.id, c.extracted_skills, c.experience_years, r.extracted_text
            FROM screening_results sr
            JOIN candidates c ON sr.candidate_id = c.id
            JOIN resumes r ON c.resume_id = r.id
            WHERE sr.job_id = ?
            """,
            (job_id,),
        ).fetchall()

        for sr in linked_screenings:
            extracted_skills = _safe_json_loads(sr["extracted_skills"], [])
            evaluation = evaluate_candidate_against_job(
                resume_text=sr["extracted_text"],
                extracted_skills=extracted_skills,
                experience_years=sr["experience_years"],
                job_required_skills_raw=payload["required_skills"],
                min_experience=payload["min_experience"],
            )
            conn.execute(
                """
                UPDATE screening_results
                SET match_percentage = ?, matched_skills = ?, missing_skills = ?,
                    score_explanation = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    evaluation["match_percentage"],
                    json.dumps(evaluation["matched_skills"]),
                    json.dumps(evaluation["missing_skills"]),
                    json.dumps(evaluation["explanation"]),
                    now,
                    sr["id"],
                ),
            )

        conn.commit()
    finally:
        conn.close()

    flash(
        f"Job '{payload['title']}' updated successfully. Associated screening scores were refreshed.",
        "success",
    )
    return redirect(url_for("jobs_page"))


@app.route("/jobs/<int:job_id>/delete", methods=["POST"])
def delete_job(job_id: int):
    """Delete a job description and its associated screening results."""
    conn = get_connection()
    try:
        row = conn.execute("SELECT title FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if not row:
            flash("Job description not found.", "error")
            return redirect(url_for("jobs_page"))
        conn.execute("DELETE FROM jobs WHERE id = ?", (job_id,))
        conn.commit()
        flash(f"Job '{row['title']}' deleted.", "success")
    finally:
        conn.close()

    return redirect(url_for("jobs_page"))


@app.route("/upload", methods=["GET", "POST"])
def upload_resumes():
    """Handle single or multi-file resume uploads and run backend screening."""
    conn = get_connection()
    try:
        jobs = [
            dict(j)
            for j in conn.execute(
                "SELECT id, title, required_skills, min_experience FROM jobs ORDER BY created_at DESC"
            ).fetchall()
        ]
    finally:
        conn.close()

    selected_job_id = request.args.get("job_id", type=int)
    upload_outcomes: List[Dict[str, Any]] = []

    if request.method == "POST":
        selected_job_id = request.form.get("job_id", type=int)
        files = request.files.getlist("resumes")

        if not selected_job_id:
            flash("Please select a target job description before uploading resumes.", "error")
            return render_template(
                "upload.html",
                jobs=jobs,
                selected_job_id=selected_job_id,
                upload_outcomes=upload_outcomes,
            )

        conn = get_connection()
        try:
            job_row = conn.execute("SELECT * FROM jobs WHERE id = ?", (selected_job_id,)).fetchone()
        finally:
            conn.close()

        if not job_row:
            flash("Selected job description was not found.", "error")
            return render_template(
                "upload.html",
                jobs=jobs,
                selected_job_id=None,
                upload_outcomes=upload_outcomes,
            )

        valid_files = [f for f in files if f and f.filename]
        if not valid_files:
            flash("Please choose at least one PDF or DOCX resume file to upload.", "error")
            return render_template(
                "upload.html",
                jobs=jobs,
                selected_job_id=selected_job_id,
                upload_outcomes=upload_outcomes,
            )

        success_count = 0
        error_count = 0

        for file_storage in valid_files:
            raw_name = file_storage.filename or "resume"
            safe_original = secure_filename(raw_name) or "resume"
            stored_path = ""

            try:
                file_bytes = file_storage.read()
                file_type = validate_file_upload(raw_name, file_bytes)
                extracted_text = extract_resume_text(file_bytes, file_type)
                candidate_info = extract_candidate_info(extracted_text, raw_name)
                extracted_skills = extract_skills_from_text(extracted_text)

                evaluation = evaluate_candidate_against_job(
                    resume_text=extracted_text,
                    extracted_skills=extracted_skills,
                    experience_years=candidate_info["experience_years"],
                    job_required_skills_raw=job_row["required_skills"],
                    min_experience=job_row["min_experience"],
                )

                stored_filename = f"{uuid.uuid4().hex}.{file_type}"
                stored_path = os.path.join(app.config["UPLOAD_FOLDER"], stored_filename)
                with open(stored_path, "wb") as out_file:
                    out_file.write(file_bytes)

                now = utc_now_iso()
                conn = get_connection()
                try:
                    cursor = conn.cursor()
                    cursor.execute(
                        """
                        INSERT INTO resumes (
                            original_filename, stored_filename, file_type, file_size, extracted_text, uploaded_at
                        )
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (
                            safe_original,
                            stored_filename,
                            file_type,
                            len(file_bytes),
                            extracted_text,
                            now,
                        ),
                    )
                    resume_id = cursor.lastrowid

                    cursor.execute(
                        """
                        INSERT INTO candidates (
                            resume_id, name, email, phone, extracted_skills, experience_years, created_at
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            resume_id,
                            candidate_info["name"],
                            candidate_info["email"],
                            candidate_info["phone"],
                            json.dumps(extracted_skills),
                            candidate_info["experience_years"],
                            now,
                        ),
                    )
                    candidate_id = cursor.lastrowid

                    cursor.execute(
                        """
                        INSERT INTO screening_results (
                            candidate_id, job_id, match_percentage, matched_skills, missing_skills,
                            score_explanation, status, notes, screened_at, updated_at
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            candidate_id,
                            job_row["id"],
                            evaluation["match_percentage"],
                            json.dumps(evaluation["matched_skills"]),
                            json.dumps(evaluation["missing_skills"]),
                            json.dumps(evaluation["explanation"]),
                            "Screened",
                            "",
                            now,
                            now,
                        ),
                    )
                    conn.commit()
                except Exception:
                    conn.rollback()
                    if stored_path and os.path.exists(stored_path):
                        os.remove(stored_path)
                    raise
                finally:
                    conn.close()

                success_count += 1
                upload_outcomes.append(
                    {
                        "ok": True,
                        "filename": raw_name,
                        "candidate_id": candidate_id,
                        "candidate_name": candidate_info["name"],
                        "candidate_email": candidate_info["email"],
                        "match_percentage": evaluation["match_percentage"],
                        "matched_skills": evaluation["matched_skills"],
                        "missing_skills": evaluation["missing_skills"],
                    }
                )
            except (ResumeValidationError, ResumeExtractionError) as exc:
                error_count += 1
                upload_outcomes.append(
                    {
                        "ok": False,
                        "filename": raw_name,
                        "error": str(exc),
                    }
                )
            except Exception as exc:
                error_count += 1
                upload_outcomes.append(
                    {
                        "ok": False,
                        "filename": raw_name,
                        "error": f"Unexpected processing error: {exc}",
                    }
                )

        if success_count > 0 and error_count == 0:
            flash(
                f"Successfully uploaded and screened {success_count} resume(s) for '{job_row['title']}'.",
                "success",
            )
        elif success_count > 0 and error_count > 0:
            flash(
                f"Processed {success_count} resume(s) successfully, while {error_count} file(s) failed validation or text extraction.",
                "warning",
            )
        else:
            flash(
                f"Upload failed for {error_count} file(s). Review the details below.",
                "error",
            )

    return render_template(
        "upload.html",
        jobs=jobs,
        selected_job_id=selected_job_id,
        upload_outcomes=upload_outcomes,
    )


@app.route("/ranking")
def ranking_page():
    """Display candidates ranked by matching score with job, status, and sort filters."""
    job_id = request.args.get("job_id", type=int)
    status_filter = request.args.get("status", "").strip()
    sort_by = request.args.get("sort", "score_desc").strip()

    order_clauses = {
        "score_desc": "sr.match_percentage DESC, sr.screened_at DESC",
        "score_asc": "sr.match_percentage ASC, sr.screened_at DESC",
        "recent": "sr.screened_at DESC, sr.match_percentage DESC",
    }
    order_sql = order_clauses.get(sort_by, order_clauses["score_desc"])
    if sort_by not in order_clauses:
        sort_by = "score_desc"

    conn = get_connection()
    try:
        jobs = [
            dict(j)
            for j in conn.execute("SELECT id, title FROM jobs ORDER BY created_at DESC").fetchall()
        ]

        query = """
            SELECT
                sr.id AS screening_id,
                sr.match_percentage,
                sr.matched_skills,
                sr.missing_skills,
                sr.score_explanation,
                sr.status,
                sr.screened_at,
                c.id AS candidate_id,
                c.name AS candidate_name,
                c.email AS candidate_email,
                c.experience_years,
                c.extracted_skills,
                j.id AS job_id,
                j.title AS job_title,
                r.original_filename
            FROM screening_results sr
            JOIN candidates c ON sr.candidate_id = c.id
            JOIN jobs j ON sr.job_id = j.id
            JOIN resumes r ON c.resume_id = r.id
            WHERE 1=1
        """
        params: List[Any] = []
        if job_id:
            query += " AND sr.job_id = ?"
            params.append(job_id)
        if status_filter in VALID_STATUSES:
            query += " AND sr.status = ?"
            params.append(status_filter)
        else:
            status_filter = ""

        query += f" ORDER BY {order_sql}"
        rows = conn.execute(query, params).fetchall()
        rankings = [_hydrate_screening_row(r) for r in rows]
    finally:
        conn.close()

    return render_template(
        "ranking.html",
        jobs=jobs,
        rankings=rankings,
        selected_job_id=job_id,
        selected_status=status_filter,
        selected_sort=sort_by,
    )


@app.route("/candidates")
def candidates_page():
    """List all uploaded candidates with search and job/status filtering."""
    search_query = request.args.get("q", "").strip()
    job_id = request.args.get("job_id", type=int)
    status_filter = request.args.get("status", "").strip()

    conn = get_connection()
    try:
        jobs = [
            dict(j)
            for j in conn.execute("SELECT id, title FROM jobs ORDER BY created_at DESC").fetchall()
        ]

        query = """
            SELECT
                c.id AS candidate_id,
                c.name AS candidate_name,
                c.email AS candidate_email,
                c.phone AS candidate_phone,
                c.extracted_skills,
                c.experience_years,
                c.created_at,
                r.id AS resume_id,
                r.original_filename,
                r.file_type,
                r.file_size,
                sr.id AS screening_id,
                sr.match_percentage,
                sr.matched_skills,
                sr.missing_skills,
                sr.score_explanation,
                sr.status,
                sr.screened_at,
                j.id AS job_id,
                j.title AS job_title
            FROM candidates c
            JOIN resumes r ON c.resume_id = r.id
            LEFT JOIN screening_results sr ON sr.id = (
                SELECT sr2.id
                FROM screening_results sr2
                WHERE sr2.candidate_id = c.id
                ORDER BY sr2.match_percentage DESC, sr2.screened_at DESC
                LIMIT 1
            )
            LEFT JOIN jobs j ON sr.job_id = j.id
            WHERE 1=1
        """
        params: List[Any] = []
        if search_query:
            like = f"%{search_query}%"
            query += (
                " AND (c.name LIKE ? OR c.email LIKE ? OR c.extracted_skills LIKE ? OR r.original_filename LIKE ?)"
            )
            params.extend([like, like, like, like])
        if job_id:
            query += " AND EXISTS (SELECT 1 FROM screening_results sr3 WHERE sr3.candidate_id = c.id AND sr3.job_id = ?)"
            params.append(job_id)
        if status_filter in VALID_STATUSES:
            query += " AND sr.status = ?"
            params.append(status_filter)
        else:
            status_filter = ""

        query += " ORDER BY c.created_at DESC, c.id DESC"
        rows = conn.execute(query, params).fetchall()
        candidates = [_hydrate_screening_row(r) for r in rows]
    finally:
        conn.close()

    return render_template(
        "candidates.html",
        candidates=candidates,
        jobs=jobs,
        search_query=search_query,
        selected_job_id=job_id,
        selected_status=status_filter,
    )


@app.route("/candidates/<int:candidate_id>")
def candidate_detail(candidate_id: int):
    """Display full candidate profile, screening breakdowns, and resume preview."""
    conn = get_connection()
    try:
        candidate_row = conn.execute(
            """
            SELECT
                c.*,
                r.original_filename,
                r.stored_filename,
                r.file_type,
                r.file_size,
                r.extracted_text,
                r.uploaded_at
            FROM candidates c
            JOIN resumes r ON c.resume_id = r.id
            WHERE c.id = ?
            """,
            (candidate_id,),
        ).fetchone()

        if not candidate_row:
            abort(404)

        candidate = dict(candidate_row)
        candidate["extracted_skills_list"] = _safe_json_loads(
            candidate.get("extracted_skills"), []
        )

        screening_rows = conn.execute(
            """
            SELECT
                sr.id AS screening_id,
                sr.match_percentage,
                sr.matched_skills,
                sr.missing_skills,
                sr.score_explanation,
                sr.status,
                sr.notes,
                sr.screened_at,
                sr.updated_at,
                j.id AS job_id,
                j.title AS job_title,
                j.min_experience,
                j.required_skills,
                c.extracted_skills
            FROM screening_results sr
            JOIN jobs j ON sr.job_id = j.id
            JOIN candidates c ON sr.candidate_id = c.id
            WHERE sr.candidate_id = ?
            ORDER BY sr.match_percentage DESC, sr.screened_at DESC
            """,
            (candidate_id,),
        ).fetchall()
        screenings = [_hydrate_screening_row(r) for r in screening_rows]

        all_jobs = [
            dict(j)
            for j in conn.execute("SELECT id, title FROM jobs ORDER BY created_at DESC").fetchall()
        ]
    finally:
        conn.close()

    return render_template(
        "candidate_detail.html",
        candidate=candidate,
        screenings=screenings,
        all_jobs=all_jobs,
    )


@app.route("/candidates/<int:candidate_id>/screen", methods=["POST"])
def screen_existing_candidate(candidate_id: int):
    """Screen an already-uploaded candidate against another job description."""
    job_id = request.form.get("job_id", type=int)
    if not job_id:
        flash("Please select a job to screen this candidate against.", "error")
        return redirect(url_for("candidate_detail", candidate_id=candidate_id))

    conn = get_connection()
    try:
        candidate = conn.execute(
            """
            SELECT c.*, r.extracted_text
            FROM candidates c
            JOIN resumes r ON c.resume_id = r.id
            WHERE c.id = ?
            """,
            (candidate_id,),
        ).fetchone()
        job = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if not candidate or not job:
            flash("Candidate or job description not found.", "error")
            return redirect(url_for("candidates_page"))

        extracted_skills = _safe_json_loads(candidate["extracted_skills"], [])
        evaluation = evaluate_candidate_against_job(
            resume_text=candidate["extracted_text"],
            extracted_skills=extracted_skills,
            experience_years=candidate["experience_years"],
            job_required_skills_raw=job["required_skills"],
            min_experience=job["min_experience"],
        )

        now = utc_now_iso()
        existing_sr = conn.execute(
            "SELECT id FROM screening_results WHERE candidate_id = ? AND job_id = ?",
            (candidate_id, job_id),
        ).fetchone()

        if existing_sr:
            conn.execute(
                """
                UPDATE screening_results
                SET match_percentage = ?, matched_skills = ?, missing_skills = ?,
                    score_explanation = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    evaluation["match_percentage"],
                    json.dumps(evaluation["matched_skills"]),
                    json.dumps(evaluation["missing_skills"]),
                    json.dumps(evaluation["explanation"]),
                    now,
                    existing_sr["id"],
                ),
            )
            flash(f"Updated screening score for '{job['title']}'.", "success")
        else:
            conn.execute(
                """
                INSERT INTO screening_results (
                    candidate_id, job_id, match_percentage, matched_skills, missing_skills,
                    score_explanation, status, notes, screened_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    candidate_id,
                    job_id,
                    evaluation["match_percentage"],
                    json.dumps(evaluation["matched_skills"]),
                    json.dumps(evaluation["missing_skills"]),
                    json.dumps(evaluation["explanation"]),
                    "Screened",
                    "",
                    now,
                    now,
                ),
            )
            flash(f"Screened candidate for '{job['title']}' ({evaluation['match_percentage']}% match).", "success")
        conn.commit()
    finally:
        conn.close()

    return redirect(url_for("candidate_detail", candidate_id=candidate_id))


@app.route("/screening/<int:screening_id>/status", methods=["POST"])
def update_screening_status(screening_id: int):
    """Update screening status (e.g., Shortlisted) and optional reviewer notes."""
    new_status = request.form.get("status", "").strip()
    notes = request.form.get("notes")
    next_url = request.form.get("next")

    if new_status not in VALID_STATUSES:
        flash("Invalid screening status selected.", "error")
        return redirect(next_url if _is_safe_local_redirect(next_url) else url_for("ranking_page"))

    now = utc_now_iso()
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT id, candidate_id FROM screening_results WHERE id = ?", (screening_id,)
        ).fetchone()
        if not row:
            flash("Screening record not found.", "error")
            return redirect(url_for("ranking_page"))

        if notes is not None:
            conn.execute(
                "UPDATE screening_results SET status = ?, notes = ?, updated_at = ? WHERE id = ?",
                (new_status, notes.strip(), now, screening_id),
            )
        else:
            conn.execute(
                "UPDATE screening_results SET status = ?, updated_at = ? WHERE id = ?",
                (new_status, now, screening_id),
            )
        conn.commit()
        candidate_id = row["candidate_id"]
    finally:
        conn.close()

    flash(f"Candidate status updated to '{new_status}'.", "success")
    if _is_safe_local_redirect(next_url):
        return redirect(next_url)
    return redirect(url_for("candidate_detail", candidate_id=candidate_id))


@app.route("/candidates/<int:candidate_id>/download")
def download_resume(candidate_id: int):
    """Safely download the candidate's original uploaded resume file."""
    conn = get_connection()
    try:
        row = conn.execute(
            """
            SELECT r.original_filename, r.stored_filename
            FROM candidates c
            JOIN resumes r ON c.resume_id = r.id
            WHERE c.id = ?
            """,
            (candidate_id,),
        ).fetchone()
    finally:
        conn.close()

    if not row:
        abort(404)

    stored_filename = os.path.basename(row["stored_filename"])
    upload_dir = os.path.abspath(app.config["UPLOAD_FOLDER"])
    target_path = os.path.abspath(os.path.join(upload_dir, stored_filename))

    if not target_path.startswith(upload_dir + os.sep) or not os.path.isfile(target_path):
        flash("The original resume file could not be found on disk.", "error")
        return redirect(url_for("candidate_detail", candidate_id=candidate_id))

    return send_from_directory(
        upload_dir,
        stored_filename,
        as_attachment=True,
        download_name=row["original_filename"],
    )


@app.route("/candidates/<int:candidate_id>/delete", methods=["POST"])
def delete_candidate(candidate_id: int):
    """Delete a candidate, their resume record, screening results, and stored file."""
    conn = get_connection()
    try:
        row = conn.execute(
            """
            SELECT c.name, r.id AS resume_id, r.stored_filename
            FROM candidates c
            JOIN resumes r ON c.resume_id = r.id
            WHERE c.id = ?
            """,
            (candidate_id,),
        ).fetchone()
        if not row:
            flash("Candidate record not found.", "error")
            return redirect(url_for("candidates_page"))

        conn.execute("DELETE FROM resumes WHERE id = ?", (row["resume_id"],))
        conn.commit()
    finally:
        conn.close()

    stored_filename = os.path.basename(row["stored_filename"])
    upload_dir = os.path.abspath(app.config["UPLOAD_FOLDER"])
    target_path = os.path.abspath(os.path.join(upload_dir, stored_filename))
    if target_path.startswith(upload_dir + os.sep) and os.path.isfile(target_path):
        os.remove(target_path)

    flash(f"Candidate '{row['name']}' and their uploaded resume were deleted.", "success")
    return redirect(url_for("candidates_page"))


if __name__ == "__main__":
    host = os.environ.get("FLASK_HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "5000"))
    debug = os.environ.get("FLASK_DEBUG", "1") == "1"
    app.run(debug=debug, host=host, port=port)
