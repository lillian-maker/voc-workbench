import React from 'react';

interface RouteErrorBoundaryProps {
  resetKey: string;
  onRetry?: () => void;
  children: React.ReactNode;
}

interface RouteErrorBoundaryState {
  hasError: boolean;
  errorMessage: string;
}

/** Lightweight per-route error boundary that logs real errors to console without swallowing them. */
export class RouteErrorBoundary extends React.Component<
  RouteErrorBoundaryProps,
  RouteErrorBoundaryState
> {
  constructor(props: RouteErrorBoundaryProps) {
    super(props);
    this.state = { hasError: false, errorMessage: '' };
  }

  static getDerivedStateFromError(error: Error): RouteErrorBoundaryState {
    return {
      hasError: true,
      errorMessage: error?.message || '页面渲染发生未知异常',
    };
  }

  componentDidCatch(error: Error, info: React.ErrorInfo): void {
    console.error('[RouteErrorBoundary]', error, info);
  }

  componentDidUpdate(prevProps: RouteErrorBoundaryProps): void {
    if (prevProps.resetKey !== this.props.resetKey && this.state.hasError) {
      this.setState({ hasError: false, errorMessage: '' });
    }
  }

  private handleReset = () => {
    this.setState({ hasError: false, errorMessage: '' });
    this.props.onRetry?.();
  };

  render(): React.ReactNode {
    if (this.state.hasError) {
      return (
        <div
          className="os-embossed-card"
          role="alert"
          data-testid="route-error-boundary"
          style={{
            margin: '24px auto',
            maxWidth: 560,
            padding: '28px 32px',
            background: '#FFFFFF',
            borderRadius: 24,
            display: 'flex',
            flexDirection: 'column',
            gap: 12,
            alignItems: 'flex-start',
          }}
        >
          <div style={{ fontSize: 12, color: '#8D3937', fontWeight: 500 }}>模块渲染异常</div>
          <h2 style={{ margin: 0, fontSize: 18, fontWeight: 600, color: '#17202B' }}>
            当前视图暂时未能完成渲染
          </h2>
          <p style={{ margin: 0, fontSize: 14, lineHeight: 1.65, color: '#4D5966' }}>
            {this.state.errorMessage}
          </p>
          <button
            type="button"
            className="btn btn-primary"
            onClick={this.handleReset}
            style={{ marginTop: 4 }}
          >
            重新加载当前模块
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}
