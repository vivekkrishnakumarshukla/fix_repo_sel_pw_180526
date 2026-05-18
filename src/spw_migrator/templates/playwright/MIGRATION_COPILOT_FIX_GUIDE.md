# Copilot repair workflow

The migrator generates compilable best-effort Playwright TypeScript using deterministic rules plus optional DeepSeek/OpenAI enhancement. For enterprise projects with thousands of Java statements, use Copilot inside VS Code for final repository-local repair.

## Steps

1. Install dependencies:

```bash
npm install
npx playwright install
```

2. Collect compiler and Playwright diagnostics:

```bash
npm run compile:fix-context
```

3. Open VS Code Copilot Chat and attach:

- `reports/typecheck.log`
- `reports/playwright-list.log`
- `.github/copilot-instructions.md`
- `.github/prompts/fix-migration-errors.prompt.md`
- any specific failing file

4. Ask Copilot to fix all compile errors without deleting migrated methods/tests.

5. Re-run:

```bash
npm run typecheck
npx playwright test --list
```
