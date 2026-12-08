import type { ReactNode } from 'react';
import { PatcherGatewayProvider } from '@/features/patcher/context/PatcherGatewayContext';
import type { PatcherGateway } from '@/features/patcher/types/patcher.types';
import { tauriPatcherGateway } from '@/services/tauri/tauriPatcherGateway';
import { I18nProvider } from '@/shared/i18n/I18nContext';
import type { SupportedLocale } from '@/shared/i18n/i18n';

export interface AppProvidersProps {
  readonly gateway?: PatcherGateway;
  readonly locale?: SupportedLocale;
  readonly children: ReactNode;
}

export function AppProviders({
  gateway = tauriPatcherGateway,
  locale,
  children,
}: AppProvidersProps) {
  return (
    <I18nProvider {...(locale !== undefined ? { locale } : {})}>
      <PatcherGatewayProvider gateway={gateway}>{children}</PatcherGatewayProvider>
    </I18nProvider>
  );
}
