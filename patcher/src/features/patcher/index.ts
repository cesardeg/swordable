export { PatcherWindow, type PatcherWindowProps } from './components/PatcherWindow/PatcherWindow';
export {
  PatcherGatewayProvider,
  usePatcherGateway,
  type PatcherGatewayProviderProps,
} from './context/PatcherGatewayContext';
export {
  classifyPatchOperationError,
  extractErrorDetail,
  isPermissionDeniedError,
  PatcherError,
  type PatcherErrorCode,
  type PatcherErrorOptions,
  type PatchMutationOperation,
} from './errors/patcherErrors';
export {
  usePatcherController,
  type PatcherControllerState,
  type UsePatcherControllerOptions,
} from './hooks/usePatcherController';
export type {
  DetectedInstallation,
  PatcherGateway,
  PatcherModalState,
  PatchValidationStatus,
  StatusMessageKey,
} from './types/patcher.types';
export {
  findCanonicalInstallationIndex,
  findDirectInstallationIndex,
  formatPathForDisplay,
  normalizeSlashTrim,
  shortenPath,
} from './utils/pathUtils';
