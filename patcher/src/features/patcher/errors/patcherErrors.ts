import type { TranslationKey } from '@/shared/i18n/i18n';

export type PatcherErrorCode =
  | 'PERMISSION_DENIED'
  | 'INSTALL_FAILED'
  | 'REMOVE_FAILED'
  | 'VALIDATION_FAILED'
  | 'DIALOG_FAILED'
  | 'UNEXPECTED';

export type PatchMutationOperation = 'install' | 'remove';

export interface PatcherErrorOptions {
  readonly code: PatcherErrorCode;
  readonly titleKey: TranslationKey;
  readonly messageKey: TranslationKey;
  readonly detail?: string;
  readonly cause?: unknown;
}

export class PatcherError extends Error {
  public readonly code: PatcherErrorCode;
  public readonly titleKey: TranslationKey;
  public readonly messageKey: TranslationKey;
  public readonly detail: string;

  public constructor(options: PatcherErrorOptions) {
    const message =
      options.detail !== undefined && options.detail.length > 0 ? options.detail : options.code;
    super(message, options.cause !== undefined ? { cause: options.cause } : undefined);
    this.name = 'PatcherError';
    this.code = options.code;
    this.titleKey = options.titleKey;
    this.messageKey = options.messageKey;
    this.detail = options.detail ?? '';
    Object.setPrototypeOf(this, new.target.prototype);
  }
}

export function extractErrorDetail(rawError: unknown): string {
  if (rawError === null || rawError === undefined) {
    return '';
  }
  if (typeof rawError === 'string') {
    return rawError;
  }
  if (rawError instanceof Error) {
    return rawError.message;
  }
  if (typeof rawError === 'object' && 'message' in rawError) {
    const candidate = (rawError as { readonly message?: unknown }).message;
    if (typeof candidate === 'string') {
      return candidate;
    }
  }
  try {
    return JSON.stringify(rawError);
  } catch {
    return 'Unknown error';
  }
}

export function isPermissionDeniedError(rawError: unknown): boolean {
  const normalized = extractErrorDetail(rawError).toLowerCase();
  return (
    normalized.includes('permission denied') ||
    normalized.includes('access is denied') ||
    normalized.includes('os error 13')
  );
}

export function classifyPatchOperationError(
  operation: PatchMutationOperation,
  rawError: unknown,
): PatcherError {
  if (rawError instanceof PatcherError) {
    return rawError;
  }

  const detail = extractErrorDetail(rawError);

  if (isPermissionDeniedError(rawError)) {
    return new PatcherError({
      code: 'PERMISSION_DENIED',
      titleKey: 'error.permission_denied.title',
      messageKey: 'error.permission_denied.msg',
      detail,
      cause: rawError,
    });
  }

  if (operation === 'install') {
    return new PatcherError({
      code: 'INSTALL_FAILED',
      titleKey: 'error.install_failed.title',
      messageKey: 'error.install_failed.msg',
      detail,
      cause: rawError,
    });
  }

  return new PatcherError({
    code: 'REMOVE_FAILED',
    titleKey: 'error.remove_failed.title',
    messageKey: 'error.remove_failed.msg',
    detail,
    cause: rawError,
  });
}
