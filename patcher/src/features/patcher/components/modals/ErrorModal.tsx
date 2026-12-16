import type { PatcherError } from '../../errors/patcherErrors';
import { FormattedText } from '@/shared/components/FormattedText/FormattedText';
import { ModalShell } from '@/shared/components/ModalShell/ModalShell';
import { useI18n } from '@/shared/i18n/I18nContext';
import styles from './ErrorModal.module.scss';

export interface ErrorModalProps {
  readonly isOpen: boolean;
  readonly error: PatcherError | null;
  readonly shakeKey: number;
  readonly onClose: () => void;
}

export function ErrorModal({ isOpen, error, shakeKey, onClose }: ErrorModalProps) {
  const { t } = useI18n();

  return (
    <ModalShell
      isOpen={isOpen && error !== null}
      title={t('modal.error')}
      variant="error"
      shakeKey={shakeKey}
      closeAriaLabel={t('modal.close')}
      onClose={onClose}
      footer={
        <button type="button" className={styles.okButton} onClick={onClose}>
          {t('modal.btn_ok')}
        </button>
      }
    >
      {error ? (
        <div className={styles.body}>
          <div className={styles.icon} aria-hidden="true">
            ✖
          </div>
          <div className={styles.content}>
            <span className={styles.title}>{t(error.titleKey)}</span>
            <span className={styles.message}>
              <FormattedText text={t(error.messageKey)} />
            </span>
            {error.detail.length > 0 ? (
              <span className={styles.detail} data-testid="error-detail">
                {error.detail}
              </span>
            ) : null}
          </div>
        </div>
      ) : null}
    </ModalShell>
  );
}
