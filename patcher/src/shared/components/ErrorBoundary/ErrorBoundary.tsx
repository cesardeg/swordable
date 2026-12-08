import { Component, type ErrorInfo, type ReactNode } from 'react';
import styles from './ErrorBoundary.module.scss';

export interface ErrorBoundaryFallbackProps {
  readonly error: Error;
  readonly resetErrorBoundary: () => void;
}

export interface ErrorBoundaryProps {
  readonly children: ReactNode;
  readonly onError?: (error: Error, errorInfo: ErrorInfo) => void;
  readonly renderFallback?: (props: ErrorBoundaryFallbackProps) => ReactNode;
}

interface ErrorBoundaryState {
  readonly error: Error | null;
}

export class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  public override state: ErrorBoundaryState = {
    error: null,
  };

  public static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return { error };
  }

  public override componentDidCatch(error: Error, errorInfo: ErrorInfo): void {
    this.props.onError?.(error, errorInfo);
  }

  private readonly handleReset = (): void => {
    this.setState({ error: null });
  };

  public override render(): ReactNode {
    const { error } = this.state;

    if (error) {
      if (this.props.renderFallback) {
        return this.props.renderFallback({
          error,
          resetErrorBoundary: this.handleReset,
        });
      }

      return (
        <div className={styles.fallbackContainer} role="alert">
          <span className={styles.badge}>CRITICAL ERROR</span>
          <h1 className={styles.title}>Sworcery Patcher</h1>
          <p className={styles.detail}>{error.message || 'Unexpected application error'}</p>
          <button type="button" className={styles.retryButton} onClick={this.handleReset}>
            Reload UI
          </button>
        </div>
      );
    }

    return this.props.children;
  }
}
