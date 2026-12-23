/* Data display: sortable/paginated table and chart card. */
import React, { useMemo, useState } from 'react';
import { ChevronDown, ChevronLeft, ChevronRight, ChevronUp } from 'lucide-react';
import { Card, CardProps, IconButton, cx } from './primitives';
import { EmptyState, ErrorState, Freshness, LoadingState } from './states';

export interface Column<T> {
  key: string; header: React.ReactNode; cell: (row: T) => React.ReactNode;
  sort?: (row: T) => string | number | null | undefined; align?: 'left' | 'right' | 'center'; width?: string; className?: string;
  /** hide below this breakpoint to keep mobile tables readable */
  hideBelow?: 'sm' | 'md' | 'lg';
}

const HIDE = { sm: 'hidden sm:table-cell', md: 'hidden md:table-cell', lg: 'hidden lg:table-cell' };

/** Table with sticky header, optional sorting and client-side pagination (keeps the DOM small for long lists). */
export function DataTable<T>({ rows, columns, rowKey, onRowClick, pageSize = 25, empty = 'No records.', caption, dense, initialSort, rowClassName, maxHeight }: {
  rows: T[]; columns: Column<T>[]; rowKey: (r: T) => string | number; onRowClick?: (r: T) => void; pageSize?: number; empty?: React.ReactNode;
  caption?: string; dense?: boolean; initialSort?: { key: string; dir: 'asc' | 'desc' }; rowClassName?: (r: T) => string | undefined; maxHeight?: string;
}) {
  const [sort, setSort] = useState(initialSort ?? null);
  const [page, setPage] = useState(0);
  const sorted = useMemo(() => {
    if (!sort) return rows;
    const col = columns.find((c) => c.key === sort.key);
    if (!col?.sort) return rows;
    const f = col.sort;
    return [...rows].sort((a, b) => {
      const x = f(a), y = f(b);
      if (x === y) return 0;
      if (x === null || x === undefined) return 1;
      if (y === null || y === undefined) return -1;
      return (x < y ? -1 : 1) * (sort.dir === 'asc' ? 1 : -1);
    });
  }, [rows, columns, sort]);
  const pages = Math.max(1, Math.ceil(sorted.length / pageSize));
  const p = Math.min(page, pages - 1);
  const view = sorted.slice(p * pageSize, (p + 1) * pageSize);
  const pad = dense ? 'px-3 py-1.5' : 'px-3 py-2';

  if (!rows.length) return <EmptyState compact>{empty}</EmptyState>;
  return (
    <div className="min-w-0">
      <div className="overflow-auto rounded-md border border-line" style={maxHeight ? { maxHeight } : undefined}>
        <table className="w-full border-collapse text-[13px]">
          {caption && <caption className="sr-only">{caption}</caption>}
          <thead className="sticky top-0 z-[1] bg-surface-2">
            <tr>{columns.map((c) => {
              const active = sort?.key === c.key;
              return (
                <th key={c.key} scope="col" style={c.width ? { width: c.width } : undefined}
                  aria-sort={active ? (sort!.dir === 'asc' ? 'ascending' : 'descending') : undefined}
                  className={cx(pad, 'border-b border-line text-2xs font-semibold uppercase tracking-wider text-fg-subtle whitespace-nowrap',
                    c.align === 'right' ? 'text-right' : c.align === 'center' ? 'text-center' : 'text-left', c.hideBelow && HIDE[c.hideBelow])}>
                  {c.sort ? (
                    <button type="button" className="inline-flex items-center gap-1 hover:text-fg uppercase tracking-wider"
                      onClick={() => setSort(active ? { key: c.key, dir: sort!.dir === 'asc' ? 'desc' : 'asc' } : { key: c.key, dir: 'desc' })}>
                      {c.header}{active ? (sort!.dir === 'asc' ? <ChevronUp size={12} /> : <ChevronDown size={12} />) : null}
                    </button>) : c.header}
                </th>);
            })}</tr>
          </thead>
          <tbody>
            {view.map((r) => (
              <tr key={rowKey(r)} onClick={onRowClick ? () => onRowClick(r) : undefined}
                onKeyDown={onRowClick ? (e) => { if (e.key === 'Enter') onRowClick(r); } : undefined} tabIndex={onRowClick ? 0 : undefined}
                className={cx('border-b border-line last:border-b-0 even:bg-surface-2/40', onRowClick && 'cursor-pointer hover:bg-surface-3 focus:bg-surface-3 focus:outline-none',
                  rowClassName?.(r))}>
                {columns.map((c) => (
                  <td key={c.key} className={cx(pad, 'align-middle text-fg', c.align === 'right' ? 'text-right tabular-nums' : c.align === 'center' ? 'text-center' : '',
                    c.hideBelow && HIDE[c.hideBelow], c.className)}>{c.cell(r)}</td>))}
              </tr>))}
          </tbody>
        </table>
      </div>
      {pages > 1 && (
        <div className="mt-2 flex items-center justify-between text-xs text-fg-muted">
          <span>{p * pageSize + 1}–{Math.min((p + 1) * pageSize, sorted.length)} of {sorted.length.toLocaleString()}</span>
          <div className="flex items-center gap-1">
            <IconButton size="sm" label="Previous page" icon={ChevronLeft} disabled={p === 0} onClick={() => setPage(p - 1)} />
            <span className="px-1 tabular-nums">Page {p + 1} / {pages}</span>
            <IconButton size="sm" label="Next page" icon={ChevronRight} disabled={p >= pages - 1} onClick={() => setPage(p + 1)} />
          </div>
        </div>)}
    </div>
  );
}

