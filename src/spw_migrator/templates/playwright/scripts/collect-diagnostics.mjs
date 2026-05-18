import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';

fs.mkdirSync('reports', { recursive: true });

function run(name, command, args, logFile) {
  console.log(`[diagnostics] running ${name}: ${command} ${args.join(' ')}`);
  const result = spawnSync(command, args, { shell: process.platform === 'win32', encoding: 'utf-8' });
  const output = [
    `$ ${command} ${args.join(' ')}`,
    `exitCode=${result.status}`,
    '',
    result.stdout || '',
    result.stderr || ''
  ].join('\n');
  fs.writeFileSync(path.join('reports', logFile), output, 'utf-8');
  console.log(`[diagnostics] wrote reports/${logFile}`);
  return result.status ?? 1;
}

const tscExit = run('TypeScript typecheck', 'npx', ['tsc', '-p', 'tsconfig.json', '--noEmit'], 'typecheck.log');
const listExit = run('Playwright test list', 'npx', ['playwright', 'test', '--list'], 'playwright-list.log');

const prompt = `Open GitHub Copilot Chat in VS Code and attach these files:
- reports/typecheck.log
- reports/playwright-list.log
- .github/copilot-instructions.md
- .github/prompts/fix-migration-errors.prompt.md

Ask Copilot: "Fix all migrated Playwright TypeScript compile/listing errors while preserving one-to-one Selenium Java mapping."
`;
fs.writeFileSync(path.join('reports', 'COPILOT_REPAIR_CONTEXT.md'), prompt, 'utf-8');
console.log('[diagnostics] wrote reports/COPILOT_REPAIR_CONTEXT.md');
process.exit(tscExit === 0 && listExit === 0 ? 0 : 1);
