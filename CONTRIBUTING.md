# Contributing

Thanks for helping improve the Restore Hub Python SDK.

1. Create a virtualenv and run `pip install -e '.[dev]'`.
2. Endpoint methods and models are generated. To pick up API changes, replace
   `spec/openapi.json` with the latest spec from `https://api.restorehub.net/api/v1/openapi.json`
   and run `python scripts/generate.py`. Never hand-edit `_generated.py` or `models.py`.
3. Run `ruff check .`, `mypy` and `pytest` before opening a pull request.
4. Add an entry to `CHANGELOG.md`.

Report security issues privately, see `SECURITY.md`.
