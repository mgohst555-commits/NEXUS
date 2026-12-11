# NEXUS

An AI workforce engine for small businesses, built by [Necir Labs](https://github.com/mgohst555-commits).

A manager component classifies and plans tasks, then routes them to specialized agents (research, writing, coding) through a provider registry that supports multiple AI providers. Results are meant to be verified and stored with evidence.

## Status
Early-stage and in active development. Built entirely on an Android phone in Termux.

- Task creation, classification and planning
- Provider registry and routing
- SQLite persistence
- Identity and security modules
- Automated test suite (pytest)
- Planned: execution engine, verification, dashboard

## Stack
Python 3, Flask, SQLite, Requests, Pytest. No Docker or root needed.

## Run the tests
    pip install flask requests pytest
    pytest

## Configuration
API keys are read from environment variables only. Never commit keys.

## License
MIT