/** Chart container: every chart states what it measures (title), units, time range and freshness, and has
 *  explicit loading / error / empty states. It never draws placeholder data. */
export const ChartCard: React.FC<Omit<CardProps, 'subtitle'> & {
  units?: string; range?: string; freshness?: { f?: string | null; age?: number | null; asOf?: string | null } | null;
  loading?: boolean; error?: string | null; onRetry?: () => void; empty?: boolean; emptyText?: React.ReactNode; height?: number; source?: React.ReactNode;
}> = ({ units, range, freshness, loading, error, onRetry, empty, emptyText, height = 200, source, children, actions, footer, ...card }) => (
  <Card {...card}
    subtitle={[units && `Units: ${units}`, range].filter(Boolean).join(' · ') || undefined}
    actions={<>{actions}{freshness && <Freshness f={freshness.f} age={freshness.age} asOf={freshness.asOf} />}</>}
    footer={footer ?? (source ? <>Source: {source}</> : undefined)}>
    <div style={{ minHeight: height }} className="flex flex-col justify-center">
      {loading ? <LoadingState variant="chart" label="Loading chart" />
        : error ? <ErrorState message={error} onRetry={onRetry} />
          : empty ? <EmptyState compact>{emptyText ?? 'No data for this period.'}</EmptyState>
            : <div style={{ height }} className="w-full">{children}</div>}
    </div>
  </Card>
);

/** Shared Recharts styling derived from the theme tokens (CSS variables resolve at paint time). */
export const CHART = {
  grid: { stroke: 'var(--chart-grid)', strokeDasharray: '3 3' },
  axis: { stroke: 'var(--chart-axis)', fontSize: 11, tickLine: false },
  tooltip: {
    contentStyle: { background: 'var(--surface)', border: '1px solid var(--line-strong)', borderRadius: 6, fontSize: 12, color: 'var(--fg)' },
    labelStyle: { color: 'var(--fg-muted)' }, itemStyle: { color: 'var(--fg)' }, cursor: { fill: 'var(--surface-3)' },
  },
  series: ['var(--kind-observation)', 'var(--kind-prediction)', 'var(--kind-simulation)', 'var(--kind-environment)', 'var(--kind-historical)', 'var(--kind-incident)'],
};
