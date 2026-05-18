from __future__ import annotations

from ..java_analyzer import JavaSummary
from ..models import Chunk

SYSTEM_PROMPT = """
You are an expert enterprise QA automation migration agent.
Your task is to convert Selenium Java Page Object Model code into Playwright TypeScript.
You must perform FULL-FILE conversion, not a skeleton conversion.

Hard rules:
1. Return only one valid, compilable TypeScript file. No markdown fences. No explanations.
2. Translate every Java locator, field, constructor, public/protected/private method, and test method that exists in the source file.
3. Preserve one-to-one traceability: keep the Java class intent, method names, locator names, and test names when TypeScript-safe.
4. Selenium WebDriver becomes Playwright Page.
5. Selenium WebElement/MobileElement becomes Playwright Locator.
6. @FindBy and By locators become readonly Locator getters or fields.
7. TestNG/JUnit tests become @playwright/test tests using test.describe/test/beforeEach/test.afterEach/test.
8. Reuse existing migrated page objects/helpers from RAG context before creating new utilities.
9. Do not invent business flows that are not in source code.
10. Do not emit TODO, FIXME, placeholder blocks, empty fake implementations, or throw new Error placeholders.
11. If a Java-specific statement cannot be safely migrated, keep the TypeScript file compilable and add a precise comment:
    // MIGRATION_REVIEW: original Java: <exact statement>
    Then continue translating the rest of the method.
12. Do not leave a whole method as a comment unless the method body is impossible to parse; still emit a compilable async method signature.
13. Prefer Playwright web-first assertions and Locator APIs.
14. Keep imports clean and TypeScript strict-mode compatible.
15. Use async/await for all browser interactions.
16. Use target framework aliases: @core, @pages, @apis, @ui_base when helpful.
""".strip()

SELENIUM_TO_PLAYWRIGHT_RULES = """
Common mappings:
- driver.get(url) -> await this.page.goto(url) in page objects, await page.goto(url) in tests
- driver.navigate().to(url) -> await page.goto(url)
- driver.findElement(By.id('x')) -> page.locator('#x') or this.page.locator('#x')
- driver.findElements(By.cssSelector('x')) -> page.locator('x')
- element.click() -> await locator.click()
- element.sendKeys(value) -> await locator.fill(String(value)) unless keyboard semantics are required
- element.clear() -> await locator.fill('')
- element.getText() -> await locator.textContent()
- element.getAttribute(name) -> await locator.getAttribute(name)
- element.isDisplayed() -> await locator.isVisible()
- element.isEnabled() -> await locator.isEnabled()
- Assert.assertEquals(actual, expected) -> expect(actual).toEqual(expected) or await expect(locator).toHaveText(expected)
- Assert.assertTrue(condition) -> expect(condition).toBeTruthy() or await expect(locator).toBeVisible()
- Assert.assertFalse(condition) -> expect(condition).toBeFalsy()
- WebDriverWait + ExpectedConditions.visibilityOf -> await expect(locator).toBeVisible()
- WebDriverWait + ExpectedConditions.elementToBeClickable -> await expect(locator).toBeEnabled()
- Actions -> Playwright locator/page mouse/keyboard APIs
- Select -> await locator.selectOption(...)
- JavascriptExecutor -> await page.evaluate(...)
- TestNG @BeforeMethod -> test.beforeEach
- TestNG @AfterMethod -> test.afterEach
- TestNG @BeforeClass -> test.beforeAll
- TestNG @AfterClass -> test.afterAll
- TestNG @Test -> test('methodName', async ({ page }) => ...)
- Allure annotations -> test.step and allure-playwright labels where reasonable
- RestAssured/API code -> use @core/api/ApiClient or Playwright request context
- JDBC/database utility code -> use @core/db/DbClient
""".strip()

OUTPUT_CONTRACT = """
Output contract:
- First line should be a normal TypeScript import or a short generated-file comment.
- No markdown fences.
- No TODO or FIXME text.
- No Java syntax outside comments.
- Every original Java method listed in the summary must have a TypeScript equivalent, even when its body contains MIGRATION_REVIEW comments.
- If source has locators, output all locators.
- If source is a page/helper, output an exported TypeScript class.
- If source is a test, output Playwright test.describe/test blocks.
""".strip()


def context_block(chunks: list[Chunk]) -> str:
    lines = []
    for c in chunks:
        lines.append(f"--- RAG CONTEXT: {c.path} [{c.kind}] symbols={','.join(c.symbols[:20])}\n{c.text}")
    return "\n\n".join(lines)


def build_conversion_prompt(
    source_path: str,
    target_path: str,
    source_code: str,
    java_summary: JavaSummary,
    chunks: list[Chunk],
    mode: str,
) -> str:
    return f"""
Migration mode: {mode}
Source file: {source_path}
Target file: {target_path}

Java summary:
- package: {java_summary.package}
- class: {java_summary.class_name}
- extends: {java_summary.extends}
- imports: {', '.join(java_summary.imports[:80])}
- fields: {', '.join(java_summary.fields[:120])}
- methods that must be migrated: {', '.join(java_summary.methods[:200])}
- annotations: {', '.join(java_summary.annotations[:120])}

{SELENIUM_TO_PLAYWRIGHT_RULES}

Target framework APIs available:
- BasePage in src/core/BasePage.ts with goto, click, fill, expectVisible, expectText, waitForNetworkIdle.
- fixtures in src/core/fixtures.ts exports test and expect.
- Config in src/core/config.ts reads environment variables.
- DbClient in src/core/db/DbClient.ts supports postgres, mysql, mssql, oracle.
- ApiClient in src/core/api/ApiClient.ts wraps Playwright APIRequestContext.

{OUTPUT_CONTRACT}

RAG context for one-to-one reuse and imports:
{context_block(chunks)}

Convert this exact Java source to TypeScript now. Migrate as much as possible. For doubtful statements, use MIGRATION_REVIEW comments only for those exact statements and continue.
--- SOURCE BEGIN ---
{source_code}
--- SOURCE END ---
""".strip()
