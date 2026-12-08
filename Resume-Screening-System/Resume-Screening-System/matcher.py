"""Explainable Python-based skill extraction and job matching engine."""

import re
from typing import Any, Dict, List, Optional

SKILL_ALIASES: Dict[str, List[str]] = {
    "Python": ["python", "py"],
    "Java": ["java"],
    "JavaScript": ["javascript", "js", "ecmascript"],
    "TypeScript": ["typescript", "ts"],
    "C": ["c programming", "ansi c"],
    "C++": ["c++", "cpp"],
    "C#": ["c#", "csharp"],
    ".NET": [".net", "dotnet", "asp.net"],
    "Go": ["golang"],
    "Rust": ["rust"],
    "Ruby": ["ruby", "ruby on rails", "rails"],
    "PHP": ["php", "laravel"],
    "Swift": ["swift"],
    "Kotlin": ["kotlin"],
    "Scala": ["scala"],
    "R": ["r programming", "rstudio"],
    "HTML5": ["html5", "html"],
    "CSS3": ["css3", "css"],
    "Tailwind CSS": ["tailwind", "tailwind css"],
    "Bootstrap": ["bootstrap"],
    "React": ["react", "reactjs", "react.js"],
    "Angular": ["angular", "angularjs"],
    "Vue.js": ["vue", "vuejs", "vue.js"],
    "Next.js": ["next.js", "nextjs"],
    "Node.js": ["node.js", "nodejs", "node"],
    "Express.js": ["express.js", "expressjs", "express"],
    "Flask": ["flask"],
    "Django": ["django"],
    "FastAPI": ["fastapi"],
    "Spring Boot": ["spring boot", "spring"],
    "REST API": ["rest api", "restful", "restful api", "rest apis"],
    "GraphQL": ["graphql"],
    "SQL": ["sql"],
    "SQLite": ["sqlite", "sqlite3"],
    "PostgreSQL": ["postgresql", "postgres"],
    "MySQL": ["mysql"],
    "SQL Server": ["sql server", "mssql", "t-sql"],
    "Oracle": ["oracle db", "pl/sql"],
    "MongoDB": ["mongodb", "mongo"],
    "Redis": ["redis"],
    "Elasticsearch": ["elasticsearch"],
    "PyMuPDF": ["pymupdf", "fitz"],
    "Pandas": ["pandas"],
    "NumPy": ["numpy"],
    "Scikit-learn": ["scikit-learn", "sklearn"],
    "TensorFlow": ["tensorflow"],
    "PyTorch": ["pytorch"],
    "Keras": ["keras"],
    "OpenCV": ["opencv"],
    "NLP": ["nlp", "natural language processing"],
    "Machine Learning": ["machine learning", "ml"],
    "Deep Learning": ["deep learning"],
    "Data Analysis": ["data analysis", "data analytics"],
    "Data Visualization": ["data visualization"],
    "Power BI": ["power bi", "powerbi"],
    "Tableau": ["tableau"],
    "Excel": ["excel", "microsoft excel", "ms excel"],
    "ETL": ["etl"],
    "Spark": ["apache spark", "pyspark", "spark"],
    "Hadoop": ["hadoop"],
    "Kafka": ["kafka", "apache kafka"],
    "Airflow": ["airflow", "apache airflow"],
    "AWS": ["aws", "amazon web services"],
    "Azure": ["azure", "microsoft azure"],
    "Google Cloud": ["google cloud", "gcp"],
    "Docker": ["docker"],
    "Kubernetes": ["kubernetes", "k8s"],
    "Terraform": ["terraform"],
    "Ansible": ["ansible"],
    "Jenkins": ["jenkins"],
    "GitHub Actions": ["github actions"],
    "CI/CD": ["ci/cd", "ci cd", "cicd"],
    "Linux": ["linux", "ubuntu", "bash"],
    "Git": ["git", "github", "gitlab", "bitbucket"],
    "Selenium": ["selenium"],
    "Pytest": ["pytest"],
    "Unit Testing": ["unit testing", "unit tests"],
    "JIRA": ["jira"],
    "Agile": ["agile", "scrum", "kanban"],
    "UI/UX": ["ui/ux", "ux/ui", "user experience", "user interface"],
    "Figma": ["figma"],
    "Communication": ["communication", "written communication", "verbal communication"],
    "Leadership": ["leadership", "team leadership"],
    "Project Management": ["project management"],
    "Problem Solving": ["problem solving", "problem-solving"],
    "Cybersecurity": ["cybersecurity", "information security", "infosec"],
    "Microservices": ["microservices"],
    "Object-Oriented Programming": ["oop", "object-oriented programming", "object oriented programming"],
    "HRIS": ["hris"],
    "Recruitment": ["recruitment", "talent acquisition", "recruiting"],
    "Onboarding": ["onboarding"],
    "Payroll": ["payroll"],
}

