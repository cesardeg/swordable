import { beforeEach, describe, expect, it, vi } from 'vitest';

const { invokeMock, openMock } = vi.hoisted(() => ({
  invokeMock: vi.fn(),
  openMock: vi.fn(),
}));

vi.mock('@tauri-apps/api/core', () => ({
  invoke: invokeMock,
}));

vi.mock('@tauri-apps/plugin-dialog', () => ({
  open: openMock,
}));

import { createTauriPatcherGateway } from './tauriPatcherGateway';

describe('tauriPatcherGateway', () => {
  const gateway = createTauriPatcherGateway();

  beforeEach(() => {
    invokeMock.mockReset();
    openMock.mockReset();
  });

  it('invokes detect_all_paths and normalizes non-array responses to empty arrays', async () => {
    const sample = [{ path: '/games/sworcery', canonical_path: '/games/sworcery', store: 'Steam' }];
    invokeMock.mockResolvedValueOnce(sample);
    await expect(gateway.detectAllInstallations()).resolves.toEqual(sample);
    expect(invokeMock).toHaveBeenCalledWith('detect_all_paths');

    invokeMock.mockResolvedValueOnce(null);
    await expect(gateway.detectAllInstallations()).resolves.toEqual([]);
  });

  it('invokes resolve_path and returns null for empty or missing results', async () => {
    invokeMock.mockResolvedValueOnce('/real/sworcery');
    await expect(gateway.resolveCanonicalPath('/symlink/sworcery')).resolves.toBe('/real/sworcery');
    expect(invokeMock).toHaveBeenCalledWith('resolve_path', { path: '/symlink/sworcery' });

    invokeMock.mockResolvedValueOnce(null);
    await expect(gateway.resolveCanonicalPath('/missing')).resolves.toBeNull();
  });

  it('invokes check_patch_status, install_patch, and remove_patch with expected arguments', async () => {
    const sampleReport = {
      installed: true,
      installed_locale: 'es',
      target_locale: 'es',
      installed_version: '1.0.0',
      target_version: '1.1.0',
      update_available: true,
      has_any_patch: true,
      has_backup: true,
    };
    invokeMock.mockResolvedValueOnce(sampleReport);
    await expect(gateway.checkPatchStatus('/games/sworcery')).resolves.toEqual(sampleReport);
    expect(invokeMock).toHaveBeenCalledWith('check_patch_status', { path: '/games/sworcery' });

    invokeMock.mockResolvedValueOnce(undefined);
    await gateway.installPatch('/games/sworcery');
    expect(invokeMock).toHaveBeenCalledWith('install_patch', { path: '/games/sworcery' });

    invokeMock.mockResolvedValueOnce(undefined);
    await gateway.removePatch('/games/sworcery');
    expect(invokeMock).toHaveBeenCalledWith('remove_patch', { path: '/games/sworcery' });
  });

  it('opens native directory picker with optional defaultPath and handles cancellation', async () => {
    openMock.mockResolvedValueOnce('/picked/folder');
    await expect(gateway.pickDirectory('/initial/folder')).resolves.toBe('/picked/folder');
    expect(openMock).toHaveBeenCalledWith({
      directory: true,
      multiple: false,
      defaultPath: '/initial/folder',
    });

    openMock.mockResolvedValueOnce(null);
    await expect(gateway.pickDirectory()).resolves.toBeNull();
    expect(openMock).toHaveBeenCalledWith({
      directory: true,
      multiple: false,
    });
  });
});
