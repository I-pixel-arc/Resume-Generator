import os
import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import List, Dict, Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

# ========= LaTeX TEMPLATE (your desired style) =========

TEMPLATE = r"""
\documentclass[a4paper,12pt]{article}

\usepackage{url}
\usepackage{parskip}

\RequirePackage{color}
\RequirePackage{graphicx}
\usepackage[usenames,dvipsnames]{xcolor}
\usepackage[scale=0.9]{geometry}

\usepackage{tabularx}
\usepackage{enumitem}

\newcolumntype{C}{>{\centering\arraybackslash}X}

\usepackage{supertabular}
\usepackage{tabularx}
\newlength{\fullcollw}
\setlength{\fullcollw}{0.47\textwidth}

\usepackage{titlesec}
\usepackage{multicol}
\usepackage{multirow}

\titleformat{\section}{\Large\scshape\raggedright}{}{0em}{}[\titlerule]
\titlespacing{\section}{0pt}{10pt}{10pt}

\usepackage[style=authoryear,sorting=ynt,maxbibnames=2]{biblatex}

\usepackage[unicode, draft=false]{hyperref}
\definecolor{linkcolour}{rgb}{0,0.2,0.6}
\hypersetup{colorlinks,breaklinks,urlcolor=linkcolour,linkcolor=linkcolour}
\addbibresource{citations.bib}
\setlength\bibitemsep{1em}

\usepackage{fontawesome5}

\newenvironment{jobshort}[2]
{
    \begin{tabularx}{\linewidth}{@{}l X r@{}}
        \textbf{#1} & \hfill & #2 \\[3.75pt]
    \end{tabularx}
}
{}

\newenvironment{joblong}[2]
{
    \begin{tabularx}{\linewidth}{@{}l X r@{}}
        \textbf{#1} & \hfill & #2 \\[3.75pt]
    \end{tabularx}
    \begin{minipage}[t]{\linewidth}
    \begin{itemize}[nosep,after=\strut,leftmargin=1em,itemsep=3pt,label=--]
}
{
    \end{itemize}
    \end{minipage}
}

\begin{document}

\pagestyle{empty}

\begin{tabularx}{\linewidth}{@{} C @{}}
\Huge{<<NAME>>} \\[7.5pt]
<<LINKS>> \\
\end{tabularx}

\section{Summary}
<<SUMMARY>>

\section{Work Experience}
<<WORK_SECTION>>

\section{Projects}
<<PROJECTS_SECTION>>

\section{Education}
\begin{tabularx}{\linewidth}{@{}l X@{}} 
<<EDU_SECTION>>
\end{tabularx}

\section{Publications}
\begin{refsection}[citations.bib]
\nocite{*}
\printbibliography[heading=none]
\end{refsection}

\section{Skills}
\begin{tabularx}{\linewidth}{@{}l X@{}}
<<SKILLS_SECTION>>
\end{tabularx}

\vfill
\center{\footnotesize Last updated: \today}

\end{document}
"""


# ========= Pydantic models for student data =========

class Links(BaseModel):
    github: Optional[str] = None
    github_username: Optional[str] = None
    linkedin: Optional[str] = None
    linkedin_username: Optional[str] = None
    website: Optional[str] = None
    website_name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None


class ExperienceItem(BaseModel):
    position: str
    company: str
    period: str
    description: Optional[str] = None
    bullets: Optional[List[str]] = None  # if provided → joblong


class ProjectItem(BaseModel):
    name: str
    link: str
    description: str


class EducationItem(BaseModel):
    period: str
    degree: str
    school: str
    extra: str  # e.g. "GPA: 4.0/4.0"


class StudentData(BaseModel):
    name: str
    links: Links
    summary: str
    experience: List[ExperienceItem]
    projects: List[ProjectItem]
    education: List[EducationItem]
    skills: Dict[str, List[str]]  # category: [skills]


# ========= Builders for LaTeX snippets =========


def build_links(links: Links) -> str:
    parts = []
    if links.github:
        parts.append(
            f"\\href{{{links.github}}}{{\\faGithub\\ {links.github_username or links.github}}}"
        )
    if links.linkedin:
        parts.append(
            f"\\href{{{links.linkedin}}}{{\\faLinkedin\\ {links.linkedin_username or links.linkedin}}}"
        )
    if links.website:
        parts.append(
            f"\\href{{{links.website}}}{{\\faGlobe\\ {links.website_name or links.website}}}"
        )
    if links.email:
        parts.append(
            f"\\href{{mailto:{links.email}}}{{\\faEnvelope\\ {links.email}}}"
        )
    if links.phone:
        parts.append(
            f"\\href{{tel:{links.phone}}}{{\\faMobile\\ {links.phone}}}"
        )
    return " \\ $|$ \\ ".join(parts) if parts else ""


