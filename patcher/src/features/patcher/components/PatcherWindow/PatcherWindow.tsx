import { usePatcherController } from '../../hooks/usePatcherController';
import { GamePathCombobox } from '../GamePathCombobox/GamePathCombobox';
import { HeroHeader } from '../HeroHeader/HeroHeader';
import { ErrorModal } from '../modals/ErrorModal';
import { ManualModal } from '../modals/ManualModal';
import { StatusModal } from '../modals/StatusModal';
import { PatchActions } from '../PatchActions/PatchActions';
import { CaucasusBackdrop } from './CaucasusBackdrop';
import { useI18n } from '@/shared/i18n/I18nContext';
import styles from './PatcherWindow.module.scss';

function normalizeDisplayVersion(raw?: string | null): string | null {
  const trimmed = raw?.trim() ?? '';
  if (!trimmed) {
    return null;
  }
  const stripped = trimmed.replace(/^[vV](?=\S)/, '');
  return stripped.length > 0 ? stripped : null;
}

const BUILD_APP_VERSION = normalizeDisplayVersion(import.meta.env.VITE_APP_VERSION);

export interface PatcherWindowProps {
  readonly pollIntervalMs?: number;
}

export function PatcherWindow({ pollIntervalMs }: PatcherWindowProps) {
  const { t } = useI18n();
  const controller = usePatcherController(pollIntervalMs !== undefined ? { pollIntervalMs } : {});
  const displayVersion = controller.targetVersion ?? BUILD_APP_VERSION;

  return (
    <>
      <main className={styles.window}>
        <CaucasusBackdrop />

        <button
          type="button"
          className={styles.helpBtn}
          title={t('ui.help_tooltip')}
          aria-label={t('ui.help_tooltip')}
          onClick={controller.openManualModal}
        >
          ?
        </button>

        <div className={styles.body}>
          <HeroHeader version={displayVersion} />

          <div className={styles.divider} role="separator" />

          <GamePathCombobox
            path={controller.path}
            installations={controller.detectedInstallations}
            activeIndex={controller.activeDetectedIndex}
            detectedStore={controller.activeDetectedStore}
            hasError={controller.validationStatus === 'invalid'}
            onPathChange={controller.setPathInput}
            onSelectInstallation={(idx) => {
              void controller.selectInstallation(idx);
            }}
            onBrowseClick={() => {
              void controller.browseFolder();
            }}
          />

          <PatchActions
            validationStatus={controller.validationStatus}
            targetVersion={displayVersion}
            isMutating={controller.isMutating}
            onInstall={() => {
              void controller.installPatch();
            }}
            onRemove={() => {
              void controller.removePatch();
            }}
          />
        </div>

        <footer className={styles.footer}>{t('app.footer')}</footer>
      </main>

      <StatusModal
        isOpen={controller.modal.kind === 'status'}
        messageKey={controller.modal.kind === 'status' ? controller.modal.messageKey : null}
        onClose={controller.closeModal}
      />

      <ManualModal isOpen={controller.modal.kind === 'manual'} onClose={controller.closeModal} />

      <ErrorModal
        isOpen={controller.modal.kind === 'error'}
        error={controller.modal.kind === 'error' ? controller.modal.error : null}
        shakeKey={controller.errorTriggerCount}
        onClose={controller.closeModal}
      />
    </>
  );
}
