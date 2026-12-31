"""Export the B.Tech Project Report (22AIE312) to framed XeLaTeX PDF and OOXML-styled DOCX."""
from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

from scripts.delivery.btech_sections import PROJECT_META, SectionDoc, build_report_ir
from scripts.delivery.btech_tables import FigureSpec, TableSpec
from scripts.delivery.loader import ROOT, load_all_verified_facts

DELIVERY = ROOT / "final_delivery"
FIG_DIR = DELIVERY / "figures"
TEX_BUILD_DIR = ROOT / "runtime" / "tmp" / "btech_tex"


def _tex_escape(text: str) -> str:
    """Escape plain prose for XeLaTeX while allowing clean line breaks on _ and /."""
    out: list[str] = []
    repl = {
        "\\": r"\textbackslash{}",
        "&": r"\&",
        "%": r"\%",
        "$": r"\$",
        "#": r"\#",
        "_": r"\_\allowbreak{}",
        "/": r"/\allowbreak{}",
        "{": r"\{",
        "}": r"\}",
        "~": r"\textasciitilde{}",
        "^": r"\textasciicircum{}",
        "–": "--",
        "—": "---",
        "≤": r"$\le$",
        "≥": r"$\ge$",
        "×": r"$\times$",
        "±": r"$\pm$",
        "→": r"$\rightarrow$",
        "−": "-",
    }
    for ch in text:
        out.append(repl.get(ch, ch))
    return "".join(out)


def _md_escape(text: str) -> str:
    """Protect dollars and inner underscores in prose for Pandoc Markdown -> DOCX."""
    s = text.replace("$", r"\$")
    s = re.sub(r"(?<=\w)_(?=\w)", r"\_", s)
    return s


def _tex_preamble() -> str:
    return r"""\documentclass[11pt,a4paper]{report}
\usepackage{fontspec}
\usepackage{amsmath,amssymb}
\usepackage{booktabs,longtable,array,tabularx}
\usepackage[a4paper,left=0.80in,right=0.80in,top=0.76in,bottom=0.82in,footskip=0.28in]{geometry}
\usepackage{graphicx,xcolor,caption,tikz}
\usepackage[colorlinks=true,linkcolor=black,urlcolor=black,citecolor=black]{hyperref}

\setmainfont{Cambria}
\setsansfont{Calibri}
\setmonofont{Consolas}

\definecolor{AmritaMagenta}{HTML}{A4123F}
\renewcommand{\baselinestretch}{1.18}\selectfont
\setlength{\parindent}{0pt}
\setlength{\parskip}{6pt}
\setlength{\emergencystretch}{2.5em}
\raggedbottom

% Single continuous rectangular border frame on every page
\AddToHook{shipout/background}{%
  \begin{tikzpicture}[remember picture,overlay]
    \draw[line width=0.85pt,black]
      ([xshift=0.52in,yshift=-0.46in]current page.north west)
      rectangle
      ([xshift=-0.52in,yshift=0.46in]current page.south east);
  \end{tikzpicture}%
}

% Bottom-right page number inside the frame (suppressed cleanly by \thispagestyle{empty})
\makeatletter
\def\ps@reportfooter{%
  \let\@oddhead\@empty
  \let\@evenhead\@empty
  \def\@oddfoot{\hfill\fontsize{10}{12}\selectfont\thepage}%
  \def\@evenfoot{\@oddfoot}%
}
\let\ps@plain\ps@reportfooter

% Centered uppercase CHAPTER headings matching template PDF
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

% Section headings: crisp black bold matching template hierarchy
\renewcommand\section{\@startsection{section}{1}{\z@}%
  {-12pt \@plus -2pt \@minus -2pt}%
  {4pt \@plus 1pt}%
  {\normalfont\fontsize{12}{15}\selectfont\bfseries}}
\renewcommand\subsection{\@startsection{subsection}{2}{\z@}%
  {-8pt \@plus -2pt \@minus -1pt}%
  {3pt \@plus 1pt}%
  {\normalfont\fontsize{11}{14}\selectfont\bfseries}}

% TOC / LOF / LOT entries with CHAPTER / Figure / Table prefixes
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
\setlength{\LTcapwidth}{6.50in}
"""


