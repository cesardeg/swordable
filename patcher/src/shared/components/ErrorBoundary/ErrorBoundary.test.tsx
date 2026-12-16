import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import { describe, expect, it, vi } from 'vitest';
import { ErrorBoundary } from './ErrorBoundary';

function ExplosiveChild({ shouldThrow }: { readonly shouldThrow: boolean }) {
  if (shouldThrow) {
    throw new Error('Simulated render crash');
  }
  return <div data-testid="healthy-child">All systems nominal</div>;
}

function RecoverableHarness({ onError }: { readonly onError?: (err: Error) => void }) {
  const [shouldThrow, setShouldThrow] = useState(true);

  return (
    <div>
      <button
        type="button"
        onClick={() => {
          setShouldThrow(false);
        }}
      >
        Fix state
      </button>
      <ErrorBoundary {...(onError ? { onError } : {})}>
        <ExplosiveChild shouldThrow={shouldThrow} />
      </ErrorBoundary>
    </div>
  );
}

describe('ErrorBoundary', () => {
  it('renders children transparently when no error occurs', () => {
    render(
      <ErrorBoundary>
        <ExplosiveChild shouldThrow={false} />
      </ErrorBoundary>,
    );

    expect(screen.getByTestId('healthy-child')).toHaveTextContent('All systems nominal');
  });

  it('catches render errors, invokes onError, and recovers when Reload UI is clicked', async () => {
    const user = userEvent.setup();
    const consoleErrorSpy = vi.spyOn(console, 'error').mockImplementation(() => undefined);
    const onError = vi.fn();

    render(<RecoverableHarness onError={onError} />);

    expect(screen.getByRole('alert')).toBeInTheDocument();
    expect(screen.getByText('Simulated render crash')).toBeInTheDocument();
    expect(onError).toHaveBeenCalledTimes(1);

    await user.click(screen.getByRole('button', { name: 'Fix state' }));
    await user.click(screen.getByRole('button', { name: 'Reload UI' }));

    expect(screen.getByTestId('healthy-child')).toBeInTheDocument();
    consoleErrorSpy.mockRestore();
  });
});
