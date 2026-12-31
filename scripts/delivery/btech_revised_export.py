"""Compile REVISED B.Tech Project Report (Times New Roman, shaded tables, flat vector diagrams)."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Any

from scripts.delivery.btech_export import (
    _create_styled_reference_docx,
    _md_escape,
    _postprocess_docx_borders,
    _tex_escape,
)
from scripts.delivery.btech_revised_sections import (
    PROJECT_META,
    RevisedSectionDoc,
    build_revised_report_ir,
)
from scripts.delivery.btech_revised_tables import RevisedFigureSpec, RevisedTableSpec
from scripts.delivery.loader import ROOT, load_all_verified_facts

DELIVERY = ROOT / "final_delivery"
FIG_DIR = DELIVERY / "figures"
REV_FIG_DIR = DELIVERY / "figures_revised"
TEX_BUILD_DIR = ROOT / "runtime" / "tmp" / "btech_revised_tex"


def _tex_preamble() -> str:
    return r"""\documentclass[11pt,a4paper]{report}
\usepackage{fontspec}
\usepackage{amsmath,amssymb}
\usepackage{booktabs,longtable,array}
\usepackage{xcolor}
\usepackage[a4paper,left=0.80in,right=0.80in,top=0.76in,bottom=0.84in,footskip=0.30in]{geometry}
\usepackage{graphicx,caption,tikz}
\usepackage[colorlinks=true,linkcolor=black,urlcolor=black,citecolor=black]{hyperref}

\setmainfont{Times New Roman}
\setsansfont{Calibri}
\setmonofont{Consolas}

\definecolor{HeaderBg}{HTML}{EEF2F7}
\definecolor{FooterText}{HTML}{475569}
\definecolor{NavyAccent}{HTML}{1E3A5F}

\renewcommand{\baselinestretch}{1.18}\selectfont
\setlength{\parindent}{0pt}
\setlength{\parskip}{6pt}
\setlength{\emergencystretch}{2.5em}
\raggedbottom

% Single continuous rectangular border frame on every page
\AddToHook{shipout/background}{%
  \begin{tikzpicture}[remember picture,overlay]
    \draw[line width=0.8pt,black]
      ([xshift=0.52in,yshift=-0.46in]current page.north west)
      rectangle
      ([xshift=-0.52in,yshift=0.46in]current page.south east);
  \end{tikzpicture}%
}

% Subtle academic footer inside the frame
\makeatletter
\def\ps@reportfooter{%
  \let\@oddhead\@empty
  \let\@evenhead\@empty
  \def\@oddfoot{\fontsize{9}{11}\selectfont\color{FooterText}22AIE312 -- Big Data\hfill Project Report\hspace{0.6em}|\hspace{0.6em}\textbf{\color{black}\thepage}}%
  \def\@evenfoot{\@oddfoot}%
}
\let\ps@plain\ps@reportfooter

% Centered uppercase CHAPTER headings
\def\@makechapterhead#1{%
  \vspace*{2pt}%
  {\parindent \z@ \centering \normalfont
    \fontsize{14}{17}\selectfont\bfseries CHAPTER \thechapter\par
    \vspace{4pt}%
    \fontsize{14}{17}\selectfont\bfseries #1\par
    \nobreak
    \vspace{14pt}%
  }}
\def\@makeschapterhead#1{%
  \vspace*{2pt}%
  {\parindent \z@ \centering \normalfont
    \fontsize{14}{17}\selectfont\bfseries #1\par
    \nobreak
    \vspace{12pt}%
  }}

\renewcommand\section{\@startsection{section}{1}{\z@}%
  {-12pt \@plus -2pt \@minus -2pt}%
  {4pt \@plus 1pt}%
  {\normalfont\fontsize{12}{15}\selectfont\bfseries}}
\renewcommand\subsection{\@startsection{subsection}{2}{\z@}%
  {-8pt \@plus -2pt \@minus -1pt}%
  {3pt \@plus 1pt}%
  {\normalfont\fontsize{11}{14}\selectfont\bfseries}}

