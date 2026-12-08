# Guía de Estilo y Arquitectura Frontend — Sworcery Patcher

Este documento define los estándares de arquitectura, convenciones de código, manejo de errores, estilos SCSS y pruebas del frontend en **React 19 + TypeScript + Vite** para **Sworcery Patcher**.

---

## 1. Arquitectura de Carpetas y Separación de Dependencias

El proyecto sigue una arquitectura modular **orientada a features con Inversión de Dependencias** (inspirada en Clean Architecture / Hexagonal Architecture):

```text
src/
├── app/                  # Composition Root: monta ErrorBoundary, Providers globales y vista raíz
│   ├── App.tsx
│   └── providers/
│       └── AppProviders.tsx
├── features/             # Módulos de dominio de negocio autocontenidos
│   └── patcher/
│       ├── components/   # Componentes UI específicos del feature + sus *.module.scss
│       ├── context/      # Puerto de inyección de dependencias (PatcherGatewayContext)
│       ├── errors/       # Jerarquía y clasificadores de errores de dominio (PatcherError)
│       ├── hooks/        # Casos de uso y orquestación de estado (usePatcherController)
│       ├── types/        # Contratos e interfaces del dominio (PatcherGateway, uniones de estado)
│       ├── utils/        # Funciones puras del dominio (normalización y truncado de rutas)
│       └── index.ts      # API pública (barrel) del feature
├── services/             # Adaptadores de infraestructura externa (Tauri IPC, diálogos nativos)
│   └── tauri/
│       └── tauriPatcherGateway.ts
├── shared/               # Primitivas reutilizables sin acoplamiento al dominio ni a Tauri
│   ├── components/       # ErrorBoundary, ModalShell, FormattedText
│   └── i18n/             # Motor de traducciones tipado en tiempo de compilación
├── locales/              # Diccionarios JSON (es.json, pt.json)
├── styles/               # Tokens globales (_tokens.scss), mixins (_mixins.scss) y reset (global.scss)
└── test/                 # Utilidades de testing (setup.ts, renderWithProviders, mocks)
```

### Reglas de dependencia entre capas (validadas automáticamente por ESLint)

1. **`shared/`** no puede importar desde `features/`, `services/` ni `app/`.
2. **`features/`** solo puede importar desde su propio ámbito y desde `shared/`. **Nunca** importa `@tauri-apps/*`, `services/` ni `app/`.
3. **`services/tauri/`** es la **única** capa autorizada para importar `@tauri-apps/api` y `@tauri-apps/plugin-dialog`, implementando el contrato `PatcherGateway`.
4. **`app/`** actúa como _Composition Root_: conecta `tauriPatcherGateway` con `PatcherGatewayProvider`, `I18nProvider` y `ErrorBoundary`.

---

## 2. Convenciones de TypeScript

- **Tipado estricto obligatorio**: `strict`, `noUncheckedIndexedAccess`, `exactOptionalPropertyTypes` y `noImplicitOverride` están activos en `tsconfig.app.json`.
- **Prohibido `any`**: Usa tipos concretos, genéricos o `unknown` con _type narrowing_.
- **Inmutabilidad por defecto**: Declara propiedades de interfaces/props con `readonly` y colecciones con `readonly T[]`.
- **Modelado de estados con uniones discriminadas**: Evita banderas booleanas contradictorias (`isError && isSuccess`). Modela estados mutuamente excluyentes mediante un discriminante literal (ej. `PatchValidationStatus`, `PatcherModalState`).
- **Imports de tipo explícitos**: Usa `import type { Foo }` o `import { type Foo }` (regla `@typescript-eslint/consistent-type-imports`).

---

## 3. Componentes React y Hooks

- **Separación de responsabilidades**:
  - **Hooks controladores (`usePatcherController`)**: Concentran efectos secundarios, sincronización asíncrona, control de condiciones de carrera (`syncSeqRef`) y llamadas a `PatcherGateway`.
  - **Componentes visuales**: Reciben datos y callbacks explícitos por `props`, manteniéndose declarativos, predecibles y fáciles de probar.
