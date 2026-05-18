# GitHub Copilot instructions for Selenium Java to Playwright TypeScript migration

This repository is a migrated Playwright TypeScript automation framework. Follow these rules for every fix:

1. Preserve one-to-one mapping with the original Selenium Java source. Do not rename migrated classes, methods, tests, or folders unless required to fix a TypeScript compile error.
2. Prefer Playwright web-first APIs: `locator`, `getByRole`, `getByText`, `expect(locator).toBeVisible()`, `expect(locator).toHaveText()`.
3. Do not reintroduce Selenium/WebDriver/TestNG/JUnit dependencies.
4. Do not create duplicate locators. Reuse existing page-object locators and methods.
5. Keep migrated page classes under `src/pages`, APIs under `src/apis`, base utilities under `src/ui_base` or `src/core`, and tests under `tests/<original-folder>`.
6. When fixing compile errors, make the smallest safe change and preserve Java trace comments.
7. Avoid placeholder placeholders. If behavior is uncertain, keep the generated TypeScript compilable and add a concise `Migration note:` comment.
8. Run `npm run typecheck` and `npx playwright test --list` after fixes.
