# Backend tests

Install the backend and test dependencies from the `backend` directory:

```powershell
python -m pip install -r requirements-test.txt
```

Run the full suite, or select a test category:

```powershell
python run_tests.py
python run_tests.py --suite unit
python run_tests.py --suite integration
```

Run the complete CLI pipeline (all tests followed by the live 10-row LLM
smoke test), or use `--tests-only` to avoid external model calls:

```powershell
python run_pipeline.py
python run_pipeline.py --tests-only
```

Additional pytest options can be passed through, for example:

```powershell
python run_tests.py --suite integration -q
```

The integration tests exercise the FastAPI application through its ASGI test
client. Tests that cover email generation use a local fake graph or LLM and do
not make external model or Gmail API calls.

## Live LLM smoke test

`samples/mock_internships.xlsx` contains ten fictional internship listings with
example.com recipient addresses. The live smoke test uses the configured
model. Set `NVIDIA_API_KEY` (or `OPENROUTER_API_KEY`) in the
environment or in `backend/.env` before running the complete CLI pipeline:

```powershell
python run_pipeline_smoke_test.py
```

This makes real LLM calls and may incur provider charges. It does not call Gmail
or send email; it verifies that all ten drafts are generated through the API.

GitHub Actions runs the test suite on every branch push. Any push to `main`
(including direct pushes and merges from any branch) runs the full pipeline,
including the live smoke test. Store your NVIDIA key in the repository
secret `NVIDIA_API_KEY`. Without it, the workflow uses the OpenRouter key in the
secret `OPENAI_API_KEY`.
