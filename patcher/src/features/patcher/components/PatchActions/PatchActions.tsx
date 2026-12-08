import type { PatchValidationStatus } from '../../types/patcher.types';
import { useI18n } from '@/shared/i18n/I18nContext';
import styles from './PatchActions.module.scss';

export interface PatchActionsProps {
  readonly validationStatus: PatchValidationStatus;
  readonly isMutating: boolean;
  readonly onInstall: () => void;
  readonly onRemove: () => void;
}

export function PatchActions({
  validationStatus,
  isMutating,
  onInstall,
  onRemove,
}: PatchActionsProps) {
  const { t } = useI18n();

  if (validationStatus === 'loading') {
    return null;
  }

  if (validationStatus === 'installed') {
    return (
      <div className={styles.btnGroup}>
        <button
          type="button"
          className={`${styles.btn ?? ''} ${styles.primary ?? ''}`}
          disabled={isMutating}
          onClick={onInstall}
        >
          {t('patcher.reinstall')}
        </button>
        <button
          type="button"
          className={`${styles.btn ?? ''} ${styles.secondary ?? ''}`}
          disabled={isMutating}
          onClick={onRemove}
        >
          {t('patcher.remove')}
        </button>
      </div>
    );
  }

  if (validationStatus === 'ready_to_install') {
    return (
      <div className={styles.btnGroup}>
        <button
          type="button"
          className={`${styles.btn ?? ''} ${styles.primary ?? ''}`}
          disabled={isMutating}
          onClick={onInstall}
        >
          {t('patcher.install')}
        </button>
      </div>
    );
  }

  return (
    <div className={styles.btnGroup}>
      <button type="button" className={`${styles.btn ?? ''} ${styles.primary ?? ''}`} disabled>
        {t('patcher.not_found')}
      </button>
    </div>
  );
}
