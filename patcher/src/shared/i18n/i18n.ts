import es from '@/locales/es.json';
import pt from '@/locales/pt.json';

export type SupportedLocale = 'es' | 'pt';
export type TranslationDictionary = typeof pt;
export type TranslationKey = keyof TranslationDictionary;

// Compile-time check ensuring es.json and pt.json always have identical keys
type AssertTrue<T extends true> = T;
export type LocaleKeyParityCheck = AssertTrue<
  [Exclude<keyof typeof pt, keyof typeof es>, Exclude<keyof typeof es, keyof typeof pt>] extends [
    never,
    never,
  ]
    ? true
    : false
>;

const DICTIONARIES: Readonly<Record<SupportedLocale, Readonly<Record<TranslationKey, string>>>> = {
  es,
  pt,
};

export function resolveLocale(rawLocale?: string): SupportedLocale {
  return rawLocale?.trim().toLowerCase() === 'es' ? 'es' : 'pt';
}

export function translate(locale: SupportedLocale, key: TranslationKey): string {
  return DICTIONARIES[locale][key];
}

export function createTranslator(locale: SupportedLocale): (key: TranslationKey) => string {
  return (key: TranslationKey) => translate(locale, key);
}
