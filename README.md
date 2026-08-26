# CrackedIt

A multi-agent placement prep assistant built with [CrewAI](https://github.com/joaomdmoura/crewAI).

CrackedIt will eventually:

- Research a target company (news, culture, recent developments)
- Draft likely interview questions based on that research
- Suggest improvements to a resume tailored to the target role/company

## Status

This project is currently in the scaffolding phase — no agents, tasks, or crew
logic have been implemented yet. See `main.py` for the current entry point,
which only verifies that the environment is configured correctly.

## Project structure

- `agents/` — agent definitions (coming later)
- `tools/` — custom CrewAI tools (coming later)
- `tests/` — test suite
- `main.py` — entry point
- `requirements.txt` — Python dependencies
- `.env.example` — template for required environment variables
