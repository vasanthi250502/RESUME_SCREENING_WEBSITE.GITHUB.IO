# Resume Screening and Candidate Ranking System

A full-stack HR SaaS web application built with **Python Flask**, **SQLite**, **PyMuPDF**, **python-docx**, **HTML5**, **CSS3**, and **JavaScript**. It automates resume text extraction, candidate detail parsing, explainable skill matching, candidate ranking, and shortlisting.

---

## Features

- **Recruitment Dashboard (`/`)**: Live SQLite metrics (total resumes, job descriptions, candidates, screening results), matching score distribution summary, active job pipelines, and recent candidate activity.
- **Job Description Management (`/jobs`)**: Create, view, edit, and delete job descriptions with required skills and minimum years of experience. Editing a job automatically refreshes screening scores for linked candidates.
- **Multi-Resume Upload (`/upload`)**: Upload multiple `.pdf` and `.docx` resumes at once with extension, size (10 MB/file, 50 MB/batch), and binary signature validation. Rejects scanned/image-only/unreadable PDFs with a clear error message.
- **Real Backend Screening**: Extracts text using **PyMuPDF** (`pymupdf`) and **python-docx**, parses candidate name/email/phone/experience, extracts skills, and computes explainable matching percentages (`matched / required`) with matched and missing skill breakdowns.
- **Candidate Ranking (`/ranking`)**: Rank candidates by matching percentage, filter by job description or status, view matched/missing skills, and manually shortlist or update candidate status.
- **Candidates Directory & Profile (`/candidates`, `/candidates/<id>`)**: Search and filter candidates, view full extracted resume text, screen against additional jobs, save HR notes, and securely download original uploaded resumes.

---

## Project Structure

```text
Resume-Screening-System/
    app.py
    db.py
    resume_processor.py
    matcher.py
    database.db          # Created automatically on startup
    requirements.txt
    README.md
    uploads/             # Safe UUID-named resume storage (not publicly exposed)
    templates/
        base.html
        index.html
        jobs.html
        upload.html
        ranking.html
        candidates.html
        candidate_detail.html
    static/
        css/
            style.css
        js/
            script.js
```

---

## Installation & Running Instructions (Windows + VS Code)

### 1. Open the Project in VS Code
1. Extract `Resume-Screening-System.zip` on your Windows computer.
2. Launch **Visual Studio Code**.
3. Click **File > Open Folder...** and select the extracted `Resume-Screening-System` folder.
4. Open the integrated terminal in VS Code using **Terminal > New Terminal** (`Ctrl + ~`).

### 2. Create and Activate a Python Virtual Environment
Run the following commands in the VS Code terminal:

**Using PowerShell:**
```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```
*(If PowerShell blocks script execution, run `Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned` once, then activate again.)*

**Using Command Prompt (cmd):**
```cmd
python -m venv venv
venv\Scripts\activate.bat
```

### 3. Install Dependencies
```powershell
pip install --upgrade pip
pip install -r requirements.txt
```

### 4. Start the Flask Server
```powershell
python app.py
```
The SQLite database (`database.db`) and `uploads/` directory are initialized automatically on startup.

Open your browser and visit:
```text
http://127.0.0.1:5000
```

---

## Testing Every Major Feature

1. **Dashboard (`/`)**: Verify all four KPI cards reflect live SQLite counts and update after creating jobs and screening resumes.
2. **Job Description Management (`/jobs`)**: Create, edit, and delete jobs; confirm edits recalculate matching scores automatically.
3. **Resume Upload (`/upload`)**: Upload multiple `.pdf` and `.docx` resumes and verify extracted candidate details and match scores; test an invalid file or blank/scanned PDF to confirm rejection with clear error messages.
4. **Candidate Ranking (`/ranking`)**: Filter by job, sort by matching score, and click **Shortlist** to verify status persistence.
5. **Candidate Profile & Download (`/candidates/<id>`)**: Inspect matched/missing skills, extracted text, save HR reviewer notes, and click **Download Original Resume**.
