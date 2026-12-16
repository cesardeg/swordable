import type { TranslationKey } from '@/shared/i18n/i18n';

export type PatcherErrorCode = 'PERMISSION_DENIED' | 'INSTALL_FAILED' | 'REMOVE_FAILED';

export type BackendErrorCode =
  | 'PERMISSION_DENIED'
  | 'INVALID_GAME_PATH'
  | 'BACKUP_NOT_FOUND'
  | 'BUNDLE_MISSING'
  | 'ARCHIVE_CORRUPT'
  | 'IO_ERROR';

export interface StructuredBackendError {
  readonly code: BackendErrorCode;
  readonly message: string;
}

const KNOWN_BACKEND_ERROR_CODES: ReadonlySet<string> = new Set<BackendErrorCode>([
  'PERMISSION_DENIED',
  'INVALID_GAME_PATH',
  'BACKUP_NOT_FOUND',
  'BUNDLE_MISSING',
  'ARCHIVE_CORRUPT',
  'IO_ERROR',
]);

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

export function extractBackendErrorCode(rawError: unknown): BackendErrorCode | null {
  if (typeof rawError === 'object' && rawError !== null && 'code' in rawError) {
    const candidate = (rawError as { readonly code?: unknown }).code;
    if (typeof candidate === 'string' && KNOWN_BACKEND_ERROR_CODES.has(candidate)) {
      return candidate as BackendErrorCode;
    }
  }
  return null;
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
  const backendCode = extractBackendErrorCode(rawError);
  if (backendCode !== null) {
    return backendCode === 'PERMISSION_DENIED';
  }

  const normalized = extractErrorDetail(rawError).toLowerCase();
  return (
    normalized.includes('permission denied') ||
    normalized.includes('access is denied') ||
    normalized.includes('os error 13') ||
    normalized.includes('os error 5')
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
