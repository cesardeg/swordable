import { render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { I18nProvider, useI18n } from './I18nContext';
import { resolveLocale, translate } from './i18n';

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
  it('resolves supported locales and defaults unknown values to pt', () => {
    expect(resolveLocale('es')).toBe('es');
    expect(resolveLocale('  ES ')).toBe('es');
    expect(resolveLocale('pt')).toBe('pt');
    expect(resolveLocale('en')).toBe('pt');
    expect(resolveLocale(undefined)).toBe('pt');
  });

  it('translates keys accurately for Spanish and Portuguese', () => {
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
