# PaperLens

PaperLens is a local research workspace for reading PDFs, asking questions with page citations and comparing papers. Open a source next to the conversation to check an answer against the original page.

- Upload PDFs, search passages and read short, detailed, simplified or section-by-section summaries.
- Ask follow-up questions, inspect extracted tables and figures, and export reports as Markdown or PDF.
- Keep folders, favorites, notes and highlights in a local library. An optional administrator account manages users and documents.

## How it works

The React frontend uses Vite, PDF.js and Tailwind. The FastAPI backend extracts text with PyMuPDF and uses English Tesseract OCR for scans. It stores local metadata in SQLite and indexes MiniLM embeddings in Chroma. Keyword and semantic retrieval provide context for the local Ollama model. Auto mode may answer from general knowledge. Choose paper mode when you need evidence from the selected documents.

OCR, chart interpretation and generated answers can be wrong. Check the cited page for exact figures, formulas and table values. General answers may have no paper citation.

## Run locally

Use Python 3.12, Node.js 22.12 or newer with npm, Ollama, and Tesseract with English language data. Install the macOS prerequisites with Homebrew if needed.

```sh
brew install python@3.12 node ollama tesseract
```

From the repository root, prepare the Python environment and install frontend packages. These commands use a POSIX shell. Keep the directory layout intact for the optional Mac launcher.

```sh
cd paperlens/backend
python3.12 -m venv .venv312
.venv312/bin/python -m pip install -r requirements.txt
cp .env.example .env
cd ../frontend
npm ci
cd ../..
```

Use the copy command only on first setup. The template enables local vision with Gemma 3. A platform-specific dependency snapshot is also available in `paperlens/backend/requirements-macos.lock`. On Windows use `py -3.12`, `.venv312\Scripts\python.exe` and `Copy-Item` in place of the POSIX equivalents. Set `TESSERACT_CMD` to the Tesseract executable if it is outside your PATH.

Start Ollama with `ollama serve` if it is not already running. In a separate shell, fetch the model once.

```sh
ollama pull gemma3:4b
```

Internet access is needed for packages, model weights and the first MiniLM download. No API key is required for this configuration.

### Start the servers

From the repository root, run each block in its own terminal.

```sh
cd paperlens/backend
.venv312/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

```sh
cd paperlens/frontend
npm run dev -- --port 5173
```

Open [PaperLens](http://127.0.0.1:5173/) and create a local account. Upload a PDF you have permission to use and wait for indexing. Try asking “What problem does this paper address?” and open a citation. The [health endpoint](http://127.0.0.1:5173/api/v1/health) checks the frontend proxy and API. Run one backend worker and keep the services on loopback.

### Optional Mac launcher

After setup, stop the manual frontend and API. With Xcode Command Line Tools installed, run these commands from the repository root on macOS 12 or newer.

```sh
sh paperlens/macos/build.sh
open PaperLens.app
```

The locally built app starts the services, opens the browser and restarts managed processes that exit. The book menu offers logs and Quit. The compatibility shortcut `Start PaperLens.command` needs the built app. Reuse only one copy at a time because the ports are shared.

## Data and configuration

- Set model options in `paperlens/backend/.env` and restart the backend. The optional external provider can transmit paper content. The example uses local Ollama.
- The default library is under `paperlens/storage/`. Set the environment variable `PAPERLENS_STORAGE` before starting the backend for a separate library. Keep custom storage outside the repository.
- For an administrator, run `.venv312/bin/python create_admin.py` from the backend directory. Enter a new email address and password interactively. No default account is included.
- Keep papers, exports, logs, keys and evaluation output private. Review staged changes before publishing. This package contains source and dependency manifests only.

## Tests

From `paperlens/frontend` run `npm test` and `npm run build`. From `paperlens/backend` run the offline checks below.

```sh
for suite in test_caption_index test_fast_chat test_model_upgrade test_raster_offline test_stream_contract
do
  .venv312/bin/python "$suite.py" || exit 1
done
```

For optional integration tests, start a separate test API from the backend directory with `PAPERLENS_STORAGE="$(mktemp -d)" .venv312/bin/python -m uvicorn app.main:app --port 8011`. Run `.venv312/bin/python test_long_paper.py` in another backend shell for a synthetic PDF. The script creates a temporary test account. The optional raster test takes a directory containing 1502.03167.pdf and 1511.06434.pdf. The published-paper test takes 1512.03385.pdf and 1706.03762.pdf. Supply these arXiv files separately. The Mac restart test deliberately stops a managed backend, so use it only while idle.

## Evaluate your own PDFs

With Ollama running, prepare a private `cases.json` outside the repository. Replace the sample file name, summary, question and answer with your own labels. Pages start at 1.

```json
{
  "papers": {"study.pdf": "The study compares two reading methods."},
  "cases": [
    {"question": "How many methods were compared?", "pages": [["study.pdf", 1]], "reference": "Two."},
    {"question": "What was the project budget?", "pages": [], "reference": ""}
  ]
}
```

From the backend directory run `.venv312/bin/python evaluate.py /path/to/pdfs /path/to/cases.json /path/to/output`. Open **Evaluation** and choose **Load results.json**. Output may include document text and model responses. Overlap scores alone cannot establish factual accuracy.
