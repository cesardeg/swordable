import pt from './locales/pt.json';
import es from './locales/es.json';

const locales = { pt, es };
// We default to pt, but allow build-time overrides via Vite
const currentLocale = import.meta.env.VITE_APP_LOCALE || 'pt';

export function t(key) {
    return locales[currentLocale][key] || key;
}

export function applyTranslations() {
    document.querySelectorAll('[data-i18n]').forEach(el => {
        const key = el.getAttribute('data-i18n');
        el.innerHTML = t(key);
    });

    document.querySelectorAll('[data-i18n-title]').forEach(el => {
        const key = el.getAttribute('data-i18n-title');
        el.setAttribute('title', t(key));
    });

    // Replace document language and title
    document.documentElement.lang = currentLocale;
    document.title = t('app.title');
}
