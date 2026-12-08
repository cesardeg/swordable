import { useEffect, useId, type MouseEvent, type ReactNode } from 'react';
import styles from './ModalShell.module.scss';

export type ModalVariant = 'default' | 'error' | 'manual';

export interface ModalShellProps {
  readonly isOpen: boolean;
  readonly title: string;
  readonly variant?: ModalVariant;
  readonly shakeKey?: number;
  readonly closeAriaLabel?: string;
  readonly onClose: () => void;
  readonly footer: ReactNode;
  readonly children: ReactNode;
}

export function ModalShell({
  isOpen,
  title,
  variant = 'default',
  shakeKey = 0,
  closeAriaLabel = 'Close modal',
  onClose,
  footer,
  children,
}: ModalShellProps) {
  const titleId = useId();

  useEffect(() => {
    if (!isOpen) {
      return undefined;
    }

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        onClose();
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => {
      window.removeEventListener('keydown', handleKeyDown);
    };
  }, [isOpen, onClose]);

  if (!isOpen) {
    return null;
  }

  const handleOverlayClick = (event: MouseEvent<HTMLDivElement>) => {
    if (event.target === event.currentTarget) {
      onClose();
    }
  };

  const variantClass =
    variant === 'error'
      ? styles.errorVariant
      : variant === 'manual'
        ? styles.manualVariant
        : undefined;

  const titleClass =
    variant === 'error'
      ? styles.titleError
      : variant === 'manual'
        ? styles.titleManual
        : styles.titleDefault;

  const modalClassNames = [
    styles.modal,
    variantClass,
    variant === 'error' && shakeKey > 0 ? styles.shake : undefined,
  ]
    .filter(Boolean)
    .join(' ');

  return (
    <div
      className={`${styles.overlay ?? ''} ${styles.visible ?? ''}`}
      onClick={handleOverlayClick}
      data-testid={`modal-overlay-${variant}`}
    >
      <div
        key={variant === 'error' ? `error-box-${String(shakeKey)}` : variant}
        className={modalClassNames}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
      >
        <div className={styles.titlebar}>
          <div className={styles.traffic}>
            <button
              type="button"
              className={`${styles.dot ?? ''} ${styles.dotRed ?? ''}`}
              aria-label={closeAriaLabel}
              onClick={onClose}
            />
            <span className={`${styles.dot ?? ''} ${styles.dotYellow ?? ''}`} aria-hidden="true" />
            <span className={`${styles.dot ?? ''} ${styles.dotGreen ?? ''}`} aria-hidden="true" />
          </div>
          <span id={titleId} className={titleClass}>
            {title}
          </span>
        </div>

        {children}

        <div className={styles.footer}>{footer}</div>
      </div>
    </div>
  );
}
