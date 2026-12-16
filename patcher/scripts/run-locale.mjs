#!/usr/bin/env node

/**
 * Cross-platform dynamic locale runner for `patcher/` npm scripts.
 *
 * Usage:
 *   npm run copy -- <locale>
 *   npm run dev:app -- <locale>
 *   npm run build:app -- <locale>
 *   npm run build-desktop -- <locale>
 *   npm run cli -- <locale> <cli-command...>
 *   npm run cli -- <cli-command...>           (reuses existing bundle in src-tauri/assets)
 *
 * Also accepts `LOCALE` or `VITE_APP_LOCALE` environment variables (defaulting to `es`).
 */

import { spawnSync } from 'node:child_process';
import { cpSync, existsSync, mkdirSync, readdirSync } from 'node:fs';
import { homedir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const SCRIPT_DIR = dirname(fileURLToPath(import.meta.url));
const PATCHER_DIR = resolve(SCRIPT_DIR, '..');
const REPO_ROOT = resolve(PATCHER_DIR, '..');
const TAURI_DIR = join(PATCHER_DIR, 'src-tauri');
const DEFAULT_LOCALE = 'es';

const CLI_SUBCOMMANDS = new Set([
  'detect',
  'status',
  'install',
  'remove',
  'uninstall',
  'help',
  'version',
  '-h',
  '--help',
  '-V',
  '--version',
]);

function resolvePythonBinary() {
  for (const candidate of process.platform === 'win32'
    ? ['python', 'python3']
    : ['python3', 'python']) {
    const probe = spawnSync(candidate, ['--version'], { stdio: 'ignore' });
    if (probe.status === 0) {
      return candidate;
    }
  }
  console.error('Error: Python 3 executable not found on PATH.');
  process.exit(1);
}

function resolveCargoBinary() {
  const probe = spawnSync('cargo', ['--version'], { stdio: 'ignore' });
  if (probe.status === 0) {
    return 'cargo';
  }
  const homeCargo = join(homedir(), '.cargo', 'bin', process.platform === 'win32' ? 'cargo.exe' : 'cargo');
  if (existsSync(homeCargo)) {
    return homeCargo;
  }
  console.error('Error: Rust `cargo` executable not found on PATH or in ~/.cargo/bin.');
  process.exit(1);
}

function resolveTauriBinary() {
  const binName = process.platform === 'win32' ? 'tauri.cmd' : 'tauri';
  const localBin = join(PATCHER_DIR, 'node_modules', '.bin', binName);
  return existsSync(localBin) ? localBin : 'tauri';
}

function run(command, args, { cwd = PATCHER_DIR, env = process.env } = {}) {
  const useShell = process.platform === 'win32' && command.toLowerCase().endsWith('.cmd');
  const result = spawnSync(command, args, {
    cwd,
    env,
    stdio: 'inherit',
    shell: useShell,
  });

  if (result.error) {
    console.error(`Error running ${command}: ${result.error.message}`);
    process.exit(1);
  }
  if (result.status !== 0) {
    process.exit(result.status ?? 1);
  }
}

function resolveLocaleArg(rest) {
  const first = rest[0];
  if (first && !first.startsWith('-')) {
    return { locale: first.trim().toLowerCase(), trailing: rest.slice(1) };
  }
  const envLocale = (process.env.LOCALE || process.env.VITE_APP_LOCALE || DEFAULT_LOCALE)
    .trim()
    .toLowerCase();
  return { locale: envLocale, trailing: rest };
}

function optionalTauriConfigArgs(locale) {
  const relConfig = join('src-tauri', `tauri.${locale}.conf.json`);
  if (existsSync(join(PATCHER_DIR, relConfig))) {
    return ['--config', relConfig];
  }
  console.log(
    `[run-locale] No ${relConfig} found; using default tauri.conf.json (UI will use '${locale}' or fall back to English).`,
  );
  return [];
}

function buildPatchBundle(locale) {
  const python = resolvePythonBinary();
  run(python, ['-m', 'tools', 'patch-bundle', '-l', locale, '--copy-to', 'patcher/src-tauri/assets'], {
    cwd: REPO_ROOT,
  });
}

function main() {
  const [action, ...rest] = process.argv.slice(2);

  switch (action) {
    case 'copy': {
      const { locale } = resolveLocaleArg(rest);
      buildPatchBundle(locale);
      break;
    }

    case 'build-desktop': {
      const { locale, trailing } = resolveLocaleArg(rest);
      const python = resolvePythonBinary();
      run(python, ['-m', 'tools', 'desktop', 'sworcery.dat', '-l', locale, ...trailing], {
        cwd: REPO_ROOT,
      });
      break;
    }

    case 'dev': {
      const { locale, trailing } = resolveLocaleArg(rest);
      buildPatchBundle(locale);
      const configArgs = optionalTauriConfigArgs(locale);
      run(resolveTauriBinary(), ['dev', ...configArgs, ...trailing], {
        cwd: PATCHER_DIR,
        env: { ...process.env, VITE_APP_LOCALE: locale },
      });
      break;
    }

    case 'build': {
      const { locale, trailing } = resolveLocaleArg(rest);
      buildPatchBundle(locale);
      const configArgs = optionalTauriConfigArgs(locale);
      run(resolveTauriBinary(), ['build', ...configArgs, ...trailing], {
        cwd: PATCHER_DIR,
        env: { ...process.env, VITE_APP_LOCALE: locale },
      });

      const bundleSrc = join(TAURI_DIR, 'target', 'release', 'bundle');
      const bundleDest = join(REPO_ROOT, 'build', 'patcher', locale);
      if (existsSync(bundleSrc)) {
        mkdirSync(bundleDest, { recursive: true });
        for (const entry of readdirSync(bundleSrc)) {
          cpSync(join(bundleSrc, entry), join(bundleDest, entry), { recursive: true, force: true });
        }
        console.log(`[run-locale] Copied release bundles to ${bundleDest}`);
      }
      break;
    }

    case 'cli': {
      let cliArgs = rest;
      const first = rest[0];
      if (first && !CLI_SUBCOMMANDS.has(first) && !first.startsWith('-')) {
        const locale = first.trim().toLowerCase();
        buildPatchBundle(locale);
        cliArgs = rest.slice(1);
      } else if (process.env.LOCALE && process.env.LOCALE.trim().length > 0) {
        buildPatchBundle(process.env.LOCALE.trim().toLowerCase());
      }

      run(resolveCargoBinary(), ['run', '--manifest-path', 'src-tauri/Cargo.toml', '--', ...cliArgs], {
        cwd: PATCHER_DIR,
      });
      break;
    }

    default: {
      console.error(
        `Usage: node scripts/run-locale.mjs <copy|dev|build|build-desktop|cli> [locale] [args...]`,
      );
      process.exit(2);
    }
  }
}

main();
