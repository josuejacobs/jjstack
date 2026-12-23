# CV Tailoring Checklist & Rubric

Load this reference when auditing an existing CV, pruning a 2-page CV down to
1 page, or reviewing a tailored draft before PDF export.

## 1. The 10-Second Scan

Recruiters typically scan three spots first:

1.  **Latest Job Title & Subtitle:** Does the headline/title immediately signal
    relevance to the target role? Replace generic or overly academic subtitles
    (e.g., `Computer Scientist`) with a targeted engineering title (e.g.,
    `Software & AI Engineer`).
2.  **Company Name:** Keep it prominent and easy to scan.
3.  **First Bullet Under the Latest Role:** This is where most CVs lose the
    reader.
    *   **Avoid:** Passive duty statements (`Working on...`, `Responsible
        for...`, `Development of...`) or vague buzzwords (`Passionate,
        results-driven professional`).
    *   **Lead with:** The single strongest, JD-relevant thing the candidate
        built, fixed, scaled, or improved—stated plainly with concrete impact.
    *   **Read-it-out-loud test:** Read the first bullet out loud. If it sounds
        like stiff corporate jargon or a LinkedIn bio, rewrite it the way you
        would explain an accomplishment to another engineer.

## 2. ATS & AI-Screening Hygiene

*   **Single-column layout:** Avoid multi-column grids, text boxes, progress
    bars, and decorative icons that break parsers.
*   **Exact, truthful keywords:** Surface the actual languages, cloud services,
    and AI/ML tools the candidate used in production inside the relevant
    Experience bullets—not just in a detached Skills list at the bottom.
*   **Full contact URLs:** Use `github.com/<user>`, `linkedin.com/in/<user>`,
    and personal domain links instead of icon-only handles (icon fonts often
    extract as private-use Unicode glyphs).
*   **No hyphenation artifacts:** Disable CSS/LaTeX automatic hyphenation
    (`hyphens: none` / `\hyphenpenalty=10000`) so words like `infrastructure` or
    `multi-revision` never split with soft hyphens in extracted PDF text.
*   **No dated footers:** Omit generation dates or page-number footers that
    make a CV look stale or cluttered.

## 3. Translating Internal Jargon to External Terms

When incorporating material from internal performance reviews or brag docs:

*   **Strip internal codenames, people's names, and org acronyms** that mean
    nothing outside the company (and may be confidential).
*   **Use industry-standard equivalents:**
    *   `CR` / `CL` / internal code-review shorthand → **pull requests** or
        **shipped changes**
    *   Internal wiki / SOP codenames → **operational runbooks** or
        **architecture specs**
    *   Internal incident / severity codes (`LSE`, `COE 12345`, `MCM`) →
        **high-severity production outage**, **postmortem**, **production
        change**
    *   Internal deployment/packaging tool names → describe the real
        underlying stack (**AWS CDK**, **CI/CD pipeline**, **Lambda**,
        **DynamoDB**, **S3**, **PrivateLink**)

## 4. Anti-Hallucination Rules

*   Every language, framework, metric, scale figure, and project claim must come
    directly from the user's existing CV, work summary, or explicit answers.
*   Never assume a candidate used a language (e.g., Python) at a specific job
    unless they confirm it.
*   When a user mentions a project they haven't detailed yet, add a clear
    placeholder and ask for the facts rather than filling in guesses.

## 5. Pruning to 1 Page

When a CV spills onto a second page, cut in this order:

1.  **High school education** (once the candidate holds a university degree and
    multiple years of experience).
2.  **Old university clubs / extracurriculars** from early college years.
3.  **Introductory online certificates** (e.g., basic MOOCs) that are redundant
    with an advanced degree or senior title in the same field.
4.  **Tall vertical skill lists:** Collapse into a compact 3–4 line grouped
    **Technical Skills** block (`Languages`, `Cloud & Infrastructure`,
    `AI & ML`, `Frameworks & Tools`).
5.  **Older roles (5+ years ago):** Condense to 1–2 high-signal bullets so the
    most recent 1–2 roles carry the majority of the page.

## 6. Short Application Questions

When the application form asks a free-text question (e.g., client-facing
experience or AI/agentic work):

*   Keep it to **1–2 short paragraphs (~120–180 words)** unless a different
    length is requested.
*   Answer **every part** of the prompt explicitly with concrete examples and
    real metrics from the tailored CV.
*   Avoid generic openers (`I am passionate about...`, `I am excited to apply
    for...`)—jump straight into what you built and shipped.
