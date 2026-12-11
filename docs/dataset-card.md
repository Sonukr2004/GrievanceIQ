# Dataset card

The workspace downloaded the Nandi synthetic grievance training JSONL and the Bitext English support CSV from the pinned public revisions in ml/prepare.py. The model-facing schema includes English text, sector, taxonomy category, original label, urgency where available, source, revision, license, row ID, group ID and split.

| Candidate | Evidence and intended use |
|---|---|
| LatentAILabs/nandi-grievance-synthetic | Apache-2.0. Downloaded training rows, inspected categories and schema. English subsets train office-specific classifiers and urgency. Excludes off-topic sectors, out of scope, and inconsistent urgency labels. |
| bitext/Bitext-customer-support-llm-chatbot-training-dataset | CDLA-Sharing-1.0. Downloaded CSV. Uses specific payment, return, and refund intents only when text supports the complaint mapping. |
| ai4bharat/IndicSentiment | Repository metadata and native-language split files reachable. It was excluded from training. The sentiment path instead uses the Cardiff model on English. |
| CFPB narratives archive | The archive's public landing page responded. It was excluded from training and evaluation. |
| Authored benchmark | 18 fictional examples, three per language or variety. English references and expected routing were authored for this project. Independent human review has not been performed. |

The source data are synthetic. Broad labels are mapped conservatively through documented text filters. Lexical mapping rules can make the held-out synthetic task easier than real complaint classification. The script removes contact strings/numeric patterns and canonical duplicates, then groups similar opening templates before a seeded approximately 70/15/15 split. It does not guarantee clustering of all semantically equivalent paraphrases. Non-English source rows are excluded to avoid translation-related train/test duplication and keep English model comparison consistent. Raw source files are downloaded on demand and excluded from distribution.

The candidate row labels did not support a defensible CityPower utility classifier. Utilities remain a functional tenant with central/manual triage. A new utility dataset with representative labels is required to compare utility classifiers. Some existing categories likewise have weak or sparse labels. The shipped metrics describe only the labels shown in each confusion matrix.