\def\l@chapter#1#2{\ifnum \c@tocdepth >\m@ne
  \addpenalty{-\@highpenalty}\vskip 0.20em \@plus\p@
  {\leftskip 0em\relax \rightskip \@tocrmarg \parfillskip -\rightskip
   \parindent 0em\relax\@afterindenttrue
   \interlinepenalty\@M \leavevmode
   \def\numberline##1{CHAPTER~##1\hspace{0.9em}}%
   \textbf{#1}\nobreak\hfill\nobreak\hb@xt@\@pnumwidth{\hss\textbf{#2}}\par}%
  \penalty\@highpenalty\fi}
\def\l@section{\@dottedtocline{1}{1.0em}{2.6em}}
\def\l@subsection{\@dottedtocline{2}{3.2em}{3.2em}}
\def\l@figure#1#2{{\def\numberline##1{Figure~##1\hspace{1.2em}}\@dottedtocline{1}{0em}{5.2em}{#1}{#2}}}
\def\l@table#1#2{{\def\numberline##1{Table~##1\hspace{1.2em}}\@dottedtocline{1}{0em}{4.8em}{#1}{#2}}}
\makeatother

\counterwithout{figure}{chapter}
\counterwithout{table}{chapter}
\numberwithin{equation}{chapter}
\captionsetup[table]{labelsep=colon,font={small,bf},singlelinecheck=false,skip=4pt}
\captionsetup[figure]{labelsep=colon,font={small,bf},justification=centering,skip=6pt}
\newcolumntype{L}[1]{>{\raggedright\arraybackslash}p{#1}}
\newcolumntype{R}[1]{>{\raggedleft\arraybackslash}p{#1}}
\setlength{\LTcapwidth}{6.50in}
"""


def _tex_front_matter(doc: RevisedSectionDoc) -> str:
    m = PROJECT_META
    s1, s2 = m["students"]
    abs_paras = "\n\n".join(_tex_escape(p) for p in doc.front_matter["abstract"])
    sym_rows = "\n".join(
        rf"\textbf{{{_tex_escape(k)}}} & {_tex_escape(v)} \\"
        for k, v in doc.front_matter["symbols"]
    )

    return rf"""\begin{{document}}
\pagenumbering{{gobble}}

% ==================== PAGE 1: COVER / TITLE PAGE ====================
\thispagestyle{{empty}}
\begin{{center}}
\vspace*{{0.30in}}
{{\fontsize{{14}}{{18}}\selectfont\bfseries\color{{NavyAccent}} {_tex_escape(m['institution'])}\par}}
{{\fontsize{{10.5}}{{14}}\selectfont\bfseries {_tex_escape(m['school'])}, {_tex_escape(m['campus'])}\par}}
\vspace{{0.12in}}
\rule{{4.6in}}{{0.7pt}}\par
\vspace{{0.36in}}
{{\fontsize{{16}}{{21}}\selectfont\bfseries WORKLOAD-DRIVEN EMBED/REFERENCE SCHEMA DESIGN\par}}
\vspace{{0.24in}}
{{\fontsize{{12.5}}{{16}}\selectfont\bfseries A PROJECT REPORT\par}}
\vspace{{0.10in}}
{{\fontsize{{11}}{{14}}\selectfont\itshape Submitted for the course \textbf{{{_tex_escape(m['subject_code'])} -- {_tex_escape(m['subject_name'])}}}\par}}
\vspace{{0.22in}}
{{\fontsize{{11}}{{14}}\selectfont\itshape Submitted by\par}}
\vspace{{0.14in}}
\begin{{tabular}}{{@{{}}ll@{{}}}}
\textbf{{{_tex_escape(s1['name'])}}} & \textbf{{(Reg. No. {_tex_escape(s1['reg_no'])})}} \\[5pt]
\textbf{{{_tex_escape(s2['name'])}}} & \textbf{{(Reg. No. {_tex_escape(s2['reg_no'])})}} \\
\end{{tabular}}\par
\vspace{{0.42in}}
{{\fontsize{{10.5}}{{14}}\selectfont in partial fulfillment for the award of the degree of\par}}
\vspace{{0.08in}}
{{\fontsize{{11.5}}{{15}}\selectfont\bfseries {_tex_escape(m['degree'])}\par}}
\vspace{{0.34in}}
{{\fontsize{{10.5}}{{14}}\selectfont Under the guidance of\par}}
\vspace{{0.08in}}
{{\fontsize{{12}}{{15}}\selectfont\bfseries {_tex_escape(m['supervisor_name'])}\par}}
{{\fontsize{{10.5}}{{14}}\selectfont {_tex_escape(m['supervisor_designation'])}\par}}
\vfill
\rule{{3.2in}}{{0.5pt}}\par
\vspace{{0.10in}}
{{\fontsize{{11}}{{15}}\selectfont\bfseries {_tex_escape(m['institution'])}\par}}
{{\fontsize{{10.5}}{{14}}\selectfont\bfseries {_tex_escape(m['school'])}\par}}
{{\fontsize{{10.5}}{{14}}\selectfont\bfseries {_tex_escape(m['campus'])}\par}}
\vspace{{0.06in}}
{{\fontsize{{10.5}}{{14}}\selectfont\bfseries {_tex_escape(m['submission_date'])}\par}}
\vspace*{{0.12in}}
\end{{center}}
\clearpage

% ==================== PAGE 2: BONAFIDE CERTIFICATE ====================
\thispagestyle{{empty}}
\begin{{center}}
\vspace*{{0.22in}}
{{\fontsize{{12.5}}{{16}}\selectfont\bfseries {_tex_escape(m['institution'])}\par}}
{{\fontsize{{10.5}}{{14}}\selectfont\bfseries {_tex_escape(m['school'])}, {_tex_escape(m['campus'])}\par}}
\vspace{{0.28in}}
{{\fontsize{{12.5}}{{16}}\selectfont\bfseries \underline{{BONAFIDE CERTIFICATE}}\par}}
\end{{center}}
\vspace{{0.24in}}
\noindent\hspace{{1.8em}}Certified that this project report entitled ``\textbf{{{_tex_escape(m['title'])}}}'' submitted for the course \textbf{{{_tex_escape(m['subject_code'])} -- {_tex_escape(m['subject_name'])}}} is the bonafide work of \textbf{{{_tex_escape(s1['honorific'])} {_tex_escape(s1['name'])} (Reg. No. {_tex_escape(s1['reg_no'])})}} and \textbf{{{_tex_escape(s2['honorific'])} {_tex_escape(s2['name'])} (Reg. No. {_tex_escape(s2['reg_no'])})}}, who carried out the project work under my supervision.
\vfill
\noindent
\begin{{minipage}}[t]{{0.46\textwidth}}
\textbf{{SIGNATURE}}\\[0.75in]{{}}
\rule{{2.1in}}{{0.5pt}}\\
\textbf{{{_tex_escape(m['chairperson_title'])}}}\\
Amrita School of Computing\\
Chennai -- 601103.
\end{{minipage}}
\hfill
\begin{{minipage}}[t]{{0.46\textwidth}}
\textbf{{SIGNATURE}}\\[0.75in]{{}}
\rule{{2.1in}}{{0.5pt}}\\
\textbf{{{_tex_escape(m['supervisor_name'])}}}\\
{_tex_escape(m['supervisor_designation'])}\\
Amrita School of Computing\\
Chennai -- 601103.
\end{{minipage}}
\vspace{{0.95in}}

\noindent\textbf{{INTERNAL EXAMINER}} \hfill \textbf{{EXTERNAL EXAMINER}}
\vspace*{{0.35in}}
\clearpage

% ==================== PAGE 3: DECLARATION BY THE CANDIDATES ====================
\thispagestyle{{empty}}
\begin{{center}}
\vspace*{{0.22in}}
{{\fontsize{{12.5}}{{16}}\selectfont\bfseries \underline{{DECLARATION BY THE CANDIDATES}}\par}}
\end{{center}}
\vspace{{0.25in}}
\noindent\hspace{{1.8em}}We declare that the project report entitled ``\textbf{{{_tex_escape(m['title'])}}}'' submitted by us for the course \textbf{{{_tex_escape(m['subject_code'])} -- {_tex_escape(m['subject_name'])}}} in partial fulfillment of the requirements for the award of the degree of Bachelor of Technology in Computer Science and Engineering is an authentic record of our own work carried out under the guidance of \textbf{{{_tex_escape(m['supervisor_name'])}}}. We further confirm that this work has not been submitted in part or full for the award of any degree, diploma, or fellowship in this or any other University.

\vspace{{1.1in}}
\noindent\textbf{{SIGNATURE OF THE CANDIDATES}}\par
\vspace{{0.32in}}
\noindent\textbf{{1. {_tex_escape(s1['name'])} ({_tex_escape(s1['reg_no'])})}} \hfill \rule{{2.1in}}{{0.5pt}}\\[0.32in]
\noindent\textbf{{2. {_tex_escape(s2['name'])} ({_tex_escape(s2['reg_no'])})}} \hfill \rule{{2.1in}}{{0.5pt}}

\vspace{{0.55in}}
\noindent Date: \textbf{{{_tex_escape(m['declaration_date'])}}}\\
Place: Chennai
\clearpage

% ==================== ROMAN FRONT MATTER (starts at iv) ====================
\pagenumbering{{roman}}
\setcounter{{page}}{{4}}
\pagestyle{{reportfooter}}

% ---------- iv: ABSTRACT ----------
\begin{{center}}
\vspace*{{0.12in}}
{{\fontsize{{13.5}}{{17}}\selectfont\bfseries \underline{{ABSTRACT}}\par}}
\end{{center}}
\addcontentsline{{toc}}{{chapter}}{{Abstract}}
\vspace{{0.14in}}
\setlength{{\parindent}}{{1.8em}}
{abs_paras}
\setlength{{\parindent}}{{0pt}}
\clearpage

% ---------- v: ACKNOWLEDGEMENT ----------
\begin{{center}}
\vspace*{{0.12in}}
{{\fontsize{{13.5}}{{17}}\selectfont\bfseries \underline{{ACKNOWLEDGEMENT}}\par}}
\end{{center}}
\addcontentsline{{toc}}{{chapter}}{{Acknowledgement}}
\vspace{{0.14in}}
\setlength{{\parindent}}{{1.8em}}
Completing this project for \textbf{{{_tex_escape(m['subject_code'])} -- {_tex_escape(m['subject_name'])}}} has been a deeply rewarding learning experience, and we are grateful to everyone who guided and supported our work along the way.

We express our sincere gratitude to \textbf{{Dr. G. Bharati Mohan}}, our Project Supervisor, for his continuous encouragement, insightful technical feedback, and thoughtful guidance from initial problem formulation through experimental analysis and final reporting. His reviews helped us sharpen our evaluation methodology and present both positive and negative experimental findings honestly.

We thank \textbf{{Amrita Vishwa Vidyapeetham}} and \textbf{{Amrita School of Computing}}, Chennai, for providing an encouraging academic environment and computing infrastructure. We also thank the faculty members, project review panel, and laboratory staff of the Department of Computer Science and Engineering for their constructive questions, suggestions, and assistance throughout the semester.

Finally, we are grateful to our peers and families for their steady encouragement and support during the long hours of software development, testing, and debugging.
\setlength{{\parindent}}{{0pt}}
\vfill
\begin{{flushright}}
\textbf{{{_tex_escape(s1['name'])} ({_tex_escape(s1['reg_no'])})}}\\
\textbf{{{_tex_escape(s2['name'])} ({_tex_escape(s2['reg_no'])})}}
\end{{flushright}}
\vspace*{{0.25in}}
\clearpage

% ---------- vi-vii: TABLE OF CONTENTS ----------
\begin{{center}}
\vspace*{{0.08in}}
{{\fontsize{{13.5}}{{17}}\selectfont\bfseries TABLE OF CONTENTS\par}}
\end{{center}}
\vspace{{0.12in}}
\noindent\textbf{{TITLE}}\hfill\textbf{{PAGE NO.}}\par
\vspace{{0.04in}}
{{\fontsize{{9.5}}{{11.5}}\selectfont\setlength{{\parskip}}{{1.5pt}}
\makeatletter
\@starttoc{{toc}}
\makeatother}}
\clearpage

% ---------- viii: LIST OF FIGURES ----------
\begin{{center}}
\vspace*{{0.08in}}
{{\fontsize{{13.5}}{{17}}\selectfont\bfseries LIST OF FIGURES\par}}
\end{{center}}
\addcontentsline{{toc}}{{chapter}}{{List of Figures}}
\vspace{{0.12in}}
\noindent\textbf{{FIGURE NO.}}\hspace{{1.2em}}\textbf{{TITLE}}\hfill\textbf{{PAGE NO.}}\par
\vspace{{0.06in}}
\makeatletter
\@starttoc{{lof}}
\makeatother
\clearpage

% ---------- ix: LIST OF TABLES ----------
\begin{{center}}
\vspace*{{0.08in}}
{{\fontsize{{13.5}}{{17}}\selectfont\bfseries LIST OF TABLES\par}}
\end{{center}}
\addcontentsline{{toc}}{{chapter}}{{List of Tables}}
\vspace{{0.12in}}
\noindent\textbf{{TABLE NO.}}\hspace{{1.4em}}\textbf{{TITLE}}\hfill\textbf{{PAGE NO.}}\par
\vspace{{0.06in}}
\makeatletter
\@starttoc{{lot}}
\makeatother
\clearpage

% ---------- x: LIST OF SYMBOLS AND ABBREVIATIONS ----------
\begin{{center}}
\vspace*{{0.08in}}
{{\fontsize{{13.5}}{{17}}\selectfont\bfseries LIST OF SYMBOLS AND ABBREVIATIONS\par}}
\end{{center}}
\addcontentsline{{toc}}{{chapter}}{{List of Symbols and Abbreviations}}
\vspace{{0.10in}}
{{\small\renewcommand{{\arraystretch}}{{1.16}}
\begin{{tabular}}{{@{{}}L{{1.45in}}L{{5.05in}}@{{}}}}
{sym_rows}
\end{{tabular}}}}
\clearpage

% ==================== ARABIC BODY CHAPTERS (starts at 1) ====================
\pagenumbering{{arabic}}
\setcounter{{page}}{{1}}
\setcounter{{table}}{{0}}
\setcounter{{figure}}{{0}}
"""


def _render_tex_table(tbl: RevisedTableSpec) -> str:
    n_cols = len(tbl.col_widths)
    avail_in = 6.50 - 0.115 * max(0, n_cols - 1)
    col_spec = "".join(
        f"{al}{{{max(0.38, w * avail_in):.2f}in}}"
        for w, al in zip(tbl.col_widths, tbl.col_aligns)
    )
    hdr = " & ".join(rf"\color{{NavyAccent}}\textbf{{{_tex_escape(h)}}}" for h in tbl.headers) + r" \\"
    body_lines = [" & ".join(_tex_escape(c) for c in row) + r" \\" for row in tbl.rows]
    body = "\n".join(body_lines)
    note_tex = (
        f"\n\\par\\vspace{{2pt}}{{\\footnotesize\\textit{{Note: {_tex_escape(tbl.note)}}}}}"
        if tbl.note
        else ""
    )
    return rf"""\begin{{center}}
\captionsetup{{type=table,justification=raggedright,singlelinecheck=false}}
{{\fontsize{{8.5}}{{10.5}}\selectfont\setlength{{\tabcolsep}}{{4pt}}\renewcommand{{\arraystretch}}{{1.20}}
\begin{{longtable}}{{@{{}}{col_spec}@{{}}}}
\caption{{{_tex_escape(tbl.caption)}}} \\
\toprule[1.2pt]
{hdr}
\midrule[0.8pt]
\endfirsthead
\caption[]{{{_tex_escape(tbl.caption)} (Continued)}} \\
\toprule[1.2pt]
{hdr}
\midrule[0.8pt]
\endhead
\bottomrule[1.2pt]
\endfoot
{body}
\end{{longtable}}}}{note_tex}
\end{{center}}
\vspace{{4pt}}"""


def _resolve_fig_path(fig: RevisedFigureSpec) -> Path:
    base = REV_FIG_DIR if fig.source_dir == "revised" else FIG_DIR
    p = (base / fig.filename).resolve()
    if not p.exists():
        raise FileNotFoundError(f"Missing figure file: {p}")
    return p


def _render_tex_figure(fig: RevisedFigureSpec) -> str:
    posix_path = _resolve_fig_path(fig).as_posix()
    return rf"""\begin{{figure}}[htbp]
\centering
\includegraphics[width={fig.width_ratio:.2f}\textwidth,height={fig.max_height_ratio:.2f}\textheight,keepaspectratio]{{{posix_path}}}
\caption{{{_tex_escape(fig.caption)}}}
\end{{figure}}"""


def build_revised_tex_source(doc: RevisedSectionDoc) -> str:
    parts = [_tex_preamble(), _tex_front_matter(doc)]
    fig_map = {f.number: f for f in doc.figures}

    for ch in doc.chapters:
        parts.append(rf"\chapter{{{_tex_escape(ch['title'])}}}")
        for blk in ch["blocks"]:
            t = blk["type"]
            if t == "h2":
                parts.append(rf"\section*{{{_tex_escape(blk['text'])}}}")
                parts.append(rf"\addcontentsline{{toc}}{{section}}{{{_tex_escape(blk['text'])}}}")
            elif t == "para":
                parts.append(_tex_escape(blk["text"]) + "\n")
            elif t == "bullets":
                items = "\n".join(
                    rf"  \item \textbf{{{_tex_escape(k)}}} {_tex_escape(v)}"
                    for k, v in blk["items"]
                )
                parts.append("\\begin{itemize}\n" + items + "\n\\end{itemize}\n")
            elif t == "numbered":
                items = "\n".join(
                    rf"  \item \textbf{{{_tex_escape(k)}}} {_tex_escape(v)}"
                    for k, v in blk["items"]
                )
                parts.append("\\begin{enumerate}\n" + items + "\n\\end{enumerate}\n")
            elif t == "equation":
                parts.append("\\begin{equation}\n" + blk["math"] + "\n\\end{equation}")
                if blk["explain"]:
                    exp_lines = "\n".join(
                        rf"  \item $\text{{{_tex_escape(sym)}}}$: {_tex_escape(desc)}"
                        for sym, desc in blk["explain"]
                    )
                    parts.append("where:\n\\begin{itemize}\\setlength{\\itemsep}{1pt}\\setlength{\\parskip}{0pt}\n" + exp_lines + "\n\\end{itemize}\n")
            elif t == "table":
                parts.append(_render_tex_table(doc.tables[blk["num"]]))
            elif t == "figure":
                parts.append(_render_tex_figure(fig_map[blk["num"]]))

    parts.append(r"\chapter*{REFERENCES}")
    parts.append(r"\addcontentsline{toc}{chapter}{REFERENCES}")
    parts.append(r"\vspace*{-6pt}{\sloppy\begin{enumerate}\setlength{\itemsep}{1pt}\setlength{\parskip}{0pt}")
    for ref in doc.references:
        parts.append(rf"  \item {{\small {_tex_escape(ref)}}}")
    parts.append(r"\end{enumerate}}")
    parts.append(r"\end{document}")
    return "\n".join(parts)


def compile_revised_pdf(doc: RevisedSectionDoc, out_pdf: Path) -> Path:
    TEX_BUILD_DIR.mkdir(parents=True, exist_ok=True)
    tex_path = TEX_BUILD_DIR / "btech_project_report_revised.tex"
    tex_path.write_text(build_revised_tex_source(doc), encoding="utf-8")

    tex_arch = ROOT / "artifacts" / "delivery" / "tex"
    tex_arch.mkdir(parents=True, exist_ok=True)
    shutil.copy2(tex_path, tex_arch / "btech_project_report_revised.tex")

    for pass_num in (1, 2, 3):
        res = subprocess.run(
            ["xelatex", "-interaction=nonstopmode", f"-output-directory={TEX_BUILD_DIR}", str(tex_path)],
            capture_output=True,
            text=True,
            timeout=180,
            check=False,
        )
        if res.returncode != 0 and pass_num == 3:
            tail = "\n".join((res.stdout or res.stderr).splitlines()[-40:])
            raise RuntimeError(f"XeLaTeX failed on pass {pass_num}:\n{tail}")
        if res.returncode == 0 and pass_num >= 2 and "Rerun to get" not in (res.stdout or ""):
            break

    compiled = TEX_BUILD_DIR / "btech_project_report_revised.pdf"
    if not compiled.exists():
        raise RuntimeError(f"Expected compiled PDF missing: {compiled}")
    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(compiled, out_pdf)
    return out_pdf


def build_revised_markdown(doc: RevisedSectionDoc) -> str:
    m = PROJECT_META
    s1, s2 = m["students"]
    fig_map = {f.number: f for f in doc.figures}
    lines: list[str] = [
        f"# {m['title']}",
        "",
        f"**{m['institution']} — {m['school']}, {m['campus']}**  ",
        "**A PROJECT REPORT**  ",
        f"*Submitted for the course {m['subject_code']} – {m['subject_name']}*  ",
        "*Submitted by*",
        "",
        f"- **{s1['name']}** (Reg. No. `{s1['reg_no']}`)",
        f"- **{s2['name']}** (Reg. No. `{s2['reg_no']}`)",
        "",
        f"in partial fulfillment for the award of the degree of **{m['degree']}**  ",
        f"Under the guidance of **{m['supervisor_name']}**, {m['supervisor_designation']}  ",
        f"**{m['submission_date']}**",
        "",
        "```{=openxml}",
        '<w:p><w:r><w:br w:type="page"/></w:r></w:p>',
        "```",
        "",
        "## BONAFIDE CERTIFICATE {.unnumbered .unlisted}",
        "",
        (
            f"Certified that this project report entitled **\"{m['title']}\"** submitted for the course "
            f"**{m['subject_code']} – {m['subject_name']}** is the bonafide work of **{s1['honorific']} {s1['name']} "
            f"(Reg. No. {s1['reg_no']})** and **{s2['honorific']} {s2['name']} (Reg. No. {s2['reg_no']})**, "
            f"who carried out the project work under my supervision."
        ),
        "",
        "| CHAIRPERSON | SUPERVISOR |",
        "| --- | --- |",
        f"| **{m['chairperson_title']}** | **{m['supervisor_name']}** |",
        f"| Amrita School of Computing, Chennai – 601103 | {m['supervisor_designation']}, Amrita School of Computing |",
        "| **INTERNAL EXAMINER** | **EXTERNAL EXAMINER** |",
        "",
        "```{=openxml}",
        '<w:p><w:r><w:br w:type="page"/></w:r></w:p>',
        "```",
        "",
        "## DECLARATION BY THE CANDIDATES {.unnumbered .unlisted}",
        "",
        (
            f"We declare that the project report entitled **\"{m['title']}\"** submitted by us for the course "
            f"**{m['subject_code']} – {m['subject_name']}** in partial fulfillment of the requirements for the award of the "
            f"degree of Bachelor of Technology in Computer Science and Engineering is an authentic record of our own work "
            f"carried out under the guidance of **{m['supervisor_name']}**."
        ),
        "",
        f"1. **{s1['name']} ({s1['reg_no']})** — Signature: _______________________",
        f"2. **{s2['name']} ({s2['reg_no']})** — Signature: _______________________",
        "",
        f"Date: **{m['declaration_date']}**  ",
        "Place: Chennai",
        "",
        "```{=openxml}",
        '<w:p><w:r><w:br w:type="page"/></w:r></w:p>',
        "```",
        "",
        "## ABSTRACT {.unnumbered}",
        "",
    ]
    for p in doc.front_matter["abstract"]:
        lines.extend([_md_escape(p), ""])

    lines.extend([
        "```{=openxml}",
        '<w:p><w:r><w:br w:type="page"/></w:r></w:p>',
        "```",
        "",
        "## ACKNOWLEDGEMENT {.unnumbered}",
        "",
        (
            f"Completing this project for **{m['subject_code']} – {m['subject_name']}** has been a deeply rewarding "
            f"learning experience. We express our sincere gratitude to **{m['supervisor_name']}**, our Project Supervisor, "
            f"for his continuous encouragement, insightful technical feedback, and thoughtful guidance from problem formulation "
            f"through experimental analysis. We thank **Amrita Vishwa Vidyapeetham** and **Amrita School of Computing**, "
            f"Chennai, as well as the faculty, review panel, and laboratory staff of the Department of Computer Science and "
            f"Engineering for their support."
        ),
        "",
        f"**{s1['name']} ({s1['reg_no']})**  ",
        f"**{s2['name']} ({s2['reg_no']})**",
        "",
        "```{=openxml}",
        '<w:p><w:r><w:br w:type="page"/></w:r></w:p>',
        "```",
        "",
        "## LIST OF SYMBOLS AND ABBREVIATIONS {.unnumbered}",
        "",
        "| Symbol / Abbreviation | Description |",
        "| --- | --- |",
    ])
    for k, v in doc.front_matter["symbols"]:
        lines.append(f"| **{_md_escape(k)}** | {_md_escape(v)} |")
    lines.append("")

    for ch in doc.chapters:
        lines.extend([
            "```{=openxml}",
            '<w:p><w:r><w:br w:type="page"/></w:r></w:p>',
            "```",
            "",
            f"# CHAPTER {ch['num']} — {ch['title']}",
            "",
        ])
        for blk in ch["blocks"]:
            t = blk["type"]
            if t == "h2":
                lines.extend([f"## {_md_escape(blk['text'])}", ""])
            elif t == "para":
                lines.extend([_md_escape(blk["text"]), ""])
            elif t == "bullets":
                for k, v in blk["items"]:
                    lines.append(f"- **{_md_escape(k)}** {_md_escape(v)}")
                lines.append("")
            elif t == "numbered":
                for i, (k, v) in enumerate(blk["items"], 1):
                    lines.append(f"{i}. **{_md_escape(k)}** {_md_escape(v)}")
                lines.append("")
            elif t == "equation":
                lines.extend(["$$", blk["math"], "$$", ""])
                if blk["explain"]:
                    lines.append("where:")
                    for sym, desc in blk["explain"]:
                        lines.append(f"- `{sym}`: {_md_escape(desc)}")
                    lines.append("")
            elif t == "table":
                tbl = doc.tables[blk["num"]]
                lines.extend([
                    f"**Table {tbl.number}: {_md_escape(tbl.caption)}**",
                    "",
                    "| " + " | ".join(_md_escape(h) for h in tbl.headers) + " |",
                    "| " + " | ".join(["---"] * len(tbl.headers)) + " |",
                ])
                for row in tbl.rows:
                    lines.append("| " + " | ".join(_md_escape(c).replace("|", "/") for c in row) + " |")
                if tbl.note:
                    lines.extend(["", f"*Note: {_md_escape(tbl.note)}*"])
                lines.append("")
            elif t == "figure":
                fig = fig_map[blk["num"]]
                rel_dir = "figures_revised" if fig.source_dir == "revised" else "figures"
                lines.extend([
                    f"![Figure {fig.number}: {_md_escape(fig.caption)}](../{rel_dir}/{fig.filename})",
                    "",
                    f"*Figure {fig.number}: {_md_escape(fig.caption)}*",
                    "",
                ])

    lines.extend([
        "```{=openxml}",
        '<w:p><w:r><w:br w:type="page"/></w:r></w:p>',
        "```",
        "",
        "# REFERENCES {.unnumbered}",
        "",
    ])
    for idx, ref in enumerate(doc.references, 1):
        lines.append(f"{idx}. {_md_escape(ref)}")
    lines.append("")
    return "\n".join(lines)


def export_revised_docx(md_path: Path, out_docx: Path) -> Path:
    TEX_BUILD_DIR.mkdir(parents=True, exist_ok=True)
    ref_docx = _create_styled_reference_docx(TEX_BUILD_DIR / "reference_revised.docx")
    # Patch reference_revised.docx to use Times New Roman
    import tempfile
    import zipfile
    with tempfile.TemporaryDirectory() as td:
        tdir = Path(td)
        with zipfile.ZipFile(ref_docx, "r") as zin:
            zin.extractall(tdir)
        sp = tdir / "word" / "styles.xml"
        sp.write_text(sp.read_text(encoding="utf-8").replace("Cambria", "Times New Roman"), encoding="utf-8")
        with zipfile.ZipFile(ref_docx, "w", zipfile.ZIP_DEFLATED) as zout:
            for f in sorted(tdir.rglob("*")):
                if f.is_file():
                    zout.write(f, f.relative_to(tdir))

    out_docx.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "pandoc",
        str(md_path),
        "-o",
        str(out_docx),
        "--from=markdown+tex_math_dollars+pipe_tables+raw_attribute",
        f"--reference-doc={ref_docx}",
        f"--resource-path={DELIVERY / 'reports'};{FIG_DIR};{REV_FIG_DIR}",
        "--toc",
        "--toc-depth=2",
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=180, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"Pandoc revised DOCX failed: {res.stderr or res.stdout}")
    _postprocess_docx_borders(out_docx)
    return out_docx


def generate_revised_project_report() -> dict[str, Any]:
    facts = load_all_verified_facts()
    doc = build_revised_report_ir(facts)

    abs_words = sum(len(p.split()) for p in doc.front_matter["abstract"])
    md_path = DELIVERY / "reports" / "Workload_Driven_Embed_Reference_Schema_Design_Project_Report_REVISED.md"
    pdf_path = DELIVERY / "exports" / "Workload_Driven_Embed_Reference_Schema_Design_Project_Report_REVISED.pdf"
    docx_path = DELIVERY / "exports" / "Workload_Driven_Embed_Reference_Schema_Design_Project_Report_REVISED.docx"

    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text(build_revised_markdown(doc) + "\n", encoding="utf-8")
    compile_revised_pdf(doc, pdf_path)
    export_revised_docx(md_path, docx_path)

    return {
        "abstract_word_count": abs_words,
        "md_path": str(md_path),
        "pdf_path": str(pdf_path),
        "docx_path": str(docx_path),
        "tables_count": len(doc.tables),
        "figures_count": len(doc.figures),
        "references_count": len(doc.references),
    }


if __name__ == "__main__":
    print(generate_revised_project_report())
