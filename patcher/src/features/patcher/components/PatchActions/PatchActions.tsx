import type { PatchValidationStatus } from '../../types/patcher.types';
import { useI18n } from '@/shared/i18n/I18nContext';
import styles from './PatchActions.module.scss';

export interface PatchActionsProps {
  readonly validationStatus: PatchValidationStatus;
  readonly targetVersion?: string | null;
  readonly isMutating: boolean;
  readonly onInstall: () => void;
  readonly onRemove: () => void;
}

export function PatchActions({
  validationStatus,
  targetVersion,
  isMutating,
  onInstall,
  onRemove,
}: PatchActionsProps) {
  const { t } = useI18n();

  if (validationStatus === 'loading') {
    return null;
  }

  if (validationStatus === 'update_available') {
    const updateLabel = targetVersion
      ? t('patcher.update_to_version').replace('{version}', targetVersion)
      : t('patcher.update');
    return (
      <div className={styles.btnGroup}>
        <button
          type="button"
          className={`${styles.btn ?? ''} ${styles.primary ?? ''}`}
          disabled={isMutating}
          onClick={onInstall}
        >
          {updateLabel}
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

  if (validationStatus === 'installed') {
    return (
      <div className={styles.btnGroup}>
        <button
          type="button"
          className={`${styles.btn ?? ''} ${styles.reinstall ?? ''}`}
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