_ALIAS_TO_CANONICAL: Dict[str, str] = {}
for canonical, aliases in SKILL_ALIASES.items():
    _ALIAS_TO_CANONICAL[canonical.lower()] = canonical
    for alias in aliases:
        _ALIAS_TO_CANONICAL[alias.lower()] = canonical


def canonicalize_skill(raw_skill: str) -> str:
    """Normalize a skill string to its canonical display name if known."""
    cleaned = " ".join(raw_skill.strip().split())
    if not cleaned:
        return ""
    return _ALIAS_TO_CANONICAL.get(cleaned.lower(), cleaned)


def parse_required_skills(skills_input: str) -> List[str]:
    """Parse comma- or newline-separated skills into a deduplicated ordered list."""
    if not skills_input:
        return []
    raw_items = re.split(r"[,;\n]+", skills_input)
    result: List[str] = []
    seen_lower = set()
    for item in raw_items:
        cleaned = " ".join(item.strip().split())
        if not cleaned:
            continue
        key = cleaned.lower()
        if key not in seen_lower:
            seen_lower.add(key)
            result.append(cleaned)
    return result


def _term_in_text(term: str, text: str) -> bool:
    """Check if a skill term appears in text with safe token boundaries."""
    term = term.strip()
    if not term:
        return False

    escaped = re.escape(term)
    pattern = rf"(?<![A-Za-z0-9_+#.]){escaped}(?![A-Za-z0-9_+#.])"
    return re.search(pattern, text, re.IGNORECASE) is not None


def _get_search_variants(skill_name: str) -> List[str]:
    """Return all search terms (the skill itself plus known aliases) for matching."""
    cleaned = " ".join(skill_name.strip().split())
    if not cleaned:
        return []
    variants = [cleaned]
    canonical = _ALIAS_TO_CANONICAL.get(cleaned.lower())
    if canonical:
        if canonical not in variants:
            variants.append(canonical)
        for alias in SKILL_ALIASES.get(canonical, []):
            if alias not in variants:
                variants.append(alias)
    return variants


def extract_skills_from_text(text: str) -> List[str]:
    """Extract all recognized skills found in the given resume text."""
    if not text:
        return []

    found: List[str] = []
    if re.search(r"(?<![A-Za-z0-9_])Go(?![A-Za-z0-9_])", text):
        found.append("Go")

    for canonical, aliases in SKILL_ALIASES.items():
        if canonical in found:
            continue
        candidates = [canonical] + aliases
        for term in candidates:
            if term.lower() == "go":
                continue
            if _term_in_text(term, text):
                found.append(canonical)
                break

    return found


def evaluate_candidate_against_job(
    resume_text: str,
    extracted_skills: List[str],
    experience_years: Optional[float],
    job_required_skills_raw: str,
    min_experience: int = 0,
) -> Dict[str, Any]:
    """Compare resume text and skills against a job's requirements with explainable scoring."""
    required_skills = parse_required_skills(job_required_skills_raw)
    extracted_lower = {s.lower() for s in extracted_skills}
    extracted_canonical_lower = {canonicalize_skill(s).lower() for s in extracted_skills}

    matched_skills: List[str] = []
    missing_skills: List[str] = []

    for req_skill in required_skills:
        req_canonical = canonicalize_skill(req_skill)
        is_matched = (
            req_skill.lower() in extracted_lower
            or req_canonical.lower() in extracted_canonical_lower
        )

        if not is_matched:
            for variant in _get_search_variants(req_skill):
                if _term_in_text(variant, resume_text):
                    is_matched = True
                    break

        if is_matched:
            matched_skills.append(req_skill)
        else:
            missing_skills.append(req_skill)

    total_required = len(required_skills)
    matched_count = len(matched_skills)
    missing_count = len(missing_skills)

    if total_required > 0:
        match_percentage = round((matched_count / total_required) * 100.0, 1)
    else:
        match_percentage = 0.0

    matched_canonical_set = {canonicalize_skill(s).lower() for s in matched_skills}
    additional_skills = [
        s for s in extracted_skills if canonicalize_skill(s).lower() not in matched_canonical_set
    ]

    experience_met: Optional[bool] = None
    if min_experience <= 0:
        experience_met = True
    elif experience_years is not None:
        experience_met = experience_years >= float(min_experience)

    formula_summary = (
        f"{matched_count} of {total_required} required skills matched ({match_percentage}%)"
        if total_required > 0
        else "No required skills defined on this job"
    )

    explanation = {
        "matched_count": matched_count,
        "required_count": total_required,
        "missing_count": missing_count,
        "formula": formula_summary,
        "min_experience_required": int(min_experience or 0),
        "candidate_experience_detected": experience_years,
        "experience_met": experience_met,
        "additional_skills": additional_skills,
    }

    return {
        "match_percentage": match_percentage,
        "matched_skills": matched_skills,
        "missing_skills": missing_skills,
        "explanation": explanation,
    }
