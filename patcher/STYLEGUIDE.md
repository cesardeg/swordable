# Frontend Architecture & Style Guide — Sworcery Patcher

This document defines the architectural standards, coding conventions, error-handling model, SCSS guidelines, and testing strategy for the **React 19 + TypeScript + Vite** frontend of **Sworcery Patcher**.

---

## 1. Folder Architecture & Dependency Separation

The project follows a **feature-based architecture with Dependency Inversion** (inspired by Clean / Hexagonal Architecture):

```text
src/
├── app/                  # Composition Root: mounts ErrorBoundary, global Providers, and root view
│   ├── App.tsx
│   └── providers/
│       └── AppProviders.tsx
├── features/             # Self-contained business domain slices
│   └── patcher/
│       ├── components/   # Feature-specific UI components + co-located *.module.scss
│       ├── context/      # Dependency injection port (PatcherGatewayContext)
│       ├── errors/       # Domain error hierarchy & classifiers (PatcherError)
│       ├── hooks/        # Use-case & state orchestration (usePatcherController)
│       ├── types/        # Domain contracts & interfaces (PatcherGateway, state unions)
│       ├── utils/        # Pure domain helpers (path normalization & smart formatting)
│       └── index.ts      # Feature public barrel API
├── services/             # External infrastructure adapters (Tauri IPC, native dialogs)
│   └── tauri/
│       └── tauriPatcherGateway.ts
├── shared/               # Reusable cross-cutting primitives with zero domain or Tauri coupling
│   ├── components/       # ErrorBoundary, ModalShell, FormattedText
│   └── i18n/             # Compile-time type-safe localization engine
├── locales/              # Raw JSON dictionaries (es.json, pt.json)
├── styles/               # Global design tokens (_tokens.scss), mixins (_mixins.scss), and reset (global.scss)
└── test/                 # Shared test harness (setup.ts, renderWithProviders, gateway mocks)
```

### Layer Boundary Rules (Automatically Enforced by ESLint)

1. **`shared/`** must never import from `features/`, `services/`, or `app/`.
2. **`features/`** may only import from its own slice and `shared/`. It must **never** import `@tauri-apps/*`, `services/`, or `app/`.
3. **`services/tauri/`** is the **only** layer permitted to import `@tauri-apps/api` and `@tauri-apps/plugin-dialog`, implementing the `PatcherGateway` port.
4. **`app/`** acts as the _Composition Root_, wiring `tauriPatcherGateway` into `PatcherGatewayProvider`, `I18nProvider`, and `ErrorBoundary`.

---

## 2. TypeScript Conventions

- **Strict mode required**: `strict`, `noUncheckedIndexedAccess`, `exactOptionalPropertyTypes`, and `noImplicitOverride` are enabled in `tsconfig.app.json`.
- **No `any`**: Use concrete types, generics, or `unknown` with explicit _type narrowing_.
- **Immutability by default**: Mark interface properties and props `readonly`, and prefer `readonly T[]` for collections.
- **Model state with discriminated unions**: Avoid contradictory boolean flags (`isError && isSuccess`). Represent mutually exclusive states via a literal discriminant (e.g., `PatchValidationStatus`, `PatcherModalState`).
- **Explicit type imports**: Always use `import type { Foo }` or `import { type Foo }` (`@typescript-eslint/consistent-type-imports`).

---

## 3. React Components & Hooks

- **Separation of concerns**:
  - **Controller hooks (`usePatcherController`)**: Own side effects, async synchronization, race-condition guards (`AbortController` + `syncSeqRef`), and `PatcherGateway` calls.
  - **Presentational components**: Receive explicit data and callbacks via `props`, keeping them declarative, predictable, and easy to test.
- **XSS safety**: Never use `dangerouslySetInnerHTML`. For localized strings containing line breaks (`<br>` or `\n`), use `<FormattedText />`.
- **Accessibility (a11y)**:
  - Every icon-only button must include both `aria-label` and `title`.
  - Form inputs must be associated with `<label htmlFor={id}>` via `useId()` and expose `aria-invalid` when validation fails.
  - Modals must use `ModalShell` (`role="dialog"`, `aria-modal="true"`, `aria-labelledby`, and `Escape` / backdrop dismissal).
- **Naming**:
  - Components and `.tsx` files: `PascalCase` (`GamePathCombobox.tsx`).
  - Hooks: `camelCase` with `use` prefix (`usePatcherController.ts`).
  - Utilities, services, and types: `camelCase` (`pathUtils.ts`, `patcher.types.ts`).

---

## 4. Two-Tier Error Handling

1. **Expected operational errors (`PatcherError` + `ErrorModal`)**:
   - IPC or filesystem failures (permission denied in `/Applications` or `Program Files`, locked file, missing `.bak` backup).
   - Caught in the controller layer, normalized via `classifyPatchOperationError()` into typed codes (`PERMISSION_DENIED`, `INSTALL_FAILED`, `REMOVE_FAILED`) with localized message keys and optional technical detail, and displayed in `<ErrorModal />`.
2. **Unexpected render errors (`ErrorBoundary`)**:
   - Uncaught exceptions during React rendering/lifecycle are intercepted by the top-level `<ErrorBoundary />` in `<App />`, preventing blank screens and providing immediate UI recovery (`Reload UI`).

---

## 5. Styling with SCSS & CSS Modules

- **Scoping**: Every styled component owns a co-located `ComponentName.module.scss` file.
- **Class naming**: Use **`camelCase`** class selectors (`.fieldHeader`, `.detectedBadge`), enforced by Stylelint and exported by Vite (`localsConvention: 'camelCaseOnly'`).
- **Tokens & Mixins**:
  - Import explicitly with `@use '@/styles/tokens' as tokens;` and `@use '@/styles/mixins' as mixins;` (never use deprecated `@import`).
  - Use CSS custom properties (`var(--accent)`) for runtime theme colors and Sass tokens (`tokens.$radius-md`, `tokens.$z-modal`) or `@include mixins.*` for structural and typographic composition.

---

## 6. Internationalization (`i18n`)

- Dictionaries live in `src/locales/en.json` (default fallback), `src/locales/es.json`, and `src/locales/pt.json`.
- `src/shared/i18n/i18n.ts` derives `TranslationKey` directly from `en.json`, falls back to English whenever `VITE_APP_LOCALE` is unset or has no dedicated UI file, and verifies **at compile time** that all dictionaries share the exact same key set. If a key is missing in any locale, `npm run typecheck` fails immediately.

---

## 7. Testing Strategy (Vitest + Testing Library)

Tests are co-located alongside the modules they verify (`*.test.ts` / `*.test.tsx`):

1. **Pure unit tests**: Deterministic domain logic (`pathUtils.test.ts`, `patcherErrors.test.ts`, `i18n.test.tsx`).
2. **Infrastructure adapter tests**: Verify the Tauri IPC contract by mocking Tauri modules exclusively inside the adapter test (`tauriPatcherGateway.test.ts`).
3. **Component & use-case integration tests**: Full rendering via `renderWithProviders(<PatcherWindow />, { gateway: createMockPatcherGateway(...) })` with realistic `@testing-library/user-event` interactions (`PatcherWindow.test.tsx`, `ErrorBoundary.test.tsx`).

---

## 8. Quality Verification Commands

Before opening a PR or committing changes, run:

```bash
npm run check
```

This runs all quality gates sequentially:

1. `npm run format:check` (Prettier)
2. `npm run lint` (ESLint 9 + Stylelint SCSS)
3. `npm run typecheck` (Strict TypeScript)
4. `npm run test` (Vitest)
