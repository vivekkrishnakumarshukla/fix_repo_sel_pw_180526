# Content migration release notes

This release consolidates the previous timeout, peer-closed connection, remote protocol, and analyze-command fixes, then upgrades the migration engine from folder/file mapping to deterministic content migration.

## Key upgrades

- Main migration is deterministic by default and does not block on LLM network failures.
- Java `@FindBy` and `By.*` locators are migrated into Playwright `Locator` getters.
- Java public methods are migrated into async TypeScript methods.
- TestNG `@Test` methods are migrated into Playwright `test(...)` blocks.
- Common Selenium actions and TestNG assertions are translated.
- Unsupported Java statements are preserved as comments for semantic review while generated TypeScript remains syntactically safe.
- `content_mapping.csv` records Java method/locator/test symbols mapped to TypeScript symbols.
- Generated Playwright repo includes GitHub Copilot instructions, prompts, VS Code tasks, and diagnostics collection.

## Recommended flow

1. `spw analyze`
2. `spw migrate-main`
3. `spw migrate-tests --folder payment`
4. In generated Playwright repo: `npm install && npx playwright install`
5. `npm run compile:fix-context`
6. Use VS Code Copilot Chat with the generated prompt files to fix remaining compile/listing errors without deleting migrated code.
