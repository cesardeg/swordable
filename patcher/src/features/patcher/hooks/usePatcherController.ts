import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { usePatcherGateway } from '../context/PatcherGatewayContext';
import { classifyPatchOperationError } from '../errors/patcherErrors';
import type {
  DetectedInstallation,
  PatcherModalState,
  PatchValidationStatus,
} from '../types/patcher.types';
import { findCanonicalInstallationIndex, findDirectInstallationIndex } from '../utils/pathUtils';

export interface UsePatcherControllerOptions {
  readonly pollIntervalMs?: number;
  readonly inputDebounceMs?: number;
}

export interface PatcherControllerState {
  readonly path: string;
  readonly detectedInstallations: readonly DetectedInstallation[];
  readonly activeDetectedIndex: number;
  readonly activeDetectedStore: string | null;
  readonly validationStatus: PatchValidationStatus;
  readonly isMutating: boolean;
  readonly modal: PatcherModalState;
  readonly errorTriggerCount: number;
  readonly setPathInput: (nextPath: string) => void;
  readonly selectInstallation: (index: number) => Promise<void>;
  readonly browseFolder: () => Promise<void>;
  readonly installPatch: () => Promise<void>;
  readonly removePatch: () => Promise<void>;
  readonly openManualModal: () => void;
  readonly closeModal: () => void;
}

const DEFAULT_POLL_INTERVAL_MS = 2000;
const DEFAULT_INPUT_DEBOUNCE_MS = 150;

