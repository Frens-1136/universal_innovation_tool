# Contributing to Universal Innovation Tool

Contributions are welcome! Please follow these guidelines:

1. Fork the repository and create a feature branch.
2. Set up a local virtual environment and install dev dependencies:
   ```bash
   python -m pip install -e ".[dev]"
   ```
3. Ensure all checks pass before opening a pull request:
   ```bash
   pytest
   ruff check src tests
   mypy src
   ```
4. Never commit `.env` files, API keys, or fabricated test fixtures that claim live external results.
5. Keep modules focused, typed, and documented.
