import { useEffect, useId, useRef, type MouseEvent, type ReactNode } from 'react';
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

const FOCUSABLE_SELECTOR =
  'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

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
  const dialogRef = useRef<HTMLDivElement>(null);
  const footerRef = useRef<HTMLDivElement>(null);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  useEffect(() => {
    if (!isOpen) {
      return undefined;
    }

    const previouslyFocused =
      document.activeElement instanceof HTMLElement ? document.activeElement : null;

    // Move initial keyboard focus to the modal's primary footer button (or first focusable control)
    const initialTarget =
      footerRef.current?.querySelector<HTMLElement>(FOCUSABLE_SELECTOR) ??
      dialogRef.current?.querySelector<HTMLElement>(FOCUSABLE_SELECTOR) ??
      dialogRef.current;
    initialTarget?.focus();

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        onCloseRef.current();
        return;
      }

      if (event.key === 'Tab') {
        const dialogEl = dialogRef.current;
        if (!dialogEl) {
          return;
        }
        const focusables = Array.from(dialogEl.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR));
        const first = focusables[0];
        const last = focusables[focusables.length - 1];
        if (!first || !last) {
          event.preventDefault();
          dialogEl.focus();
          return;
        }

        const active = document.activeElement;
        if (event.shiftKey) {
          if (active === first || !dialogEl.contains(active)) {
            event.preventDefault();
            last.focus();
          }
        } else if (active === last || !dialogEl.contains(active)) {
          event.preventDefault();
          first.focus();
        }
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => {
      window.removeEventListener('keydown', handleKeyDown);
      if (previouslyFocused && document.contains(previouslyFocused)) {
        previouslyFocused.focus();
      }
    };
  }, [isOpen]);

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
        ref={dialogRef}
        key={variant === 'error' ? `error-box-${String(shakeKey)}` : variant}
        className={modalClassNames}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
      >
        <div className={styles.titlebar}>
          <div className={styles.traffic}>
            <button
              type="button"
              className={`${styles.dot ?? ''} ${styles.dotRed ?? ''}`}
              title={closeAriaLabel}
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

        <div ref={footerRef} className={styles.footer}>
          {footer}
        </div>
      </div>
    </div>
  );
}
