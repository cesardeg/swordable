import {
  useEffect,
  useId,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type ChangeEvent,
  type KeyboardEvent,
  type MouseEvent,
} from 'react';
import type { DetectedInstallation } from '../../types/patcher.types';
import { formatPathForDisplay } from '../../utils/pathUtils';
import { useI18n } from '@/shared/i18n/I18nContext';
import styles from './GamePathCombobox.module.scss';

export interface GamePathComboboxProps {
  readonly path: string;
  readonly installations: readonly DetectedInstallation[];
  readonly activeIndex: number;
  readonly detectedStore: string | null;
  readonly hasError: boolean;
  readonly onPathChange: (nextPath: string) => void;
  readonly onSelectInstallation: (index: number) => void;
  readonly onBrowseClick: () => void;
}

// Monospace character cell estimate for 'Share Tech Mono' at 11px + 0.04em tracking
const APPROX_CHAR_WIDTH_PX = 7.2;
const INPUT_HORIZONTAL_PADDING_PX = 24;
const DEFAULT_MAX_DISPLAY_CHARS = 45;
const MIN_DISPLAY_CHARS = 22;
const OPTION_PATH_MAX_CHARS = 46;

export function GamePathCombobox({
  path,
  installations,
  activeIndex,
  detectedStore,
  hasError,
  onPathChange,
  onSelectInstallation,
  onBrowseClick,
}: GamePathComboboxProps) {
  const { t } = useI18n();
  const inputId = useId();
  const listboxId = useId();

  const anchorRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const pendingSelectAllRef = useRef<boolean>(false);
  const selectTimerRef = useRef<number | null>(null);

  const clearPendingSelectTimer = () => {
    if (selectTimerRef.current !== null) {
      window.clearTimeout(selectTimerRef.current);
      selectTimerRef.current = null;
    }
  };

  const [isFocused, setIsFocused] = useState<boolean>(false);
  const [isOpen, setIsOpen] = useState<boolean>(false);
  const [highlightedIndex, setHighlightedIndex] = useState<number>(-1);
  const [maxDisplayChars, setMaxDisplayChars] = useState<number>(DEFAULT_MAX_DISPLAY_CHARS);

  const hasOptions = installations.length > 0;
  const isDetected = activeIndex >= 0 && activeIndex < installations.length;

  // Measure input width dynamically so collapsed folders fit completely without scrolling
  useEffect(() => {
    const inputEl = inputRef.current;
    if (!inputEl) {
      return undefined;
    }

    const updateCharCapacity = () => {
      const width = inputEl.clientWidth;
      if (width > 0) {
        const innerWidth = Math.max(0, width - INPUT_HORIZONTAL_PADDING_PX);
        const computedChars = Math.max(
          MIN_DISPLAY_CHARS,
          Math.floor(innerWidth / APPROX_CHAR_WIDTH_PX),
        );
        setMaxDisplayChars(computedChars);
      }
    };

    updateCharCapacity();

    if (typeof ResizeObserver === 'undefined') {
      return undefined;
    }

    const observer = new ResizeObserver(() => {
      updateCharCapacity();
    });
    observer.observe(inputEl);

    return () => {
      observer.disconnect();
    };
  }, [hasOptions]);

  // Close dropdown popover when clicking outside the combobox anchor
  useEffect(() => {
    if (!isOpen) {
      return undefined;
    }

    const handleDocumentMouseDown = (event: globalThis.MouseEvent) => {
      const target = event.target;
      if (target instanceof Node && anchorRef.current && !anchorRef.current.contains(target)) {
        setIsOpen(false);
      }
    };

    document.addEventListener('mousedown', handleDocumentMouseDown);
    return () => {
      document.removeEventListener('mousedown', handleDocumentMouseDown);
    };
  }, [isOpen]);

  useEffect(() => {
    return () => {
      clearPendingSelectTimer();
    };
  }, []);

  // Once focused, React renders the full unformatted path; select all text so user can delete/replace fast
  useLayoutEffect(() => {
    if (isFocused && pendingSelectAllRef.current) {
      pendingSelectAllRef.current = false;
      const el = inputRef.current;
      if (el) {
        el.select();
        clearPendingSelectTimer();
        // Re-assert selection after browser mouseup caret placement without scrolling to end
        selectTimerRef.current = window.setTimeout(() => {
          selectTimerRef.current = null;
          if (document.activeElement === el) {
            el.select();
          }
        }, 0);
      }
    }
  }, [isFocused, path]);

  const formattedDisplayPath = useMemo(
    () => formatPathForDisplay(path, maxDisplayChars),
    [maxDisplayChars, path],
  );

  const displayedValue = isFocused ? path : formattedDisplayPath;

  const getOptionId = (index: number): string => `${listboxId}-opt-${String(index)}`;

  const commitOptionSelection = (index: number) => {
    setIsOpen(false);
    setHighlightedIndex(index);
    setIsFocused(false);
    pendingSelectAllRef.current = false;
    onSelectInstallation(index);
    if (inputRef.current && document.activeElement === inputRef.current) {
      inputRef.current.blur();
    }
  };

  const handleFocus = () => {
    pendingSelectAllRef.current = true;
    setIsFocused(true);
  };

  const handleBlur = () => {
    clearPendingSelectTimer();
    pendingSelectAllRef.current = false;
    setIsFocused(false);
    setIsOpen(false);
    if (inputRef.current) {
      inputRef.current.scrollLeft = 0;
    }
  };

  const handleInputChange = (event: ChangeEvent<HTMLInputElement>) => {
    clearPendingSelectTimer();
    onPathChange(event.target.value);
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (!hasOptions) {
      return;
    }

    if (event.key === 'ArrowDown') {
      event.preventDefault();
      if (!isOpen) {
        setIsOpen(true);
        setHighlightedIndex(isDetected ? activeIndex : 0);
      } else {
        setHighlightedIndex((prev) => (prev + 1) % installations.length);
      }
      return;
    }

    if (event.key === 'ArrowUp') {
      event.preventDefault();
      if (!isOpen) {
        setIsOpen(true);
        setHighlightedIndex(isDetected ? activeIndex : installations.length - 1);
      } else {
        setHighlightedIndex((prev) => (prev <= 0 ? installations.length - 1 : prev - 1));
      }
      return;
    }

    if (event.key === 'Enter' && isOpen && highlightedIndex >= 0) {
      event.preventDefault();
      commitOptionSelection(highlightedIndex);
      return;
    }

    if (event.key === 'Escape' && isOpen) {
      event.preventDefault();
      event.stopPropagation();
      setIsOpen(false);
    }
  };

  const handleToggleDropdownMouseDown = (event: MouseEvent<HTMLButtonElement>) => {
    // Prevent stealing focus from input or triggering premature blur
    event.preventDefault();
    setIsOpen((prev) => {
      const next = !prev;
      if (next) {
        setHighlightedIndex(isDetected ? activeIndex : 0);
      }
      return next;
    });
  };

  const surfaceClasses = [
    styles.comboboxSurface,
    hasError ? styles.error : isDetected ? styles.isDetected : undefined,
  ]
    .filter(Boolean)
    .join(' ');

  return (
    <div className={styles.wrapper}>
      <div className={styles.fieldHeader} data-testid="combobox-field-header">
        <label htmlFor={inputId} className={styles.fieldLabel}>
          {t('patcher.detected_folder')}
        </label>
        {detectedStore ? (
          <span className={styles.detectedBadge} data-testid="detected-store-badge">
            {`● ${detectedStore}`}
          </span>
        ) : null}
      </div>

      <div className={styles.controlRow}>
        <div ref={anchorRef} className={styles.comboboxAnchor}>
          <div className={surfaceClasses} data-testid="folder-field-row">
            <input
              ref={inputRef}
              id={inputId}
              type="text"
              role="combobox"
              className={styles.comboboxInput}
              value={displayedValue}
              placeholder={t('patcher.placeholder')}
              spellCheck={false}
              autoComplete="off"
              aria-expanded={hasOptions ? isOpen : false}
              aria-haspopup={hasOptions ? 'listbox' : undefined}
              aria-controls={hasOptions && isOpen ? listboxId : undefined}
              aria-activedescendant={
                hasOptions && isOpen && highlightedIndex >= 0
                  ? getOptionId(highlightedIndex)
                  : undefined
              }
              aria-autocomplete="none"
              aria-invalid={hasError}
              onChange={handleInputChange}
              onFocus={handleFocus}
              onBlur={handleBlur}
              onKeyDown={handleKeyDown}
            />

            {hasOptions ? (
              <button
                type="button"
                tabIndex={-1}
                className={styles.chevronBtn}
                title={`${t('patcher.detected_installations')} (${String(installations.length)})`}
                aria-label={t('patcher.detected_installations')}
                onMouseDown={handleToggleDropdownMouseDown}
              >
                <span
                  className={[styles.chevronIcon, isOpen ? styles.chevronOpen : undefined]
                    .filter(Boolean)
                    .join(' ')}
                  aria-hidden="true"
                >
                  ▾
                </span>
              </button>
            ) : null}
          </div>

          {hasOptions && isOpen ? (
            <ul
              id={listboxId}
              role="listbox"
              aria-label={t('patcher.detected_installations')}
              className={styles.listbox}
            >
              {installations.map((inst, idx) => {
                const isSelected = idx === activeIndex;
                const isHighlighted = idx === highlightedIndex;
                const optionClasses = [
                  styles.option,
                  isSelected ? styles.optionSelected : undefined,
                  !isSelected && isHighlighted ? styles.optionHighlighted : undefined,
                ]
                  .filter(Boolean)
                  .join(' ');

                return (
                  <li
                    key={inst.canonical_path || inst.path}
                    id={getOptionId(idx)}
                    role="option"
                    aria-selected={isSelected}
                    className={optionClasses}
                    onMouseEnter={() => {
                      setHighlightedIndex(idx);
                    }}
                    onMouseDown={(event) => {
                      event.preventDefault();
                      commitOptionSelection(idx);
                    }}
                  >
                    <div className={styles.optionHeader}>
                      <span className={styles.optionStore}>
                        {`${isSelected ? '●' : '○'} ${inst.store}`}
                      </span>
                      {isSelected ? (
                        <span className={styles.optionSelectedTag}>
                          {t('patcher.detected_tag')}
                        </span>
                      ) : null}
                    </div>
                    <span className={styles.optionPath}>
                      {formatPathForDisplay(inst.path, OPTION_PATH_MAX_CHARS)}
                    </span>
                  </li>
                );
              })}
            </ul>
          ) : null}
        </div>

        <button
          type="button"
          className={styles.browseBtn}
          title={t('ui.browse_tooltip')}
          aria-label={t('ui.browse_tooltip')}
          onClick={onBrowseClick}
        >
          <svg
            width="16"
            height="16"
            viewBox="0 0 16 16"
            fill="currentColor"
            xmlns="http://www.w3.org/2000/svg"
            aria-hidden="true"
          >
            <path d="M2 3a1 1 0 0 1 1-1h3.586l1 1H13a1 1 0 0 1 1 1v8a1 1 0 0 1-1 1H3a1 1 0 0 1-1-1V3z" />
          </svg>
        </button>
      </div>
    </div>
  );
}
