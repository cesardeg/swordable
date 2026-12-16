import { FormattedText } from '@/shared/components/FormattedText/FormattedText';
import { ModalShell } from '@/shared/components/ModalShell/ModalShell';
import { useI18n } from '@/shared/i18n/I18nContext';
import type { TranslationKey } from '@/shared/i18n/i18n';
import styles from './ManualModal.module.scss';

export interface ManualModalProps {
  readonly isOpen: boolean;
  readonly onClose: () => void;
}

interface ManualStepDefinition {
  readonly number: string;
  readonly titleKey: TranslationKey;
  readonly descKey: TranslationKey;
}

const MANUAL_STEPS: readonly ManualStepDefinition[] = [
  { number: '01', titleKey: 'manual.step1.title', descKey: 'manual.step1.desc' },
  { number: '02', titleKey: 'manual.step2.title', descKey: 'manual.step2.desc' },
  { number: '03', titleKey: 'manual.step3.title', descKey: 'manual.step3.desc' },
  { number: '04', titleKey: 'manual.step4.title', descKey: 'manual.step4.desc' },
  { number: '05', titleKey: 'manual.step5.title', descKey: 'manual.step5.desc' },
  { number: '06', titleKey: 'manual.step6.title', descKey: 'manual.step6.desc' },
];

export function ManualModal({ isOpen, onClose }: ManualModalProps) {
  const { t } = useI18n();

  return (
    <ModalShell
      isOpen={isOpen}
      title={t('manual.title')}
      variant="manual"
      closeAriaLabel={t('modal.close')}
      onClose={onClose}
      footer={
        <button type="button" className={styles.understoodButton} onClick={onClose}>
          {t('modal.btn_understood')}
        </button>
      }
    >
      <div className={styles.body}>
        <div className={styles.steps}>
          {MANUAL_STEPS.map((step) => (
            <div key={step.number} className={styles.step}>
              <span className={styles.stepNum}>{step.number}</span>
              <div className={styles.stepContent}>
                <span className={styles.stepTitle}>{t(step.titleKey)}</span>
                <span className={styles.stepDesc}>
                  <FormattedText text={t(step.descKey)} />
                </span>
              </div>
            </div>
          ))}
        </div>
      </div>
    </ModalShell>
  );
}
