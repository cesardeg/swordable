import js from '@eslint/js';
import eslintConfigPrettier from 'eslint-config-prettier';
import reactHooks from 'eslint-plugin-react-hooks';
import reactRefresh from 'eslint-plugin-react-refresh';
import globals from 'globals';
import tseslint from 'typescript-eslint';

export default tseslint.config(
  {
    ignores: ['dist/**', 'coverage/**', 'node_modules/**', 'src-tauri/**'],
  },
  {
    files: ['**/*.{ts,tsx}'],
    extends: [
      js.configs.recommended,
      ...tseslint.configs.strictTypeChecked,
      ...tseslint.configs.stylisticTypeChecked,
    ],
    languageOptions: {
      ecmaVersion: 2022,
      globals: {
        ...globals.browser,
      },
      parserOptions: {
        projectService: true,
        tsconfigRootDir: import.meta.dirname,
      },
    },
    plugins: {
      'react-hooks': reactHooks,
      'react-refresh': reactRefresh,
    },
    rules: {
      ...reactHooks.configs.recommended.rules,
      'react-refresh/only-export-components': [
        'warn',
        { allowConstantExport: true, allowExportNames: ['useI18n', 'usePatcherGateway'] },
      ],
      '@typescript-eslint/consistent-type-imports': [
        'error',
        { prefer: 'type-imports', fixStyle: 'inline-type-imports' },
      ],
      '@typescript-eslint/no-explicit-any': 'error',
      '@typescript-eslint/no-floating-promises': 'error',
      '@typescript-eslint/no-misused-promises': [
        'error',
        { checksVoidReturn: { attributes: false } },
      ],
      '@typescript-eslint/restrict-template-expressions': [
        'error',
        { allowNumber: true, allowBoolean: true },
      ],
      'no-restricted-imports': [
        'error',
        {
          patterns: [
            {
              group: ['@tauri-apps/*'],
              message:
                'No importes @tauri-apps/* directamente en UI o dominio. Usa PatcherGateway (src/services/tauri/tauriPatcherGateway.ts).',
            },
          ],
        },
      ],
    },
  },
  // Layer boundary: src/services/tauri/** is the ONLY place allowed to import @tauri-apps/*
  {
    files: ['src/services/tauri/**/*.{ts,tsx}'],
    rules: {
      'no-restricted-imports': 'off',
    },
  },
  // Layer boundary: src/shared/** must remain completely independent of features, services, and app
  {
    files: ['src/shared/**/*.{ts,tsx}'],
    rules: {
      'no-restricted-imports': [
        'error',
        {
          patterns: [
            {
              group: ['@tauri-apps/*'],
              message: 'src/shared no puede depender de @tauri-apps/*.',
            },
            {
              group: [
                '@/features/*',
                '@/features/**',
                '@/services/*',
                '@/services/**',
                '@/app/*',
                '@/app/**',
              ],
              message: 'src/shared no puede importar desde features, services ni app.',
            },
          ],
        },
      ],
    },
  },
  // Layer boundary: src/features/** cannot import concrete services or app composition root
  {
    files: ['src/features/**/*.{ts,tsx}'],
    rules: {
      'no-restricted-imports': [
        'error',
        {
          patterns: [
            {
              group: ['@tauri-apps/*'],
              message: 'Usa PatcherGateway en lugar de importar @tauri-apps/* directamente.',
            },
            {
              group: ['@/services/*', '@/services/**', '@/app/*', '@/app/**'],
              message:
                'src/features debe depender de interfaces propias (PatcherGateway) y src/shared, nunca de services o app.',
            },
          ],
        },
      ],
    },
  },
  // Relax test-specific ergonomic rules in unit/integration tests
  {
    files: ['src/**/*.test.{ts,tsx}', 'src/test/**/*.{ts,tsx}'],
    rules: {
      'react-refresh/only-export-components': 'off',
      '@typescript-eslint/unbound-method': 'off',
    },
  },
  eslintConfigPrettier,
);
