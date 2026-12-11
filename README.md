# GrievanceIQ

GrievanceIQ is a local academic prototype for multilingual consumer grievance handling. A citizen submits a complaint, the central authority reviews suggestions and routes it, and simulated organization staff handle and resolve it. The database and NLP models run locally. ShopKart, QuickBuy, NovaBank, ConnectTel, and CityPower are fictional participants.

## Start on an Apple Silicon Mac

Use macOS 13 or newer and install native ARM64 Python 3.11, Node.js 22, and MongoDB 7 or Docker Desktop. From the extracted project root:

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r backend/requirements.txt -r backend/requirements-models.txt
cp .env.example .env
python -c 'import secrets; print(secrets.token_hex(32))'
```

Put the generated value in `JWT_SECRET` and choose a unique 12-character-or-longer `DEMO_PASSWORD`. Export the file after editing it. Keep the same web origin in the browser and `FRONTEND_ORIGIN`.

```bash
set -a
source .env
set +a
```

To use Docker for the database only, run the following in another terminal. If MongoDB is already installed locally and running on port 27017, use that instance.

```bash
docker run --name grv-mongo -p 127.0.0.1:27017:27017 -v grv-db:/data/db mongo:7.0
```

Seed fictional organizations and users. In real NLP mode, download the pretrained weights before starting the worker. The first cache fill takes several gigabytes. `HF_HOME` can point to an external drive.

```bash
python -m scripts.seed_demo
python -m scripts.download_models --skip-normalizer
```

Start the API and the worker in separate terminals. In each, activate the same venv and export the same .env as above.

```bash
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

```bash
python -m backend.app.worker
```

Start the frontend in a third terminal.

```bash
cd frontend
npm ci
npm run dev
```

