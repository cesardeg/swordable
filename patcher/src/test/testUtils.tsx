import { render, type RenderOptions, type RenderResult } from '@testing-library/react';
import type { ReactElement } from 'react';
import { createMockPatcherGateway } from './mocks/createMockPatcherGateway';
import { AppProviders } from '@/app/providers/AppProviders';
import type { PatcherGateway } from '@/features/patcher';
import { ErrorBoundary } from '@/shared/components/ErrorBoundary/ErrorBoundary';
import type { SupportedLocale } from '@/shared/i18n/i18n';

export interface RenderWithProvidersOptions extends Omit<RenderOptions, 'wrapper'> {
  readonly gateway?: PatcherGateway;
  readonly locale?: SupportedLocale;
}

export interface RenderWithProvidersResult extends RenderResult {
  readonly gateway: PatcherGateway;
}

export function renderWithProviders(
  ui: ReactElement,
  options: RenderWithProvidersOptions = {},
): RenderWithProvidersResult {
  const { gateway = createMockPatcherGateway(), locale = 'es', ...renderOptions } = options;

  const result = render(
    <ErrorBoundary>
      <AppProviders gateway={gateway} locale={locale}>
        {ui}
      </AppProviders>
    </ErrorBoundary>,
    renderOptions,
  );

  return {
    ...result,
    gateway,
  };
}
