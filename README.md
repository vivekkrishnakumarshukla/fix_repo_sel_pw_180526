# Selenium Java POM → Playwright TypeScript RAG Migrator

This version is **LLM-first**. It is built for your expectation that `migrate-main` should try to convert the complete Java source content into working Playwright TypeScript, not only create folder/file skeletons.

The tool keeps the previous stability fixes, but changes the migration strategy:

1. Analyze the Selenium Java project structure.
2. Build a local RAG index over Java source, test source, resources, and `pom.xml`.
3. Create a Playwright TypeScript target framework.
4. For every Java file, send a full-file migration prompt to DeepSeek/OpenAI.
5. If the LLM succeeds, write the generated TypeScript.
6. If the LLM times out, connection closes, returns invalid output, or API key is missing, generate a compilable deterministic TypeScript translation and add `MIGRATION_REVIEW` comments for doubtful Java statements.
7. Generate one-to-one file and content mapping reports.
8. Generate Copilot-ready instructions/prompts so GitHub Copilot in VS Code can repair TypeScript compilation issues using the migration context.

No generated fallback method uses `TODO` or placeholder `throw new Error(...)` blocks.

## Project shape supported

```text
rac_pad_ui
  src/main/java/com/rentacenter/racpad/apis
  src/main/java/com/rentacenter/racpad/pages
  src/main/java/com/rentacenter/racpad/ui_base
  src/main/resources
  src/test/java/com/rentacenter/racpad/tests/<domain-folder>
  src/test/resources
  pom.xml
```

## Install with a fresh venv

### Windows PowerShell

```powershell
Remove-Item -Recurse -Force .\venv -ErrorAction SilentlyContinue
python -m venv venv
.\venv\Scripts\activate
pip install -r requirements.txt
pip install -e .
spw doctor --verbose
```

### Linux / Git Bash / macOS

```bash
rm -rf venv
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
pip install -e .
spw doctor --verbose
```

## Configure DeepSeek or OpenAI

Copy `.env.example` to `.env`.

DeepSeek-first configuration:

```env
LLM_PROVIDER=deepseek
DEEPSEEK_API_KEY=your_deepseek_key
DEEPSEEK_MODEL=deepseek-chat
DEEPSEEK_BASE_URL=https://api.deepseek.com

LLM_MODE=all
LLM_MAIN_MODE=all
LLM_TEST_MODE=all
LLM_TIMEOUT_SECONDS=120
LLM_HARD_TIMEOUT_SECONDS=180
LLM_MAX_RETRIES=0
LLM_MAX_TOKENS=12000
MAX_SOURCE_CHARS=120000
MAX_CONTEXT_CHARS=24000
LLM_FAILURE_CIRCUIT_BREAKER=0
MAX_LLM_FILES_PER_RUN=0
```

OpenAI configuration:

```env
LLM_PROVIDER=openai
OPENAI_API_KEY=your_openai_key
OPENAI_MODEL=gpt-4.1-mini
```

## Analyze Selenium project

```bash
spw analyze \
  --selenium-root /path/to/rac_pad_ui \
  --workspace /path/to/migration-workspace
```

Reports:

```text
migration-workspace/reports/structure_report.json
migration-workspace/reports/file_mapping.csv
migration-workspace/reports/migration_summary.md
```

## LLM-first migrate main project

This migrates `src/main/java` and `src/main/resources` first.

```bash
spw migrate-main \
  --selenium-root /path/to/rac_pad_ui \
  --target-root /path/to/rac_pad_ui_playwright_ts \
  --workspace /path/to/migration-workspace
```

`migrate-main` now defaults to `LLM_MAIN_MODE=all`, so it attempts LLM conversion for every Java file under:

```text
src/main/java/com/rentacenter/racpad/apis    -> src/apis
src/main/java/com/rentacenter/racpad/pages   -> src/pages
src/main/java/com/rentacenter/racpad/ui_base -> src/ui_base
```

To temporarily force deterministic translation only:

```bash
spw migrate-main ... --llm-main-mode off
```

## Migrate selected test folder with LLM

Example for Selenium folder:

```text
src/test/java/com/rentacenter/racpad/tests/payment
```

Run:

```bash
spw migrate-tests \
  --selenium-root /path/to/rac_pad_ui \
  --target-root /path/to/rac_pad_ui_playwright_ts \
  --workspace /path/to/migration-workspace \
  --folder payment
```

The target is:

```text
tests/payment/*.spec.ts
```

To migrate all test folders:

```bash
spw migrate-tests \
  --selenium-root /path/to/rac_pad_ui \
  --target-root /path/to/rac_pad_ui_playwright_ts \
  --workspace /path/to/migration-workspace \
  --folder ALL
```

## End-to-end command

```bash
spw migrate \
  --selenium-root /path/to/rac_pad_ui \
  --target-root /path/to/rac_pad_ui_playwright_ts \
  --workspace /path/to/migration-workspace \
  --folder payment
```

## Verify mapped files

```bash
spw verify \
  --target-root /path/to/rac_pad_ui_playwright_ts \
  --workspace /path/to/migration-workspace
```

## Reports generated

```text
migration-workspace/reports/file_mapping.csv
migration-workspace/reports/content_mapping.csv
migration-workspace/reports/migration_summary.md
migration-workspace/logs/migration.log
migration-workspace/events.jsonl
```

## GitHub Copilot repair workflow

The generated Playwright project includes:

```text
.github/copilot-instructions.md
.github/prompts/fix-migration-errors.prompt.md
.vscode/tasks.json
scripts/collect-diagnostics.mjs
MIGRATION_COPILOT_FIX_GUIDE.md
```

After migration:

```bash
cd /path/to/rac_pad_ui_playwright_ts
npm install
npx playwright install
npm run compile:fix-context
```

Then open VS Code Copilot Chat and attach:

```text
reports/typecheck.log
reports/playwright-list.log
.github/copilot-instructions.md
.github/prompts/fix-migration-errors.prompt.md
```

Ask Copilot:

```text
Fix all migrated Playwright TypeScript compile/listing errors while preserving one-to-one Selenium Java mapping.
```

## Handling huge Java files

If a Java file is very large and the provider rejects or times out, increase:

```env
MAX_SOURCE_CHARS=200000
MAX_CONTEXT_CHARS=50000
LLM_TIMEOUT_SECONDS=240
LLM_HARD_TIMEOUT_SECONDS=300
LLM_MAX_TOKENS=20000
```

The console prints heartbeat messages every `LLM_HEARTBEAT_SECONDS`, so VS Code will show that migration is still progressing.