- **Seguridad XSS**: Está prohibido usar `dangerouslySetInnerHTML`. Para cadenas traducidas con saltos de línea (`<br>` o `\n`), utiliza `<FormattedText />`.
- **Accesibilidad (a11y)**:
  - Todo botón con solo icono debe incluir `aria-label` y `title`.
  - Los campos de formulario deben asociarse con `<label htmlFor={id}>` usando `useId()` y exponer `aria-invalid` cuando haya error de validación.
  - Los modales deben usar `ModalShell` (`role="dialog"`, `aria-modal="true"`, `aria-labelledby` y cierre con tecla `Escape`).
- **Nomenclatura**:
  - Componentes y archivos `.tsx`: `PascalCase` (`GamePathCombobox.tsx`).
  - Hooks: `camelCase` con prefijo `use` (`usePatcherController.ts`).
  - Utilidades, servicios y tipos: `camelCase` (`pathUtils.ts`, `patcher.types.ts`).

---

## 4. Manejo de Errores en Dos Niveles

1. **Errores operacionales esperados (`PatcherError` + `ErrorModal`)**:
   - Fallos de IPC o sistema de archivos (permisos denegados en `/Applications` o `Program Files`, archivo bloqueado, respaldo `.bak` inexistente).
   - Se capturan en la capa de controlador, se normalizan mediante `classifyPatchOperationError()` hacia códigos tipados (`PERMISSION_DENIED`, `INSTALL_FAILED`, `REMOVE_FAILED`) con claves de traducción seguras y detalle técnico opcional, y se presentan en `<ErrorModal />`.
2. **Errores inesperados de renderizado (`ErrorBoundary`)**:
   - Excepciones no controladas durante el ciclo de vida de React son interceptadas por `<ErrorBoundary />` en la raíz de `<App />`, evitando pantallas en blanco y ofreciendo recuperación inmediata (`Reload UI`).

---

## 5. Estilos con SCSS y CSS Modules

- **Aislamiento**: Cada componente con estilos propios tiene un archivo `NombreComponente.module.scss` co-localizado.
- **Convención de clases**: Usa **`camelCase`** en los selectores de clase (`.fieldRow`, `.detectedBadge`), validado por Stylelint y exportado por Vite (`localsConvention: 'camelCaseOnly'`).
- **Tokens y Mixins**:
  - Importa explícitamente con `@use '@/styles/tokens' as tokens;` y `@use '@/styles/mixins' as mixins;` (evita `@import` deprecado en Dart Sass).
  - Usa variables CSS (`var(--accent)`) para colores de tema en tiempo de ejecución y tokens Sass (`tokens.$radius-md`, `tokens.$z-modal`) o `@include mixins.*` para composición estructural y tipográfica.

---

## 6. Internacionalización (`i18n`)

- Los diccionarios viven en `src/locales/es.json` y `src/locales/pt.json`.
- `src/shared/i18n/i18n.ts` deriva el tipo `TranslationKey` directamente del JSON y verifica en **tiempo de compilación** que ambos idiomas tengan exactamente las mismas claves. Si falta una clave en cualquiera de los dos archivos, `npm run typecheck` fallará inmediatamente.

---

## 7. Estrategia de Pruebas (Vitest + Testing Library)

Las pruebas se co-localizan junto al archivo que verifican (`*.test.ts` / `*.test.tsx`):

1. **Unitarias puras**: Funciones deterministas (`pathUtils.test.ts`, `patcherErrors.test.ts`, `i18n.test.ts`).
2. **Adaptadores de infraestructura**: Verificación del contrato IPC Tauri mockeando únicamente en el test del adaptador (`tauriPatcherGateway.test.ts`).
3. **Integración de componentes y casos de uso**: Renderizado completo con `renderWithProviders(<PatcherWindow />, { gateway: createMockPatcherGateway(...) })` e interacción realista con `@testing-library/user-event` (`PatcherWindow.test.tsx`, `ErrorBoundary.test.tsx`).

---

## 8. Comandos de Verificación

Antes de abrir un PR o hacer commit, ejecuta:

```bash
npm run check
```

Este comando valida secuencialmente:

1. `npm run format:check` (Prettier)
2. `npm run lint` (ESLint 9 + Stylelint SCSS)
3. `npm run typecheck` (TypeScript estricto)
4. `npm run test` (Vitest)
