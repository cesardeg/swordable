import { createContext, useContext, useEffect, useMemo, type ReactNode } from 'react';
import { createTranslator, resolveLocale, type SupportedLocale, type TranslationKey } from './i18n';

export interface I18nContextValue {
  readonly locale: SupportedLocale;
  readonly t: (key: TranslationKey) => string;
}

const I18nContext = createContext<I18nContextValue | null>(null);

export interface I18nProviderProps {
  readonly locale?: SupportedLocale;
  readonly children: ReactNode;
}

export function I18nProvider({ locale: localeOverride, children }: I18nProviderProps) {
  const locale = localeOverride ?? resolveLocale(import.meta.env.VITE_APP_LOCALE);

  const value = useMemo<I18nContextValue>(
    () => ({
      locale,
      t: createTranslator(locale),
    }),
    [locale],
  );

  useEffect(() => {
    document.documentElement.lang = value.locale;
    document.title = value.t('app.title');
  }, [value]);

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

export function useI18n(): I18nContextValue {
  const context = useContext(I18nContext);
  if (!context) {
    throw new Error('useI18n must be used within an I18nProvider');
  }
  return context;
}