def build_work(experience: List[ExperienceItem]) -> str:
    out = ""
    for job in experience:
        if job.bullets:
            out += (
                f"\\begin{{joblong}}{{{job.position} at {job.company}}}"
                f"{{{job.period}}}\n"
            )
            for b in job.bullets:
                out += f"    \\item {b}\n"
            out += "\\end{joblong}\n\n"
        else:
            desc = job.description or ""
            out += (
                f"\\begin{{jobshort}}{{{job.position} at {job.company}}}"
                f"{{{job.period}}}\n"
                f"{desc}\n"
                "\\end{jobshort}\n\n"
            )
    return out or " "  # avoid empty placeholder


def build_projects(projects: List[ProjectItem]) -> str:
    out = ""
    for p in projects:
        out += (
            "\\begin{tabularx}{\\linewidth}{ @{}l r@{} }\n"
            f"\\textbf{{{p.name}}} & \\hfill \\href{{{p.link}}}{{Link to Demo}} \\\\[3.75pt]\n"
            f"\\multicolumn{{2}}{{@{{}}X@{{}}}}{{{p.description}}}  \\\\\n"
            "\\end{tabularx}\n\n"
        )
    return out or " "


def build_education(edu: List[EducationItem]) -> str:
    out = ""
    for e in edu:
        out += (
            f"{e.period} & {e.degree} at \\textbf{{{e.school}}} "
            f"\\hfill \\normalsize ({e.extra}) \\\\\n\n"
        )
    return out or " "


def build_skills(skills: Dict[str, List[str]]) -> str:
    out = ""
    for cat, items in skills.items():
        out += (
            f"{cat} &  \\normalsize{{{', '.join(items)}}}\\\\\n"
        )
    return out or " "


# ========= LaTeX compilation =========


def compile_latex(tex_path: Path) -> Path:
    # Use MiKTeX xelatex; adjust if path differs
    engine = r"C:\Program Files\MiKTeX\miktex\bin\x64\xelatex.exe"

    workdir = tex_path.parent
    pdf_path = workdir / "resume.pdf"

    proc = subprocess.run(
        [engine, "-interaction=nonstopmode", tex_path.name],
        cwd=str(workdir),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True
    )

    # Print logs for debugging (optional)
    print(proc.stdout)
    print(proc.stderr)

    if not pdf_path.exists():
        raise RuntimeError("LaTeX did not produce a PDF. Check log above.")

    return pdf_path


def generate_resume_pdf(student: StudentData) -> Path:
    """Render LaTeX and compile to PDF, return path to PDF file."""
    links = build_links(student.links)
    work = build_work(student.experience)
    projects = build_projects(student.projects)
    education = build_education(student.education)
    skills = build_skills(student.skills)

    tex = (
        TEMPLATE
        .replace("<<NAME>>", student.name)
        .replace("<<LINKS>>", links)
        .replace("<<SUMMARY>>", student.summary)
        .replace("<<WORK_SECTION>>", work)
        .replace("<<PROJECTS_SECTION>>", projects)
        .replace("<<EDU_SECTION>>", education)
        .replace("<<SKILLS_SECTION>>", skills)
    )

    tmpdir = Path(tempfile.mkdtemp())
    tex_file = tmpdir / "resume.tex"
    tex_file.write_text(tex, encoding="utf-8")

    # copy citations.bib if exists (same folder as app)
    here = Path(__file__).parent
    bib = here / "citations.bib"
    if bib.exists():
        shutil.copy(bib, tmpdir / "citations.bib")

    pdf_path = compile_latex(tex_file)
    return pdf_path  # in tmpdir


# ========= FastAPI app =========

app = FastAPI(title="Student Resume Generator")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/resume", response_class=FileResponse)
def create_resume(student: StudentData):
    """
    Takes student data JSON and returns a compiled PDF resume.
    """
    try:
        pdf_path = generate_resume_pdf(student)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

    # Use FileResponse; FastAPI will stream it
    return FileResponse(
        path=str(pdf_path),
        media_type="application/pdf",
        filename="resume.pdf"
    )