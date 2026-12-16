import { vi } from 'vitest';
import type { DetectedInstallation, PatcherGateway } from '@/features/patcher';

export function createMockPatcherGateway(overrides: Partial<PatcherGateway> = {}): PatcherGateway {
  return {
    detectAllInstallations: vi.fn<() => Promise<readonly DetectedInstallation[]>>(() =>
      Promise.resolve([]),
    ),
    resolveCanonicalPath: vi.fn<(path: string) => Promise<string | null>>(() =>
      Promise.resolve(null),
    ),
    checkPatchStatus: vi.fn<(path: string) => Promise<boolean>>(() => Promise.resolve(false)),
    installPatch: vi.fn<(path: string) => Promise<void>>(() => Promise.resolve()),
    removePatch: vi.fn<(path: string) => Promise<void>>(() => Promise.resolve()),
    pickDirectory: vi.fn<(defaultPath?: string) => Promise<string | null>>(() =>
      Promise.resolve(null),
    ),
    ...overrides,
  };
}
