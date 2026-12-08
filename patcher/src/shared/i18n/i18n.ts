import en from '@/locales/en.json';
import es from '@/locales/es.json';
import pt from '@/locales/pt.json';

export type SupportedLocale = 'en' | 'es' | 'pt';
export type TranslationDictionary = typeof en;
export type TranslationKey = keyof TranslationDictionary;

export const FALLBACK_LOCALE: SupportedLocale = 'en';

// Compile-time check ensuring en.json, es.json, and pt.json always share identical keys
type AssertTrue<T extends true> = T;
type KeyDiff<A, B> = Exclude<keyof A, keyof B> | Exclude<keyof B, keyof A>;
export type LocaleKeyParityCheck = AssertTrue<
  [KeyDiff<typeof en, typeof es>, KeyDiff<typeof en, typeof pt>] extends [never, never]
    ? true
    : false
>;

const DICTIONARIES: Readonly<Record<SupportedLocale, Readonly<Record<TranslationKey, string>>>> = {
  en,
  es,
  pt,
};

function isSupportedLocale(value: string): value is SupportedLocale {
  return Object.prototype.hasOwnProperty.call(DICTIONARIES, value);
}

/**
 * Resolves a build-time locale code to a supported UI language, falling back to English (`en`)
 * whenever a target patch locale does not ship a dedicated UI dictionary.
 */
export function resolveLocale(rawLocale?: string): SupportedLocale {
  const normalized = rawLocale?.trim().toLowerCase() ?? '';
  return isSupportedLocale(normalized) ? normalized : FALLBACK_LOCALE;
}

export function translate(locale: SupportedLocale, key: TranslationKey): string {
  return DICTIONARIES[locale][key];
}

export function createTranslator(locale: SupportedLocale): (key: TranslationKey) => string {
  return (key: TranslationKey) => translate(locale, key);
}
