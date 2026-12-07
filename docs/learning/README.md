# SwedenHelp: Production Edition study notes

This folder is a running study log for turning SwedenHelp into a production-grade LLM system that you can measure. Each phase has one file with the same sections:

1. **What we built**: the change, and the files it touched.
2. **Process**: the steps and commands, in the order we ran them.
3. **Decisions**: short decision records (context, options, choice, trade-off). Interviewers probe these.
4. **Concepts**: the theory you need to explain the change without notes.
5. **What failed / gotchas**: real problems we hit. This feeds the README's "what failed" section.
6. **Further learning**: where to go deeper.
7. **Interview questions**: each question has a model answer. Try to answer it yourself before you open it.

## Phases
| # | File | Status |
|---|---|---|
| 0 | [00-roadmap.md](00-roadmap.md): goals, overall architecture, project-level decisions | done |
| 1 | [01-docker-local-stack.md](01-docker-local-stack.md): DB abstraction, Dockerfile, compose, seeding | done: seeded and parity-checked |
| 2 | 02-evals.md: golden set, retrieval and answer metrics, LLM judge | todo |
| 3 | 03-tracing.md: Langfuse spans, token and cost tracking | todo |
| 4 | 04-ci-eval-gate.md: GitHub Actions regression gate | todo |
| 5 | 05-results-and-retro.md: final numbers, CV line, what failed | todo |

## How to study this
- After each phase, close the file and explain the "Decisions" section out loud in under 2 minutes per decision.
- Answer every interview question before you open its model answer. Mark the ones you got wrong and come back to them after 3 days.
- Fill numbers into the CV line only from real eval output. Never estimate them.
