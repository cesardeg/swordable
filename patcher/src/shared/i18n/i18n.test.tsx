import { render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { I18nProvider, useI18n } from './I18nContext';
import { FALLBACK_LOCALE, resolveLocale, translate } from './i18n';

function LocaleProbe() {
  const { locale, t } = useI18n();
  return (
    <div>
      <span data-testid="locale">{locale}</span>
      <span data-testid="subtitle">{t('app.subtitle')}</span>
    </div>
  );
}

describe('i18n module', () => {
  it('resolves supported locales and falls back to English (en) for unknown or missing codes', () => {
    expect(FALLBACK_LOCALE).toBe('en');
    expect(resolveLocale('es')).toBe('es');
    expect(resolveLocale('  ES ')).toBe('es');
    expect(resolveLocale('pt')).toBe('pt');
    expect(resolveLocale('en')).toBe('en');
    expect(resolveLocale('fr')).toBe('en');
    expect(resolveLocale('xx')).toBe('en');
    expect(resolveLocale(undefined)).toBe('en');
  });

  it('translates keys accurately for English, Spanish, and Portuguese', () => {
    expect(translate('en', 'patcher.install')).toBe('Install translation');
    expect(translate('en', 'app.subtitle')).toBe('Community Translation');
    expect(translate('es', 'patcher.install')).toBe('Instalar traducción');
    expect(translate('pt', 'patcher.install')).toBe('Instalar tradução');
  });

  it('provides translations via I18nProvider and syncs document lang and title', () => {
    render(
      <I18nProvider locale="es">
        <LocaleProbe />
      </I18nProvider>,
    );

    expect(screen.getByTestId('locale')).toHaveTextContent('es');
    expect(screen.getByTestId('subtitle')).toHaveTextContent('Traducción · Español');
    expect(document.documentElement.lang).toBe('es');
    expect(document.title).toBe('Sworcery — Traducción al español');
  });

  it('throws a descriptive error if useI18n is called outside I18nProvider', () => {
    const consoleErrorSpy = vi.spyOn(console, 'error').mockImplementation(() => undefined);
    expect(() => render(<LocaleProbe />)).toThrow('useI18n must be used within an I18nProvider');
    consoleErrorSpy.mockRestore();
  });
});