export function usePatcherController(
  options: UsePatcherControllerOptions = {},
): PatcherControllerState {
  const { pollIntervalMs = DEFAULT_POLL_INTERVAL_MS, inputDebounceMs = DEFAULT_INPUT_DEBOUNCE_MS } =
    options;
  const gateway = usePatcherGateway();

  const [path, setPath] = useState<string>('');
  const [detectedInstallations, setDetectedInstallations] = useState<
    readonly DetectedInstallation[]
  >([]);
  const [activeDetectedIndex, setActiveDetectedIndex] = useState<number>(-1);
  const [validationStatus, setValidationStatus] = useState<PatchValidationStatus>('loading');
  const [isMutating, setIsMutating] = useState<boolean>(false);
  const [modal, setModal] = useState<PatcherModalState>({ kind: 'closed' });
  const [errorTriggerCount, setErrorTriggerCount] = useState<number>(0);

  const syncSeqRef = useRef<number>(0);
  const inputDebounceTimerRef = useRef<number | null>(null);
  const pathRef = useRef<string>(path);
  const installationsRef = useRef<readonly DetectedInstallation[]>(detectedInstallations);
  const isMutatingRef = useRef<boolean>(isMutating);

  pathRef.current = path;
  installationsRef.current = detectedInstallations;
  isMutatingRef.current = isMutating;

  const clearInputDebounceTimer = useCallback(() => {
    if (inputDebounceTimerRef.current !== null) {
      window.clearTimeout(inputDebounceTimerRef.current);
      inputDebounceTimerRef.current = null;
    }
  }, []);

  useEffect(() => {
    return () => {
      clearInputDebounceTimer();
    };
  }, [clearInputDebounceTimer]);

  const evaluatePatchStatus = useCallback(
    async (rawPath: string): Promise<PatchValidationStatus> => {
      const trimmed = rawPath.trim();
      if (!trimmed) {
        return 'empty';
      }
      try {
        const isInstalled = await gateway.checkPatchStatus(trimmed);
        return isInstalled ? 'installed' : 'ready_to_install';
      } catch {
        return 'invalid';
      }
    },
    [gateway],
  );

  const resolveMatchingIndex = useCallback(
    async (rawPath: string, installations: readonly DetectedInstallation[]): Promise<number> => {
      const trimmed = rawPath.trim();
      if (!trimmed || installations.length === 0) {
        return -1;
      }

      const directIdx = findDirectInstallationIndex(trimmed, installations);
      if (directIdx !== -1) {
        return directIdx;
      }

      try {
        const canonical = await gateway.resolveCanonicalPath(trimmed);
        if (!canonical) {
          return -1;
        }
        return findCanonicalInstallationIndex(canonical, installations);
      } catch {
        return -1;
      }
    },
    [gateway],
  );

  const syncPathState = useCallback(
    async (rawPath: string, installationsOverride?: readonly DetectedInstallation[]) => {
      const seq = ++syncSeqRef.current;
      const list = installationsOverride ?? installationsRef.current;

      const [matchedIdx, nextStatus] = await Promise.all([
        resolveMatchingIndex(rawPath, list),
        evaluatePatchStatus(rawPath),
      ]);

      if (seq !== syncSeqRef.current) {
        return;
      }

      setActiveDetectedIndex(matchedIdx);
      setValidationStatus(nextStatus);
    },
    [evaluatePatchStatus, resolveMatchingIndex],
  );

  // Initial storefront auto-detection on mount
  useEffect(() => {
    const abortController = new AbortController();

    async function initialize() {
      const seq = ++syncSeqRef.current;
      const isCurrent = (): boolean =>
        !abortController.signal.aborted && seq === syncSeqRef.current;
      let detected: readonly DetectedInstallation[] = [];

      try {
        detected = await gateway.detectAllInstallations();
      } catch {
        detected = [];
      }

      if (!isCurrent()) {
        return;
      }

      setDetectedInstallations(detected);
      installationsRef.current = detected;

      const firstInstallation = detected[0];
      if (firstInstallation) {
        const initialPath = firstInstallation.path;
        setPath(initialPath);
        pathRef.current = initialPath;
        setActiveDetectedIndex(0);

        const initialStatus = await evaluatePatchStatus(initialPath);
        if (isCurrent()) {
          setValidationStatus(initialStatus);
        }
      } else {
        setPath('');
        pathRef.current = '';
        setActiveDetectedIndex(-1);
        setValidationStatus('empty');
      }
    }

    void initialize();

    return () => {
      abortController.abort();
    };
  }, [evaluatePatchStatus, gateway]);

  // Poll for external file-system changes while visible (pauses when window is hidden/minimized)
  useEffect(() => {
    if (pollIntervalMs <= 0) {
      return undefined;
    }

    const pollCurrentPath = () => {
      if (document.visibilityState === 'hidden') {
        return;
      }
      const currentPath = pathRef.current.trim();
      if (!currentPath || isMutatingRef.current || inputDebounceTimerRef.current !== null) {
        return;
      }
      const snapshotSeq = syncSeqRef.current;
      void evaluatePatchStatus(currentPath).then((nextStatus) => {
        if (snapshotSeq === syncSeqRef.current && !isMutatingRef.current) {
          setValidationStatus(nextStatus);
        }
      });
    };

    const handleVisibilityChange = () => {
      if (document.visibilityState === 'visible') {
        pollCurrentPath();
      }
    };

    const intervalId = window.setInterval(pollCurrentPath, pollIntervalMs);
    document.addEventListener('visibilitychange', handleVisibilityChange);

    return () => {
      window.clearInterval(intervalId);
      document.removeEventListener('visibilitychange', handleVisibilityChange);
    };
  }, [evaluatePatchStatus, pollIntervalMs]);

  const setPathInput = useCallback(
    (nextPath: string) => {
      clearInputDebounceTimer();
      setPath(nextPath);
      pathRef.current = nextPath;

      if (!nextPath.trim()) {
        syncSeqRef.current += 1;
        setActiveDetectedIndex(-1);
        setValidationStatus('empty');
        return;
      }

      // Immediately update direct in-memory installation match without waiting for disk IPC
      const directIdx = findDirectInstallationIndex(nextPath, installationsRef.current);
      if (directIdx !== -1) {
        setActiveDetectedIndex(directIdx);
      }

      if (inputDebounceMs <= 0) {
        void syncPathState(nextPath);
        return;
      }

      syncSeqRef.current += 1;
      inputDebounceTimerRef.current = window.setTimeout(() => {
        inputDebounceTimerRef.current = null;
        void syncPathState(nextPath);
      }, inputDebounceMs);
    },
    [clearInputDebounceTimer, inputDebounceMs, syncPathState],
  );

  const browseFolder = useCallback(async () => {
    try {
      const trimmedCurrent = pathRef.current.trim();
      const defaultPath =
        trimmedCurrent.length > 0 && trimmedCurrent !== '...' ? trimmedCurrent : undefined;
      const selected = await gateway.pickDirectory(defaultPath);
      if (selected) {
        clearInputDebounceTimer();
        setPath(selected);
        pathRef.current = selected;
        await syncPathState(selected);
      }
    } catch {
      // Dialog cancellation or native picker errors should not crash the UI
    }
  }, [clearInputDebounceTimer, gateway, syncPathState]);

  const selectInstallation = useCallback(
    async (index: number) => {
      const targetInstallation = index >= 0 ? installationsRef.current[index] : undefined;
      if (!targetInstallation) {
        return;
      }

      clearInputDebounceTimer();
      const seq = ++syncSeqRef.current;
      const targetPath = targetInstallation.path;
      setPath(targetPath);
      pathRef.current = targetPath;
      setActiveDetectedIndex(index);

      const nextStatus = await evaluatePatchStatus(targetPath);
      if (seq === syncSeqRef.current) {
        setValidationStatus(nextStatus);
      }
    },
    [clearInputDebounceTimer, evaluatePatchStatus],
  );

  const installPatch = useCallback(async () => {
    const targetPath = pathRef.current.trim();
    if (!targetPath || isMutatingRef.current) {
      return;
    }

    setIsMutating(true);
    isMutatingRef.current = true;

    try {
      await gateway.installPatch(targetPath);
      const nextStatus = await evaluatePatchStatus(targetPath);
      setValidationStatus(nextStatus);
      setModal({ kind: 'status', messageKey: 'patcher.install_success' });
    } catch (rawError) {
      const classified = classifyPatchOperationError('install', rawError);
      setErrorTriggerCount((prev) => prev + 1);
      setModal({ kind: 'error', error: classified });
    } finally {
      setIsMutating(false);
      isMutatingRef.current = false;
    }
  }, [evaluatePatchStatus, gateway]);

  const removePatch = useCallback(async () => {
    const targetPath = pathRef.current.trim();
    if (!targetPath || isMutatingRef.current) {
      return;
    }

    setIsMutating(true);
    isMutatingRef.current = true;

    try {
      await gateway.removePatch(targetPath);
      const nextStatus = await evaluatePatchStatus(targetPath);
      setValidationStatus(nextStatus);
      setModal({ kind: 'status', messageKey: 'patcher.remove_success' });
    } catch (rawError) {
      const classified = classifyPatchOperationError('remove', rawError);
      setErrorTriggerCount((prev) => prev + 1);
      setModal({ kind: 'error', error: classified });
    } finally {
      setIsMutating(false);
      isMutatingRef.current = false;
    }
  }, [evaluatePatchStatus, gateway]);

  const openManualModal = useCallback(() => {
    setModal({ kind: 'manual' });
  }, []);

  const closeModal = useCallback(() => {
    setModal({ kind: 'closed' });
  }, []);

  const activeDetectedStore = useMemo(() => {
    if (activeDetectedIndex < 0) {
      return null;
    }
    return detectedInstallations[activeDetectedIndex]?.store ?? null;
  }, [activeDetectedIndex, detectedInstallations]);

  return {
    path,
    detectedInstallations,
    activeDetectedIndex,
    activeDetectedStore,
    validationStatus,
    isMutating,
    modal,
    errorTriggerCount,
    setPathInput,
    selectInstallation,
    browseFolder,
    installPatch,
    removePatch,
    openManualModal,
    closeModal,
  };
}
