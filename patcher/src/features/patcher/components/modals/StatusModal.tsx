import type { StatusMessageKey } from '../../types/patcher.types';
import { FormattedText } from '@/shared/components/FormattedText/FormattedText';
import { ModalShell } from '@/shared/components/ModalShell/ModalShell';
import { useI18n } from '@/shared/i18n/I18nContext';
import styles from './StatusModal.module.scss';

export interface StatusModalProps {
  readonly isOpen: boolean;
  readonly messageKey: StatusMessageKey | null;
  readonly onClose: () => void;
}

export function StatusModal({ isOpen, messageKey, onClose }: StatusModalProps) {
  const { t } = useI18n();

  return (
    <ModalShell
      isOpen={isOpen && messageKey !== null}
      title={t('modal.status')}
      variant="default"
      closeAriaLabel={t('modal.close')}
      onClose={onClose}
      footer={
        <button type="button" className={styles.okButton} onClick={onClose}>
          {t('modal.btn_ok')}
        </button>
      }
    >
      <div className={styles.body}>
        <div className={styles.checkmark} aria-hidden="true">
          ✔
        </div>
        <div className={styles.message}>
          {messageKey ? <FormattedText text={t(messageKey)} /> : null}
        </div>
      </div>
    </ModalShell>
  );
}
