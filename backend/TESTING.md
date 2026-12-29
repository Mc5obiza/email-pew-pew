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

The `Live model test` workflow runs it on GitHub after every push to `main`, or by hand
from the Actions tab. Store your NVIDIA key in the repository secret `NVIDIA_API_KEY`.
Without it, the workflow uses the OpenRouter key in the secret `OPENAI_API_KEY`.

## Lint, types, and frontend checks

The `CI` workflow runs these on every push, together with the backend tests and a Docker
build. None of them call an AI model.

```powershell
ruff check .                      # from backend
mypy helper main.py evals         # from backend
npm run lint                      # from frontend
npm test                          # from frontend
```

## Benchmark

`evals/` measures how often generated emails claim things the resume does not say.
See `evals/README.md` for the method and results. It makes about 250 live model calls,
so it is not part of CI:

```powershell
python -m evals.run_benchmark calibrate
python -m evals.run_benchmark generate
python -m evals.run_benchmark judge
python -m evals.run_benchmark report
```

`generate` and `judge` skip finished cases. Delete the files in `evals/results` to
start over.