Open [GrievanceIQ](http://localhost:5173). The API schema is available at [FastAPI Swagger UI](http://127.0.0.1:8000/docs). Run `curl http://localhost:5173/api/v1/health/ready` to check the database connection through the web entry point.

The default CPU classifier uses the supplied SVM artifacts. `ISSUE_MODEL=bilstm` uses the included BiLSTM exports. `ISSUE_MODEL=distilbert` requires locally trained exports. Restart the worker after exchanging artifacts. Only load artifacts from this package or your own training runs.

### Translation and small-memory settings

- `TRANSLATION_MODEL=nllb-ct2` uses a CPU-oriented int8 NLLB export under the upstream noncommercial license. `TRANSLATION_MODEL=nllb-onnx` and `TRANSLATION_MODEL=nllb` select the ONNX and PyTorch exports.
- `TRANSLATION_MODEL=indictrans2` uses the smaller IndicTrans2 checkpoints. Accept the terms for both Hugging Face repositories, then supply a read-only `HF_TOKEN`. The toolkit preprocesses and postprocesses model input and output. Both anonymous downloads returned HTTP 401 in this run.
- The default low-memory configuration keeps the raw model translation as normalized English. To enable the FLAN-T5 rewriting pass, set `NLP_NORMALIZE=true` and run the model downloader without `--skip-normalizer`. Both texts remain separately labeled. `NLP_MODE=manual` exercises all ticket workflows while marking model analysis unavailable.
- The default language detector uses Lingua plus a documented Kannada script detector. For optional IndicLID fastText inference, install the fastText Python binding and run `python -m scripts.download_indiclid native` or `python -m scripts.download_indiclid roman`. Point `INDICLID_NATIVE` and `INDICLID_ROMAN` to trusted extracted v1.0 binary weights. IndicXlit is optional and experimental. Its `ai4bharat.transliteration` runtime must be installed separately. Without it, Hinglish complaints still reach central review.
- Keep `NLP_DEVICE=cpu` on M1 for the initial run. Generation defaults to float16 to limit memory. If your CPU runtime has an unsupported operator, set `NLP_GENERATION_PRECISION=float32`. For architecture errors, check that `python -c 'import platform; print(platform.machine())'` reports `arm64` and recreate the venv with native Python. The full stack was tested in Linux where indicated in the testing report.

### All services in Docker

After setting .env:

```bash
docker compose up -d mongo
docker compose run --rm api python -m scripts.seed_demo
docker compose run --rm worker python -m scripts.download_models --skip-normalizer
docker compose up --build
```

To build a manual-triage-only image, use `INSTALL_MODELS=false docker compose up --build` after setting `NLP_MODE=manual` in .env. The compose configuration mounts the bundled artifacts read-only and shares the model cache between API and worker. Docker Compose startup requires local Docker, which was unavailable in the verification environment.

## Demo accounts

All demo account passwords are the `DEMO_PASSWORD` you choose. An optional `CENTRAL_ADMIN_EMAIL` and `CENTRAL_ADMIN_PASSWORD` replace the central demo credentials during initial seeding.

| Role | Email |
|---|---|
| Citizen | citizen@example.com |
| Second citizen | citizen2@example.com |
| Central administrator | central@example.com |
| ShopKart administrator | shopkart.admin@example.com |
| ShopKart Returns & Refunds agent | shopkart.agent@example.com |
| ShopKart Logistics agent | shopkart.logistics.agent@example.com |
| ShopKart Payments agent | shopkart.payments.agent@example.com |
| ShopKart General Support agent | shopkart.general.agent@example.com |
| ConnectTel administrator | connecttel.admin@example.com |
| ConnectTel Technical Support agent | connecttel.agent@example.com |

Use separate browser profiles or private windows for simultaneous roles. Submit the Hinglish ShopKart case from the specification, then check its saved original text and review warnings. As central reviewer, choose ShopKart, Damaged Product, and a reason to route it to Returns & Refunds. As the ShopKart agent, claim the ticket, add a private note, reply publicly, and resolve. Confirm as the citizen. Log in as ConnectTel to verify that the ShopKart ticket is absent. To demonstrate a transfer, reopen as central admin, choose ConnectTel with a telecom category, and verify that ShopKart loses case access. The central audit retains the transfer.

## Reproduce training and evaluation

```bash
python -m ml.prepare
python -m ml.train --model svm
python -m ml.train --model bilstm --epochs 4
python -m ml.train --model distilbert --sector banking --epochs 1
python -m ml.train --model distilbert --sector ecommerce --epochs 1
python -m ml.train --model distilbert --sector telecom --epochs 1 --freeze-distilbert-layers 5 --distilbert-batch-size 8
python -m ml.evaluate_pipeline --lid-only --output ml/reports/language.json
python -m ml.evaluate_pipeline --output ml/reports/pipeline.json
```

The public dataset files are pinned by SHA. `ml/mapping.csv` documents the weak labels. A split SHA in `metrics.json` prevents mixing evaluation runs on different rows. Classifiers compare on the same held-out rows for each sector. See [dataset card](docs/dataset-card.md) and [model card](docs/model-card.md).

In Colab, unpack the project, set the working directory to the project root, and install the Python requirements cells from above. Run `python -m ml.prepare` and the same training commands with `--device cuda` for the neural models. Download the `ml/artifacts/distilbert-*` directories plus `metrics.json` and copy them into the local artifact directory. The exported weights are CPU-compatible. DistilBERT weights are reproducible via the training scripts and excluded from the archive because the three exports total roughly 760 MB.

## Tests and design

```bash
python -m pip install -r backend/requirements-dev.txt
TEST_MONGODB_URI=mongodb://127.0.0.1:27017 python -m pytest -q
cd frontend
npm test
npm run build
npx playwright install chromium
npm run test:e2e
```

The frontend run requires the seeded server and browser. Set `DEMO_PASSWORD` to the seed password in the terminal running Playwright. With no `TEST_MONGODB_URI`, Python tests use mongomock.

See [architecture](docs/architecture.md), [API notes](docs/api.md), [testing report](docs/testing.md), and [original specification](docs/specification.md). The public dataset and model licenses remain with their respective authors.

## Viva walkthrough

1. Explain why submission is independent of inference. MongoDB stores the complaint and a job, then a separate worker attempts analysis. A lease and bounded retries let another worker recover an interrupted job.
2. Compare the models. The SVM uses word and character n-grams, the BiLSTM learns bidirectional sequence features, and DistilBERT fine-tunes contextual representations. The calibrated scores inform abstention. Each model uses the same held-out split within its sector.
3. Trace a decision. Language detection and translation prepare English text. Organization linking joins against the approved registry. Sector and category select an organization-specific department. Multiple candidates or an uncertain prediction go to central review.
4. Demonstrate access enforcement. A citizen query filters by citizen ID, organization staff by tenant, and agents by assigned case or eligible department. Transfer updates the ticket's owner and department and the client only sees authorized notes.
5. Explain why the demo results differ from leaderboard metrics. The held-out public data are synthetic and weakly mapped. The authored multilingual benchmark shows errors in unfamiliar wording, model fact preservation, and unsupported categories.
