/* Loading, empty, error and freshness states. Every data view must show one of these instead of blank or invented data. */
import React from 'react';
import { AlertCircle, Inbox, LucideIcon, RefreshCw } from 'lucide-react';
import { Button, StatusPill, Tone, cx } from './primitives';

export const Skeleton: React.FC<{ className?: string; style?: React.CSSProperties }> = ({ className, style }) => (
  <div className={cx('fl-skeleton', className ?? 'h-4 w-full')} style={style} aria-hidden />
);

/** Loading placeholder shaped like the content (lines, KPI row, chart or table). */
export const LoadingState: React.FC<{ variant?: 'lines' | 'kpis' | 'chart' | 'table'; rows?: number; label?: string; className?: string }> = (
  { variant = 'lines', rows = 3, label = 'Loading', className },
) => (
  <div role="status" aria-live="polite" className={cx('w-full', className)}>
    <span className="sr-only">{label}…</span>
    {variant === 'kpis' && <div className="grid grid-cols-3 gap-2">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-[62px]" />)}</div>}
    {variant === 'chart' && <Skeleton className="h-[180px] w-full" />}
    {variant === 'table' && (
      <div className="space-y-2">{Array.from({ length: rows }).map((_, i) => <Skeleton key={i} className="h-7 w-full" />)}</div>)}
    {variant === 'lines' && (
      <div className="space-y-2 py-1">{Array.from({ length: rows }).map((_, i) => <Skeleton key={i} className="h-3.5" style={{ width: `${92 - i * 14}%` }} />)}</div>)}
  </div>
);

export const EmptyState: React.FC<{ icon?: LucideIcon; title?: React.ReactNode; children?: React.ReactNode; action?: React.ReactNode; compact?: boolean }> = (
  { icon: Icon = Inbox, title, children, action, compact },
) => (
  <div className={cx('flex flex-col items-center justify-center text-center', compact ? 'py-4' : 'py-8')}>
    <Icon size={compact ? 18 : 22} className="text-fg-subtle mb-2" aria-hidden />
    {title && <div className="text-[13px] font-medium text-fg">{title}</div>}
    {children && <div className="mt-1 max-w-md text-xs text-fg-muted">{children}</div>}
    {action && <div className="mt-3">{action}</div>}
  </div>
);

/** Recoverable failure with a retry action. The message is already human-readable (see api/errorMessage). */
export const ErrorState: React.FC<{ message: string; onRetry?: () => void; title?: string; compact?: boolean }> = ({ message, onRetry, title = 'Could not load', compact }) => (
  <div role="alert" className={cx('flex items-start gap-2.5 rounded-md border border-critical-line bg-critical-bg text-[13px]', compact ? 'px-2.5 py-2' : 'px-3 py-2.5')}>
    <AlertCircle size={16} className="mt-0.5 shrink-0 text-critical" aria-hidden />
    <div className="min-w-0 flex-1">
      <div className="font-medium text-fg">{title}</div>
      <div className="text-xs text-fg-muted break-words">{message}</div>
    </div>
    {onRetry && <Button size="sm" variant="secondary" icon={RefreshCw} onClick={onRetry}>Retry</Button>}
  </div>
);

/* ---------------------------------------------------------------- freshness ----------------------------------- */
export function formatAge(minutes: number | null | undefined): string {
  if (minutes === null || minutes === undefined || Number.isNaN(minutes)) return '';
  if (minutes < 1) return 'just now';
  if (minutes < 120) return `${Math.round(minutes)} min old`;
  if (minutes < 2880) return `${Math.round(minutes / 60)} h old`;
  return `${Math.round(minutes / 1440)} d old`;
}

const FRESH: Record<string, { tone: Tone; label: string }> = {
  live: { tone: 'success', label: 'Live' },
  stale: { tone: 'stale', label: 'Stale' },
  no_data: { tone: 'unavailable', label: 'No data' },
  not_configured: { tone: 'unavailable', label: 'Not configured' },
  unavailable: { tone: 'unavailable', label: 'Unavailable' },
  static: { tone: 'neutral', label: 'Static dataset' },
  on_demand: { tone: 'info', label: 'On demand' },
};

/** Freshness label. Stale data always says "Stale" with its age; it is never shown as current. */
export const Freshness: React.FC<{ f?: string | null; age?: number | null; asOf?: string | null; className?: string }> = ({ f, age, asOf, className }) => {
  const x = FRESH[f ?? ''] ?? { tone: 'neutral' as Tone, label: f ?? 'Unknown' };
  const ageTxt = formatAge(age);
  return (
    <StatusPill tone={x.tone} className={className} title={asOf ? `Data as of ${asOf}` : undefined}>
      {x.label}{ageTxt && <span className="font-normal opacity-90">· {ageTxt}</span>}
    </StatusPill>
  );
};

/** Wraps any async view: loading → error → empty → content. Keeps showing previous data while refreshing. */
export function AsyncBlock<T>({ state, empty, emptyText, loading = 'lines', children, compact }: {
  state: { data: T | null; error: string | null; loading: boolean; reload: () => void };
  empty?: (d: T) => boolean; emptyText?: React.ReactNode; loading?: 'lines' | 'kpis' | 'chart' | 'table'; children: (d: T) => React.ReactNode; compact?: boolean;
}) {
  if (state.data === null && state.loading) return <LoadingState variant={loading} />;
  if (state.data === null && state.error) return <ErrorState message={state.error} onRetry={state.reload} compact={compact} />;
  if (state.data === null) return <LoadingState variant={loading} />;
  return (
    <>
      {state.error && <div className="mb-2"><ErrorState title="Refresh failed, showing the last loaded data" message={state.error} onRetry={state.reload} compact /></div>}
      {empty && empty(state.data) ? <EmptyState compact={compact}>{emptyText ?? 'Nothing to show.'}</EmptyState> : children(state.data)}
    </>
  );
}
