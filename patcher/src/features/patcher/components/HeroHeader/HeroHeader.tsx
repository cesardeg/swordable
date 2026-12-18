import { useI18n } from '@/shared/i18n/I18nContext';
import styles from './HeroHeader.module.scss';

export interface HeroHeaderProps {
  readonly version?: string | null;
}

export function HeroHeader({ version }: HeroHeaderProps) {
  const { t } = useI18n();
  const subtitle = version ? `${t('app.subtitle')} · v${version}` : t('app.subtitle');

  return (
    <header className={styles.hero}>
      <svg
        className={styles.moonPixel}
        viewBox="0 0 16 16"
        xmlns="http://www.w3.org/2000/svg"
        aria-hidden="true"
      >
        <rect x="6" y="1" width="4" height="1" fill="#cbdfe6" />
        <rect x="4" y="2" width="4" height="1" fill="#ddf0f7" />
        <rect x="3" y="3" width="3" height="1" fill="#ddf0f7" />
        <rect x="2" y="4" width="3" height="2" fill="#ddf0f7" />
        <rect x="1" y="6" width="3" height="4" fill="#ddf0f7" />
        <rect x="2" y="10" width="3" height="2" fill="#ddf0f7" />
        <rect x="3" y="12" width="3" height="1" fill="#ddf0f7" />
        <rect x="4" y="13" width="5" height="1" fill="#ddf0f7" />
        <rect x="6" y="14" width="5" height="1" fill="#bdd1d8" />
        <rect x="9" y="13" width="3" height="1" fill="#cbdfe6" />
        <rect x="11" y="12" width="2" height="1" fill="#bdd1d8" />
      </svg>

      <div className={styles.titles}>
        <h1 className={styles.gameTitle}>{t('app.hero_title')}</h1>
        <p className={styles.gameSubtitle}>{subtitle}</p>
      </div>
    </header>
  );
}
