import { describe, expect, it } from 'vitest';
import {
  classifyPatchOperationError,
  extractBackendErrorCode,
  extractErrorDetail,
  isPermissionDeniedError,
  PatcherError,
} from './patcherErrors';

describe('patcherErrors', () => {
  it('extracts human-readable details and typed codes from structured Tauri IPC payloads', () => {
    expect(
      extractBackendErrorCode({ code: 'PERMISSION_DENIED', message: 'Acceso denegado.' }),
    ).toBe('PERMISSION_DENIED');
    expect(extractBackendErrorCode({ code: 'BACKUP_NOT_FOUND', message: 'No .bak' })).toBe(
      'BACKUP_NOT_FOUND',
    );
    expect(extractBackendErrorCode({ code: 'UNKNOWN_CODE' })).toBeNull();
    expect(extractBackendErrorCode('Raw Tauri IPC error')).toBeNull();

    expect(extractErrorDetail('Raw Tauri IPC error')).toBe('Raw Tauri IPC error');
    expect(extractErrorDetail(new Error('File locked'))).toBe('File locked');
    expect(extractErrorDetail({ code: 'IO_ERROR', message: 'Object error message' })).toBe(
      'Object error message',
    );
    expect(extractErrorDetail({ code: 500 })).toBe('{"code":500}');
    expect(extractErrorDetail(null)).toBe('');
    expect(extractErrorDetail(undefined)).toBe('');
  });

  it('prioritizes typed backend error codes regardless of localized OS message language', () => {
    // Non-English Windows OS error message still classifies as PERMISSION_DENIED via typed code
    const esWindowsPermErr = {
      code: 'PERMISSION_DENIED' as const,
      message: 'Acceso denegado al escribir en C:\\Program Files\\Sworcery\\res\\sworcery.dat',
    };
    expect(isPermissionDeniedError(esWindowsPermErr)).toBe(true);
    const classified = classifyPatchOperationError('install', esWindowsPermErr);
    expect(classified.code).toBe('PERMISSION_DENIED');
    expect(classified.detail).toContain('Acceso denegado');

    // Typed non-permission code never false-positives even if detail mentions "permission denied"
    const archiveErr = {
      code: 'ARCHIVE_CORRUPT' as const,
      message: 'Corrupt header near entry permission denied dialog',
    };
    expect(isPermissionDeniedError(archiveErr)).toBe(false);
    expect(classifyPatchOperationError('install', archiveErr).code).toBe('INSTALL_FAILED');
  });

  it('retains fallback detection for untyped OS permission error strings', () => {
    expect(
      isPermissionDeniedError(
        'Permission denied writing to /Applications/Sworcery.app/Contents/Resources/sworcery.dat',
      ),
    ).toBe(true);
    expect(isPermissionDeniedError(new Error('Access is denied. (os error 5)'))).toBe(true);
    expect(isPermissionDeniedError('Acceso denegado. (os error 5)')).toBe(true);
    expect(isPermissionDeniedError('Failed with os error 13')).toBe(true);
    expect(isPermissionDeniedError('Missing translation file: sworcery.dat')).toBe(false);
  });

  it('classifies permission errors with localized permission_denied keys', () => {
    const err = classifyPatchOperationError(
      'install',
      'Permission denied writing to /opt/sworcery',
    );
    expect(err).toBeInstanceOf(PatcherError);
    expect(err.code).toBe('PERMISSION_DENIED');
    expect(err.titleKey).toBe('error.permission_denied.title');
    expect(err.messageKey).toBe('error.permission_denied.msg');
    expect(err.detail).toContain('Permission denied');
  });

  it('classifies generic install and remove failures appropriately', () => {
    const installErr = classifyPatchOperationError('install', new Error('Archive busy'));
    expect(installErr.code).toBe('INSTALL_FAILED');
    expect(installErr.titleKey).toBe('error.install_failed.title');
    expect(installErr.detail).toBe('Archive busy');

    const removeErr = classifyPatchOperationError('remove', 'No backup files found');
    expect(removeErr.code).toBe('REMOVE_FAILED');
    expect(removeErr.titleKey).toBe('error.remove_failed.title');
    expect(removeErr.detail).toBe('No backup files found');
  });

  it('returns existing PatcherError instances unchanged', () => {
    const original = new PatcherError({
      code: 'INSTALL_FAILED',
      titleKey: 'error.install_failed.title',
      messageKey: 'error.install_failed.msg',
      detail: 'Already classified',
    });

    expect(classifyPatchOperationError('remove', original)).toBe(original);
  });
});
