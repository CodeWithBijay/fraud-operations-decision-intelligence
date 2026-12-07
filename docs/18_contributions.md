# 18 — Contributions

## Week 11 — Model evaluation and decision support

| Member | Contribution |
|---|---|
| Bijay | Built the time split and leakage checks; ran validation, model selection and the single final test; implemented the Week 11 application updates; prepared the user-test protocol |
| Gerald | Co-developed the evaluation design and the improvement candidates; reviewed the error analysis; contributed to the evaluation report and the presentation video |

**Use of generative AI:** Claude was used to draft code and documentation and to run a labeled pilot walkthrough of the
app. All results come from the project's own scripts.

## Weeks 12–13: Validation of the decision-support application

| Member | Requirements | Testing and evidence | Application changes | Documentation |
|---|---|---|---|---|
| Bijay Bahadur Paudel | Wrote the decision requirements R1–R5 (`docs/22`) | Ran the database validation (`scripts/validate_week12.py`, `evidence/E01`–`E03`, `E05`); facilitated the task-based user test (`evidence/E04`) | Sign-in with Lead/Analyst roles; user-test fixes (estimate vs. actual, what-if takeaway, new-customer note, capacity trade-off); Assistant chatbot (Gemini RAG) and glossary; glossary and retrieval fixes from TEST-22/23 | Validation matrix, memo (`docs/23`), evidence index, video |
| Gerald Hlabiso | Reviewed R1–R5 against the KPIs and the Lead's decisions | Owned the data and report validation tests in the matrix (TEST-01 to TEST-12, TEST-32 to TEST-36): data integrity, rule recomputation, threshold sensitivity, on-screen totals vs. SQL, volume reconciliation, what-if checks, decision-log traceability, z-score range (TEST-33 fail) | Flagged fixes from his tests: z-score floor, locking the analyst name to the signed-in user, estimate vs. tested labels | Matrix entries and evidence for his tests (`evidence/E01`, `E02`); review of the memo |

Generative AI (Claude) helped draft the validation scripts, SQL checks and documents. The team ran the checks,
reviewed every number against the outputs, and is responsible for the conclusions.

## Week 15: Final report, presentation and artifacts

| Member | Contribution |
|---|---|
| Bijay Bahadur Paudel | Application features after validation (triage, assignment, two-person review, case summary, connections, daily summary); final report drafting; presentation (application, validation, limits, reflection) |
| Gerald Hlabiso | Final report review (methods and results); presentation (problem, research questions, data, models, results, MS Analytics skills) |

Final report: `docs/24_final_report.docx`. Generative AI (Claude) helped draft the report and slides; all figures come from the project's own outputs.
