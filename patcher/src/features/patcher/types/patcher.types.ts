import type { PatcherError } from '../errors/patcherErrors';

export interface DetectedInstallation {
  readonly path: string;
  readonly canonical_path: string;
  readonly store: string;
}

export type PatchValidationStatus =
  'loading' | 'empty' | 'invalid' | 'ready_to_install' | 'installed';

export type StatusMessageKey = 'patcher.install_success' | 'patcher.remove_success';

export type PatcherModalState =
  | { readonly kind: 'closed' }
  | { readonly kind: 'manual' }
  | { readonly kind: 'status'; readonly messageKey: StatusMessageKey }
  | { readonly kind: 'error'; readonly error: PatcherError };

/**
 * Port interface (Dependency Inversion) decoupling React components and hooks
 * from Tauri IPC / OS dialog plugins.
 */
export interface PatcherGateway {
  detectAllInstallations(): Promise<readonly DetectedInstallation[]>;
  resolveCanonicalPath(path: string): Promise<string | null>;
  checkPatchStatus(path: string): Promise<boolean>;
  installPatch(path: string): Promise<void>;
  removePatch(path: string): Promise<void>;
  pickDirectory(defaultPath?: string): Promise<string | null>;
}