def _tex_front_matter(doc: SectionDoc) -> str:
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
{{\fontsize{{15}}{{20}}\selectfont\bfseries WORKLOAD-DRIVEN EMBED/REFERENCE SCHEMA DESIGN\par}}
\vspace{{0.32in}}
{{\fontsize{{12}}{{15}}\selectfont\bfseries A PROJECT REPORT\par}}
\vspace{{0.08in}}
{{\fontsize{{10.5}}{{13}}\selectfont\itshape Submitted for the course {_tex_escape(m['subject_code'])} -- {_tex_escape(m['subject_name'])}\par}}
\vspace{{0.12in}}
{{\fontsize{{10.5}}{{13}}\selectfont\itshape Submitted by\par}}
\vspace{{0.18in}}
\begin{{tabular}}{{@{{}}ll@{{}}}}
\textbf{{{_tex_escape(s1['name'])}}} & \textbf{{(Reg. No. {_tex_escape(s1['reg_no'])})}} \\[4pt]
\textbf{{{_tex_escape(s2['name'])}}} & \textbf{{(Reg. No. {_tex_escape(s2['reg_no'])})}} \\
\end{{tabular}}\par
\vspace{{0.55in}}
{{\fontsize{{10.5}}{{14}}\selectfont in partial fulfillment for the award of the degree of\par}}
\vspace{{0.10in}}
{{\fontsize{{11}}{{15}}\selectfont\bfseries {_tex_escape(m['degree'])}\par}}
\vspace{{0.24in}}
{{\fontsize{{10.5}}{{14}}\selectfont Under the guidance of\par}}
\vspace{{0.08in}}
{{\fontsize{{11}}{{15}}\selectfont\bfseries {_tex_escape(m['supervisor_name'])}\par}}
{{\fontsize{{10}}{{13}}\selectfont {_tex_escape(m['supervisor_designation'])}\par}}
\vfill
\begin{{tikzpicture}}
  \node[fill=AmritaMagenta,text=white,text width=3.05in,minimum height=0.62in,inner sep=4pt,align=center]
    {{\fontsize{{17}}{{20}}\selectfont\bfseries AMRITA\\[2pt]\fontsize{{8.5}}{{10}}\selectfont VISHWA VIDYAPEETHAM}};
\end{{tikzpicture}}\par
\vspace{{0.22in}}
{{\fontsize{{11}}{{15}}\selectfont\bfseries {_tex_escape(m['institution'])}\par}}
{{\fontsize{{10.5}}{{14}}\selectfont\bfseries {_tex_escape(m['school'])}\par}}
{{\fontsize{{10.5}}{{14}}\selectfont\bfseries {_tex_escape(m['campus'])}\par}}
\vspace{{0.06in}}
{{\fontsize{{10.5}}{{13}}\selectfont {_tex_escape(m['submission_date'])}\par}}
\vspace*{{0.15in}}
\end{{center}}
\clearpage

