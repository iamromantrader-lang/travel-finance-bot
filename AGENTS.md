# AGENTS.md

## Scope

Travel Finance Bot. Apply these rules throughout the repository and at every development stage. Follow the current task scope; do not implement later stages without authorization.

## Architecture and code

- Use Python 3.12+, asynchronous Aiogram 3, HTTPX, aiosqlite and SQLite. Use Decimal for monetary calculations.
- Organize code into cohesive Python packages: api, services, db, handlers. Add subpackages for keyboards, formatting or domain models only when justified.
- Keep dependencies directed from handlers to services to interfaces and infrastructure. Keep Telegram and HTTP details out of financial calculations.
- Apply SOLID, dependency injection, Repository, Adapter and Service Layer where useful. Avoid speculative abstractions and unnecessary design patterns.
- Aim for 200-300 lines maximum per source file, including tests. Split by responsibility before exceeding 300 lines; do not pad short files or split mechanically. Report justified exceptions before introducing them.
- Use clear names, type hints, small functions, explicit error handling and parameterized SQL. Scope user records by authenticated user ID.
- Comments and docstrings explain actual behavior, contracts or non-obvious constraints only. No agent narration, progress reports, future plans or historical work summaries in code files.
- Do not use em dash characters (U+2014) anywhere in repository text or code. Use ordinary hyphens, colons or punctuation instead.

- Write comments, docstrings, user messages, exception descriptions, diagnostics, documentation and test scenario descriptions in Russian.
- Keep class, function, variable, package and technical identifier names in English.
- Keep library and protocol names, external API parameters and technical constants unchanged.
- Do not add comments without a useful explanation. Use UTF-8 for repository text.
- Do not use U+2014 in any tracked text file.

## Git workflow

- Start each task by checking git status -sb and the current branch. Preserve existing user changes.
- Use local Git from the beginning. Work on the authorized feature branch; create focused local commits after verified stages.
- Never push, merge, create pull requests, rewrite history or discard user changes without explicit authorization.
- Keep secrets, .env, virtual environments, databases and local logs out of Git. Provide .env.example with placeholders only.

## Context and token economy

- Inspect only relevant files and ranges. If the location is known, open that fragment directly.
- Use rg -l to locate files, rg -c to count matching lines, rg -n with narrowly scoped patterns to locate exact matches. Exclude generated files, dependencies and unrelated directories.
- Do not dump whole files, repository trees, diffs or logs when a targeted fragment is sufficient.
- Redirect verbose command stdout and stderr into ignored local log files. Do not read or dump raw stdout/stderr logs. Inspect only targeted matches with rg, bounded context and result counts. Check exit codes separately. Never log secrets.
- Example (POSIX shell): mkdir -p .logs; python -m pytest -q > .logs/pytest.log 2>&1; rc=$?; printf 'exit=%s\n' "$rc"; rg -n -m 15 'FAILED|ERROR|passed|failed|skipped|warning' .logs/pytest.log
- Keep .logs/ ignored. Use equivalent PowerShell redirection and $LASTEXITCODE on Windows. Do not assume a failed command passed merely because grep succeeded.
- Reuse verified results; rerun only affected tests after changes. Run a full suite at integration or release gates, or when risk warrants it.
- Use subagents only when they materially improve the task. Do not fabricate agent execution or model identities.

## Verification and reporting

- Develop without real API credentials using injected mock clients and temporary databases until live testing is authorized.
- Verify changed behavior, error paths, isolation, secret handling and relevant edge cases. Keep tests deterministic.
- For every task response use exactly these sections in order: BASELINE ANSWER, SELF-QUESTIONS, VERIFICATION, FINAL VERIFIED ANSWER.
- SELF-QUESTIONS contains exactly six checks. VERIFICATION reports evidence, uncertainty and necessary corrections for each check. Provide concise verification summaries, not private reasoning.
- State reasonable assumptions. Ask a focused clarification only when missing information materially blocks safe progress. Use current authoritative sources when needed and available; otherwise disclose limitations.
- Final report includes actual changes, test counts and exit status, blockers, local commit hash, Git status and estimated stage progress when applicable. Distinguish observed results from assumptions.
- No emojis, filler, hype, redundant summaries or unsolicited next steps. Stop at the requested stage.
