# Verification report

## Executed checks
- Nine API integration tests passed against MongoDB 7.0.16. Two Vitest checks passed. The production build completed. The Playwright workflow passed at a 390 px citizen viewport and desktop staff viewports.

- Python integration tests against a real MongoDB 7.0.16 instance on Linux, plus the mongomock development path. Cases exercise scoped reads and analytics, concurrent claim, notes and transfer, stale revisions, job retries, SLA, refresh/logout, registration, organization matching, and SVM artifact loading.
- TypeScript compilation, production Vite bundle, and Vitest unit tests.
- CPU training of the calibrated SVM and BiLSTM, and separate DistilBERT fine-tuning runs against the same pinned data split. The model evaluation dashboard reads the exported JSON. Cold and warm evaluation timings are separate from end-to-end inference.
- Language detector fixtures plus authored pipeline evaluation reports in ml/reports. Exact results and missing outputs are recorded per case.
- Hugging Face metadata and weight HTTP access probes, actual dataset downloads, and verification of alternative pretrained checkpoints.

## Limits of the verification

- Docker Compose and native Apple Silicon execution were outside the available Linux environment.
- There is no representative, independently human-reviewed multilingual benchmark yet. The included 18 authored examples establish test cases, and the 20 examples per language target remains open.
- The anonymous runtime cannot load gated IndicTrans2 weights. The default translation backend is the publicly downloadable, noncommercial NLLB. Optional IndicLID/IndicXlit integrations need separate weights and runtime verification.
- A validated CityPower utility classifier is unavailable. Central manual routing remains functional for all configured categories.
- Model availability errors preserve original receipts. Model confidence, lexical fact checks, fuzzy linking, and machine translation should be reviewed by staff during the demo.
- MongoDB ticket writes are optimistic and claims are atomic. The separate audit and notification writes lack multi-document transactions in the standalone setup. The app has no automated data retention job.
- Nonessential acceptance gaps include editable central sector taxonomy, production privacy tooling, and independent multilingual adequacy assessment. The prototype has neither statutory workflows nor real submission integration.

## Observed classifier results

| Sector | Held-out examples | SVM macro F1 | BiLSTM macro F1 | DistilBERT macro F1 |
|---|---:|---:|---:|---:|
| Banking | 232 | 0.990 | 0.550 | 0.604 |
| E-commerce | 75 | 0.805 | 0.490 | 0.379 |
| Telecom | 152 | 0.919 | 0.692 | 0.365 |

The urgency SVM reached 0.875 macro F1 on 426 held-out examples. These results apply to the pinned synthetic English split of 3,048 mapped rows. DistilBERT was limited to one epoch, with five encoder blocks frozen for Telecom to fit the verification environment. Confidence calibration, latency, review rates and full confusion matrices are in ml/artifacts/metrics.json.

Quantized NLLB translated native-script Hindi, Kannada, Tamil and Telugu in isolated CPU smoke tests and produced an English-to-Kannada reply. The bulkier configurations hit the verification environment's memory limit when combined with other components, which prompted the lower-memory translation path. Results for the optional IndicLID native fastText detector appear in ml/reports/indiclid.json. It abstained on the three Tamil examples at the selected confidence threshold, so it remains optional.

The Linux runtime exercised the actual Kannada complaint analysis through FastAPI, MongoDB and the durable worker. CTranslate2 int8 NLLB was the successful low-memory runtime. Package resolution was checked on Linux, and Python 3.11 ARM64-compatible wheel metadata was confirmed for PyTorch, CTranslate2, ONNX Runtime, Lingua, IndicTransToolkit, and scikit-learn. ONNX Runtime requires macOS 13 or newer. See mac-compatibility.json for the observed artifact names.

The default profile leaves the optional FLAN-T5 pass disabled. The pipeline benchmark uses the model-generated English directly. Both language identification and translation were evaluated on authored examples rather than independent native-speaker ratings.

In the final 18-case pipeline run, CTranslate2 returned 15 of 15 attempted translations, scored 53.6 chrF and 27.4 BLEU against the authored references, and suggested the expected department in 68.8% of designated cases. The simple lexical fact check passed 55.6% of cases. The human-review-rate numerator includes citizen confirmation. The benchmark does not establish generalization or human-rated adequacy.
