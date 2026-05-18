# Release notes: LLM-first full migration

This release changes the default behavior requested by the user:

- `migrate-main` now defaults to `LLM_MAIN_MODE=all`.
- `migrate-tests` now defaults to `LLM_TEST_MODE=all`.
- Every Java file gets an LLM full-file conversion attempt when DeepSeek/OpenAI credentials are configured.
- Deterministic translation is only used when the LLM is unavailable, times out, returns invalid non-TypeScript output, or the user explicitly sets `--llm-main-mode off` / `--llm-test-mode off`.
- Generated fallback code uses `MIGRATION_REVIEW` comments instead of TODO blocks or placeholder errors.
- Prompt rules require all Java methods, locators, fields, and tests to be represented in the TypeScript output.
- Existing timeout, peer-closed connection, RemoteProtocolError, analyze, and doctor fixes are retained.
