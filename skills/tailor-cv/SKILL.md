---
name: tailor-cv
description: >-
  Use this skill when the user wants to audit, rewrite, preview, or export a
  custom 1-page CV tailored to a specific job posting (and optionally draft
  short application answers).
---

# Tailor a Custom CV for a Specific Job Posting

Follow this workflow to turn a base CV and a target job posting into a crisp,
ATS-friendly, 1-page tailored CV without fabricating experience.

## Steps

1.  **Collect inputs**
    *   Read the target job description (fetch the posting URL directly when
        accessible, or ask the user to paste the JD if blocked).
    *   Read the user's current CV (including both visual layout and extracted
        text if it is a PDF) plus any supplementary work summaries, brag docs,
        or project notes they provide.
2.  **Check hard fit gates first**
    *   Before rewriting, flag non-negotiable eligibility gates from the JD:
        work authorization or security clearance, location/relocation or travel
        requirements, and whether the role strictly aligns with the user's
        experience.
    *   Note if the posting explicitly mentions AI/ATS screening.
3.  **Audit the current CV**
    *   Evaluate the CV against the JD and [cv-checklist.md](./references/cv-checklist.md):
        10-second scan (subtitle, latest title/company, bullet #1), keyword &
        stack gaps, length/page spill, internal jargon, and typos/formatting.
    *   Present concise, concrete findings before rewriting.
4.  **Clarify missing facts before drafting**
    *   Never invent languages, tools, metrics, or project details.
    *   Ask short, targeted questions for missing production stack, relevant
        projects, or stakeholder-facing work. If a project is still pending
        details, insert an explicit placeholder instead of guessing.
5.  **Write a 1-page tailored Markdown CV**
    *   Use a clean single-column Markdown structure: Name, targeted subtitle,
        single-line contact header (with city + full clickable URLs),
        `Experience`, optional `Selected Projects`, compact `Technical Skills`,
        and `Education`.
    *   Put the strongest JD-matched achievement in **bullet #1** under the
        most recent role and ensure every bullet passes the "read it out loud"
        test (plain, active, specific—no corporate fluff).
    *   Translate all internal company acronyms, codenames, and proprietary
        terms (e.g., internal review tools → `pull requests`, internal
        operational docs → `runbooks`) into clear external engineering terms.
6.  **Preview and iterate interactively (optional)**
    *   Start a live local preview server so the user can review changes on
        refresh:
        ```bash
        ./scripts/preview_cv.py /path/to/cv-tailored.md --port 4321
        ```
    *   Apply user edits quickly and keep the Experience section focused (avoid
        overloading any single role).
7.  **Export a 1-page ATS-clean PDF and verify it**
    *   Render the Markdown CV to a Letter PDF via headless Chrome/Chromium:
        ```bash
        ./scripts/render_cv_pdf.py /path/to/cv-tailored.md /path/to/cv-tailored.pdf
        ```
    *   Inspect **both** the rendered PDF image and extracted text to confirm:
        exact 1-page fit, balanced margins, single-line contact header,
        clickable links, and clean text extraction with zero hyphenation breaks
        or garbled icon glyphs. If it spills onto page 2, adjust spacing or
        tighten lines and re-verify.
8.  **Draft short application answers (if requested)**
    *   Write concise, natural, human-sounding answers grounded strictly in the
        tailored CV and work summary—no buzzwords and no internal jargon.
