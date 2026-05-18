# Fix migrated Playwright TypeScript compile errors

You are GitHub Copilot working inside a Selenium Java to Playwright TypeScript migrated repo.

Please inspect:
- `reports/typecheck.log`
- `reports/playwright-list.log`
- `migration-workspace/reports/file_mapping.csv` if available
- `migration-workspace/reports/content_mapping.csv` if available
- the files named in TypeScript errors

Fix all TypeScript and Playwright compile/listing errors while preserving one-to-one mapping from Selenium Java.

Hard rules:
1. Do not delete migrated tests or methods to hide errors.
2. Do not add Selenium, WebDriver, TestNG, or JUnit dependencies.
3. Reuse existing page-object locators/methods before creating new ones.
4. Keep method names stable unless TypeScript syntax requires a small rename.
5. No placeholder placeholders. Use a compilable fallback plus `Migration note:` comment only when behavior is uncertain.
6. After changes, run `npm run typecheck` and `npx playwright test --list`.

Preferred fixes:
- Wrong imports: use path aliases `@core/*`, `@pages/*`, `@apis/*`, `@ui_base/*`.
- Locator compile issues: use `this.page.locator(...)` or class getter returning `Locator`.
- Test fixture issues: import `{ test, expect }` from `@core/fixtures`.
- Java leftover syntax: convert to async Playwright calls or comment the exact Java line as a migration note.
