import { AppProviders } from './providers/AppProviders';
import { PatcherWindow } from '@/features/patcher';
import { ErrorBoundary } from '@/shared/components/ErrorBoundary/ErrorBoundary';

export function App() {
  return (
    <ErrorBoundary>
      <AppProviders>
        <PatcherWindow />
      </AppProviders>
    </ErrorBoundary>
  );
}
