import { invoke } from '@tauri-apps/api/core';
import { open } from '@tauri-apps/plugin-dialog';
import type {
  DetectedInstallation,
  PatcherGateway,
  PatchStatusReport,
} from '@/features/patcher/types/patcher.types';

export function createTauriPatcherGateway(): PatcherGateway {
  return {
    async detectAllInstallations(): Promise<readonly DetectedInstallation[]> {
      const detected = await invoke<DetectedInstallation[] | null>('detect_all_paths');
      return Array.isArray(detected) ? detected : [];
    },

    async resolveCanonicalPath(path: string): Promise<string | null> {
      const resolved = await invoke<string | null>('resolve_path', { path });
      return typeof resolved === 'string' && resolved.length > 0 ? resolved : null;
    },

    async checkPatchStatus(path: string): Promise<PatchStatusReport> {
      const raw = await invoke<PatchStatusReport | boolean>('check_patch_status', { path });
      if (typeof raw === 'boolean') {
        return {
          installed: raw,
          installed_locale: null,
          target_locale: null,
          installed_version: null,
          target_version: null,
          update_available: false,
          has_any_patch: raw,
          has_backup: raw,
        };
      }
      return raw;
    },

    async installPatch(path: string): Promise<void> {
      await invoke('install_patch', { path });
    },

    async removePatch(path: string): Promise<void> {
      await invoke('remove_patch', { path });
    },

    async pickDirectory(defaultPath?: string): Promise<string | null> {
      const options =
        defaultPath !== undefined && defaultPath.length > 0
          ? { directory: true, multiple: false, defaultPath }
          : { directory: true, multiple: false };

      const selected = await open(options);
      if (typeof selected === 'string' && selected.length > 0) {
        return selected;
      }
      return null;
    },
  };
}

export const tauriPatcherGateway: PatcherGateway = createTauriPatcherGateway();