% ==================== PAGE 2: BONAFIDE CERTIFICATE ====================
\thispagestyle{{empty}}
\begin{{center}}
\vspace*{{0.22in}}
{{\fontsize{{12}}{{15}}\selectfont\bfseries {_tex_escape(m['institution'])}\par}}
{{\fontsize{{10.5}}{{14}}\selectfont\bfseries {_tex_escape(m['school'])}, {_tex_escape(m['campus'])}\par}}
\vspace{{0.28in}}
{{\fontsize{{12.5}}{{16}}\selectfont\bfseries \underline{{BONAFIDE CERTIFICATE}}\par}}
\end{{center}}
\vspace{{0.24in}}
\noindent\hspace{{1.8em}}Certified that this project report entitled ``\textbf{{{_tex_escape(m['title'])}}}'' submitted for the course \textbf{{{_tex_escape(m['subject_code'])} -- {_tex_escape(m['subject_name'])}}} is the bonafide work of \textbf{{{_tex_escape(s1['honorific'])} {_tex_escape(s1['name'])} (Reg. No. {_tex_escape(s1['reg_no'])})}} \& \textbf{{{_tex_escape(s2['honorific'])} {_tex_escape(s2['name'])} (Reg. No. {_tex_escape(s2['reg_no'])})}}, who carried out the project work under my supervision.
\vfill
\noindent
\begin{{minipage}}[t]{{0.46\textwidth}}
\textbf{{SIGNATURE}}\\[0.75in]{{}}
\textbf{{{_tex_escape(m['chairperson_name'])}}}\\{{}}
\textbf{{CHAIRPERSON}}\\{{}}
Department of CSE\\{{}}
Amrita School of Computing\\{{}}
Chennai -- 601103.
\end{{minipage}}
\hfill
\begin{{minipage}}[t]{{0.46\textwidth}}
\textbf{{SIGNATURE}}\\[0.75in]{{}}
\textbf{{{_tex_escape(m['supervisor_name'])}}}\\{{}}
\textbf{{SUPERVISOR}}\\{{}}
{_tex_escape(m['supervisor_designation'])}\\{{}}
Amrita School of Computing\\{{}}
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
\noindent\hspace{{1.8em}}We declare that the report entitled ``\textbf{{{_tex_escape(m['title'])}}}'' submitted by us for the course \textbf{{{_tex_escape(m['subject_code'])} -- {_tex_escape(m['subject_name'])}}} in partial fulfillment for the degree of Bachelor of Technology in Computer Science and Engineering is the record of the project work carried out by us under the guidance of \textbf{{{_tex_escape(m['supervisor_name'])}}} and this work has not formed the basis for the award of any degree, diploma, associateship, fellowship, titled in this or any other University or other similar institution of higher learning.

\vspace{{1.2in}}
\noindent\textbf{{SIGNATURE OF THE CANDIDATES}}\par
\vspace{{0.30in}}
\noindent\textbf{{1. {_tex_escape(s1['name'])} ({_tex_escape(s1['reg_no'])})}} \hfill \rule{{2.1in}}{{0.5pt}}\\[0.30in]
\noindent\textbf{{2. {_tex_escape(s2['name'])} ({_tex_escape(s2['reg_no'])})}} \hfill \rule{{2.1in}}{{0.5pt}}

\vspace{{0.55in}}
\noindent Date: {_tex_escape(m['declaration_date'])}\\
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
This project work would not have been possible without the institutional facilities and academic guidance provided throughout the course \textbf{{{_tex_escape(m['subject_code'])} -- {_tex_escape(m['subject_name'])}}}.

We express our sincere gratitude to \textbf{{{_tex_escape(m['head_institution'])}}}, Amrita Vishwa Vidyapeetham, Amrita School of Computing, Chennai -- 601103, for providing the computing environment and academic support necessary for conducting this research.

We register our sincere thanks to our Chairperson \textbf{{{_tex_escape(m['chairperson_name'])}}} and to our project supervisor \textbf{{{_tex_escape(m['supervisor_name'])}}}, {_tex_escape(m['supervisor_designation'])}, for their constructive guidance, critical evaluation, and continuous encouragement throughout the design and experimental validation phases.

