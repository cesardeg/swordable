import { describe, expect, it } from 'vitest';
import {
  classifyPatchOperationError,
  extractErrorDetail,
  isPermissionDeniedError,
  PatcherError,
} from './patcherErrors';

describe('patcherErrors', () => {
  it('extracts human-readable details from heterogeneous error payloads', () => {
    expect(extractErrorDetail('Raw Tauri IPC error')).toBe('Raw Tauri IPC error');
    expect(extractErrorDetail(new Error('File locked'))).toBe('File locked');
    expect(extractErrorDetail({ message: 'Object error message' })).toBe('Object error message');
    expect(extractErrorDetail({ code: 500 })).toBe('{"code":500}');
    expect(extractErrorDetail(null)).toBe('');
    expect(extractErrorDetail(undefined)).toBe('');
  });

  it('identifies permission denied errors across OS error formats', () => {
    expect(
      isPermissionDeniedError(
        'Permission denied writing to /Applications/Sworcery.app/Contents/Resources/sworcery.dat',
      ),
    ).toBe(true);
    expect(isPermissionDeniedError(new Error('Access is denied. (os error 5)'))).toBe(true);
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