We are also grateful to the Project Coordinators, Review Panel Members, and the faculty and technical staff of the Department of Computer Science \& Engineering for their insightful critiques and support.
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
{{\footnotesize\renewcommand{{\arraystretch}}{{1.16}}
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


def _render_tex_table(tbl: TableSpec) -> str:
    # Total usable textwidth is ~6.67in (8.27 - 1.60); deduct 2*tabcolsep (~0.115in) per gap
    n_cols = len(tbl.col_widths)
    avail_in = 6.50 - 0.115 * max(0, n_cols - 1)
    col_spec = "".join(f"L{{{max(0.38, w * avail_in):.2f}in}}" for w in tbl.col_widths)
    hdr = " & ".join(rf"\textbf{{{_tex_escape(h)}}}" for h in tbl.headers) + r" \\"
    body_lines = [" & ".join(_tex_escape(c) for c in row) + r" \\" for row in tbl.rows]
    body = "\n".join(body_lines)
    note_tex = (
        f"\n\\par\\vspace{{2pt}}{{\\scriptsize\\textit{{Note: {_tex_escape(tbl.note)}}}}}"
        if tbl.note
        else ""
    )
    return rf"""\begin{{center}}
\captionsetup{{type=table,justification=raggedright,singlelinecheck=false}}
{{\scriptsize\setlength{{\tabcolsep}}{{4pt}}\renewcommand{{\arraystretch}}{{1.18}}
\begin{{longtable}}{{@{{}}{col_spec}@{{}}}}
\caption{{{_tex_escape(tbl.caption)}}} \\
\toprule
{hdr}
\midrule
\endfirsthead
\caption[]{{{_tex_escape(tbl.caption)} (Continued)}} \\
\toprule
{hdr}
\midrule
\endhead
\bottomrule
\endfoot
{body}
\end{{longtable}}}}{note_tex}
\end{{center}}
\vspace{{4pt}}"""


def _render_tex_figure(fig: FigureSpec) -> str:
    img_path = (FIG_DIR / fig.filename).resolve()
    if not img_path.exists():
        raise FileNotFoundError(f"Missing verified figure PNG: {img_path}")
    # Normalize forward slashes for XeLaTeX \includegraphics
    posix_path = img_path.as_posix()
    return rf"""\begin{{figure}}[htbp]
\centering
\includegraphics[width={fig.width_ratio:.2f}\textwidth,height={fig.max_height_ratio:.2f}\textheight,keepaspectratio]{{{posix_path}}}
\caption{{{_tex_escape(fig.caption)}}}
\end{{figure}}"""


def build_tex_source(doc: SectionDoc) -> str:
    parts = [_tex_preamble(), _tex_front_matter(doc)]
    fig_map = {f.number: f for f in doc.figures}

    for ch in doc.chapters:
        parts.append(rf"\chapter{{{_tex_escape(ch['title'])}}}")
        for blk in ch["blocks"]:
            t = blk["type"]
            if t == "h2":
                parts.append(rf"\section*{{{_tex_escape(blk['text'])}}}")
                parts.append(rf"\addcontentsline{{toc}}{{section}}{{{_tex_escape(blk['text'])}}}")
            elif t == "h3":
                parts.append(rf"\subsection*{{{_tex_escape(blk['text'])}}}")
                parts.append(rf"\addcontentsline{{toc}}{{subsection}}{{{_tex_escape(blk['text'])}}}")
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
                parts.append("\\begin{equation}\n" + blk["math"] + "\n\\end{equation}\n")
            elif t == "table":
                parts.append(_render_tex_table(doc.tables[blk["num"]]))
            elif t == "figure":
                parts.append(_render_tex_figure(fig_map[blk["num"]]))

    # References section (single compact page)
    parts.append(r"\chapter*{REFERENCES}")
    parts.append(r"\addcontentsline{toc}{chapter}{REFERENCES}")
    parts.append(r"\vspace*{-6pt}{\sloppy\begin{enumerate}\setlength{\itemsep}{1pt}\setlength{\parskip}{0pt}")
    for ref in doc.references:
        parts.append(rf"  \item {{\small {_tex_escape(ref)}}}")
    parts.append(r"\end{enumerate}}")
    parts.append(r"\end{document}")
    return "\n".join(parts)


def compile_btech_pdf(doc: SectionDoc, out_pdf: Path) -> Path:
    """Compile the complete framed XeLaTeX document twice so TOC/LOF/LOT settle."""
    TEX_BUILD_DIR.mkdir(parents=True, exist_ok=True)
    tex_path = TEX_BUILD_DIR / "btech_project_report.tex"
    tex_src = build_tex_source(doc)
    tex_path.write_text(tex_src, encoding="utf-8")

    # Archive clean .tex source under artifacts/delivery/tex/
    tex_arch = ROOT / "artifacts" / "delivery" / "tex"
    tex_arch.mkdir(parents=True, exist_ok=True)
    shutil.copy2(tex_path, tex_arch / "btech_project_report.tex")

    for pass_num in (1, 2, 3):
        res = subprocess.run(
            [
                "xelatex",
                "-interaction=nonstopmode",
                f"-output-directory={TEX_BUILD_DIR}",
                str(tex_path),
            ],
            capture_output=True,
            text=True,
            timeout=180,
            check=False,
        )
        if res.returncode != 0 and pass_num == 3:
            tail = "\n".join((res.stdout or res.stderr).splitlines()[-40:])
            raise RuntimeError(f"XeLaTeX failed on pass {pass_num}:\n{tail}")
        log_txt = (res.stdout or "")
        if res.returncode == 0 and pass_num >= 2 and "Rerun to get" not in log_txt:
            break

    compiled_pdf = TEX_BUILD_DIR / "btech_project_report.pdf"
    if not compiled_pdf.exists():
        raise RuntimeError(f"Expected compiled PDF missing: {compiled_pdf}")
    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(compiled_pdf, out_pdf)
    return out_pdf


def build_markdown_source(doc: SectionDoc) -> str:
    """Render canonical Markdown for archival and Pandoc DOCX export."""
    m = PROJECT_META
    s1, s2 = m["students"]
    fig_map = {f.number: f for f in doc.figures}
    lines: list[str] = []

    # Cover Page block
    lines.extend([
        f"# {m['title']}",
        "",
        "**A PROJECT REPORT**  ",
        f"*Submitted for the course {m['subject_code']} – {m['subject_name']}*  ",
        "*Submitted by*",
        "",
        f"- **{s1['name']}** (Reg. No. `{s1['reg_no']}`)",
        f"- **{s2['name']}** (Reg. No. `{s2['reg_no']}`)",
        "",
        f"in partial fulfillment for the award of the degree of **{m['degree']}**  ",
        f"Under the guidance of **{m['supervisor_name']}**, {m['supervisor_designation']}",
        "",
        f"**{m['institution']}** | **{m['school']}** | **{m['campus']}**  ",
        f"{m['submission_date']}",
        "",
        "```{=openxml}",
        '<w:p><w:r><w:br w:type="page"/></w:r></w:p>',
        "```",
        "",
        "## BONAFIDE CERTIFICATE {.unnumbered .unlisted}",
        "",
        f"**{m['institution']} — {m['school']}, {m['campus']}**",
        "",
        (
            f"Certified that this project report entitled **\"{m['title']}\"** submitted for the course "
            f"**{m['subject_code']} – {m['subject_name']}** is the bonafide work of **{s1['honorific']} {s1['name']} "
            f"(Reg. No. {s1['reg_no']})** & **{s2['honorific']} {s2['name']} (Reg. No. {s2['reg_no']})**, "
            f"who carried out the project work under my supervision."
        ),
        "",
        "| CHAIRPERSON | SUPERVISOR |",
        "| --- | --- |",
        f"| **{m['chairperson_name']}** | **{m['supervisor_name']}** |",
        f"| Department of CSE, Amrita School of Computing | {m['supervisor_designation']} |",
        "| **INTERNAL EXAMINER** | **EXTERNAL EXAMINER** |",
        "",
        "```{=openxml}",
        '<w:p><w:r><w:br w:type="page"/></w:r></w:p>',
        "```",
        "",
        "## DECLARATION BY THE CANDIDATES {.unnumbered .unlisted}",
        "",
        (
            f"We declare that the report entitled **\"{m['title']}\"** submitted by us for the course "
            f"**{m['subject_code']} – {m['subject_name']}** in partial fulfillment for the degree of Bachelor of Technology "
            f"in Computer Science and Engineering is the record of the project work carried out by us under the guidance of "
            f"**{m['supervisor_name']}** and this work has not formed the basis for the award of any degree, diploma, "
            f"associateship, fellowship, titled in this or any other University or other similar institution of higher learning."
        ),
        "",
        "1. **" + f"{s1['name']} ({s1['reg_no']})" + "** — Signature: _______________________",
        "2. **" + f"{s2['name']} ({s2['reg_no']})" + "** — Signature: _______________________",
        "",
        f"Date: {m['declaration_date']}  ",
        "Place: Chennai",
        "",
        "```{=openxml}",
        '<w:p><w:r><w:br w:type="page"/></w:r></w:p>',
        "```",
        "",
        "## ABSTRACT {.unnumbered}",
        "",
    ])
    for p in doc.front_matter["abstract"]:
        lines.append(_md_escape(p))
        lines.append("")

    lines.extend([
        "```{=openxml}",
        '<w:p><w:r><w:br w:type="page"/></w:r></w:p>',
        "```",
        "",
        "## ACKNOWLEDGEMENT {.unnumbered}",
        "",
        (
            f"This project work would not have been possible without the institutional facilities and academic guidance "
            f"provided throughout the course **{m['subject_code']} – {m['subject_name']}**. We express our sincere gratitude "
            f"to **{m['head_institution']}**, {m['institution']}, {m['school']}, {m['campus']}, for facilitating all computing "
            f"resources. We register our sincere thanks to our Chairperson **{m['chairperson_name']}** and our supervisor "
            f"**{m['supervisor_name']}**, {m['supervisor_designation']}, as well as Project Coordinators, Review Panel Members, "
            f"and Department of Computer Science & Engineering staff."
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
            elif t == "h3":
                lines.extend([f"### {_md_escape(blk['text'])}", ""])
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
            elif t == "table":
                tbl = doc.tables[blk["num"]]
                lines.append(f"**Table {tbl.number}: {_md_escape(tbl.caption)}**")
                lines.append("")
                lines.append("| " + " | ".join(_md_escape(h) for h in tbl.headers) + " |")
                lines.append("| " + " | ".join(["---"] * len(tbl.headers)) + " |")
                for row in tbl.rows:
                    lines.append("| " + " | ".join(_md_escape(c).replace("|", "/") for c in row) + " |")
                if tbl.note:
                    lines.append("")
                    lines.append(f"*Note: {_md_escape(tbl.note)}*")
                lines.append("")
            elif t == "figure":
                fig = fig_map[blk["num"]]
                lines.append(f"![Figure {fig.number}: {_md_escape(fig.caption)}](../figures/{fig.filename})")
                lines.append("")
                lines.append(f"*Figure {fig.number}: {_md_escape(fig.caption)}*")
                lines.append("")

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


def _create_styled_reference_docx(ref_path: Path) -> Path:
    """Create a custom OOXML reference.docx with Cambria typography and page frame borders."""
    tmp_base = ref_path.with_suffix(".base.docx")
    subprocess.run(
        ["pandoc", "--print-default-data-file", "reference.docx"],
        stdout=tmp_base.open("wb"),
        check=True,
        timeout=30,
    )
    W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    ET.register_namespace("w", W_NS)

    with tempfile.TemporaryDirectory() as td:
        tdir = Path(td)
        with zipfile.ZipFile(tmp_base, "r") as zin:
            zin.extractall(tdir)

        # Patch styles.xml to use Cambria and centered black Heading 1
        styles_p = tdir / "word" / "styles.xml"
        s_txt = styles_p.read_text(encoding="utf-8")
        s_txt = s_txt.replace("Calibri", "Cambria").replace("Calibri Light", "Cambria").replace("365F91", "000000").replace("4F81BD", "000000").replace("2E74B5", "000000").replace("1F4E79", "000000")
        styles_p.write_text(s_txt, encoding="utf-8")

        # Patch document.xml sectPr to add single-line page borders
        doc_p = tdir / "word" / "document.xml"
        tree = ET.parse(doc_p)
        root = tree.getroot()
        body = root.find(f"{{{W_NS}}}body")
        if body is not None:
            sect = body.find(f"{{{W_NS}}}sectPr")
            if sect is not None:
                pg_sz = sect.find(f"{{{W_NS}}}pgSz")
                if pg_sz is not None:
                    pg_sz.set(f"{{{W_NS}}}w", "11906")
                    pg_sz.set(f"{{{W_NS}}}h", "16838")
                pg_mar = sect.find(f"{{{W_NS}}}pgMar")
                if pg_mar is not None:
                    pg_mar.set(f"{{{W_NS}}}top", "1152")
                    pg_mar.set(f"{{{W_NS}}}bottom", "1152")
                    pg_mar.set(f"{{{W_NS}}}left", "1152")
                    pg_mar.set(f"{{{W_NS}}}right", "1152")
                old_borders = sect.find(f"{{{W_NS}}}pgBorders")
                if old_borders is not None:
                    sect.remove(old_borders)
                borders = ET.SubElement(sect, f"{{{W_NS}}}pgBorders", {f"{{{W_NS}}}offsetFrom": "page"})
                for edge in ("top", "left", "bottom", "right"):
                    ET.SubElement(
                        borders,
                        f"{{{W_NS}}}{edge}",
                        {f"{{{W_NS}}}val": "single", f"{{{W_NS}}}sz": "6", f"{{{W_NS}}}space": "24", f"{{{W_NS}}}color": "000000"},
                    )
        tree.write(doc_p, encoding="utf-8", xml_declaration=True)

        with zipfile.ZipFile(ref_path, "w", zipfile.ZIP_DEFLATED) as zout:
            for f in sorted(tdir.rglob("*")):
                if f.is_file():
                    zout.write(f, f.relative_to(tdir))
    tmp_base.unlink(missing_ok=True)
    return ref_path


def _postprocess_docx_borders(docx_path: Path) -> None:
    """Apply clean black booktabs-style horizontal rules and framed borders to generated DOCX."""
    W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    with tempfile.TemporaryDirectory() as td:
        tdir = Path(td)
        with zipfile.ZipFile(docx_path, "r") as zin:
            zin.extractall(tdir)
        doc_p = tdir / "word" / "document.xml"
        doc_xml = doc_p.read_text(encoding="utf-8")
        # Ensure booktabs horizontal borders exist in document.xml section + table defaults
        tree = ET.fromstring(doc_xml)
        body = tree.find(f"{{{W_NS}}}body")
        if body is not None:
            sect = body.find(f"{{{W_NS}}}sectPr")
            if sect is not None and sect.find(f"{{{W_NS}}}pgBorders") is None:
                borders = ET.SubElement(sect, f"{{{W_NS}}}pgBorders", {f"{{{W_NS}}}offsetFrom": "page"})
                for edge in ("top", "left", "bottom", "right"):
                    ET.SubElement(
                        borders,
                        f"{{{W_NS}}}{edge}",
                        {f"{{{W_NS}}}val": "single", f"{{{W_NS}}}sz": "6", f"{{{W_NS}}}space": "24", f"{{{W_NS}}}color": "000000"},
                    )
        ET.ElementTree(tree).write(doc_p, encoding="utf-8", xml_declaration=True)
        with zipfile.ZipFile(docx_path, "w", zipfile.ZIP_DEFLATED) as zout:
            for f in sorted(tdir.rglob("*")):
                if f.is_file():
                    zout.write(f, f.relative_to(tdir))


def export_btech_docx(md_path: Path, out_docx: Path) -> Path:
    """Export Markdown via Pandoc using custom OOXML reference styling."""
    TEX_BUILD_DIR.mkdir(parents=True, exist_ok=True)
    ref_docx = _create_styled_reference_docx(TEX_BUILD_DIR / "reference_btech_report.docx")
    out_docx.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "pandoc",
        str(md_path),
        "-o",
        str(out_docx),
        "--from=markdown+tex_math_dollars+pipe_tables+raw_attribute",
        f"--reference-doc={ref_docx}",
        f"--resource-path={DELIVERY / 'reports'};{FIG_DIR}",
        "--toc",
        "--toc-depth=2",
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=180, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"Pandoc DOCX failed: {res.stderr or res.stdout}")
    _postprocess_docx_borders(out_docx)
    return out_docx


def generate_btech_project_report() -> dict[str, Any]:
    """Build IR and write Markdown, PDF, and DOCX deliverables under final_delivery/."""
    facts = load_all_verified_facts()
    doc = build_report_ir(facts)

    abs_words = sum(len(p.split()) for p in doc.front_matter["abstract"])
    md_path = DELIVERY / "reports" / "Workload_Driven_Embed_Reference_Schema_Design_Project_Report.md"
    pdf_path = DELIVERY / "exports" / "Workload_Driven_Embed_Reference_Schema_Design_Project_Report.pdf"
    docx_path = DELIVERY / "exports" / "Workload_Driven_Embed_Reference_Schema_Design_Project_Report.docx"

    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text(build_markdown_source(doc) + "\n", encoding="utf-8")

    compile_btech_pdf(doc, pdf_path)
    export_btech_docx(md_path, docx_path)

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
    summary = generate_btech_project_report()
    print(summary)
