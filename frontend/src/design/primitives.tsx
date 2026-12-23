/* Core design-system primitives: buttons, badges/status pills, cards, page header, KPI, notices, kind tags. */
import React from 'react';
import { Link } from 'react-router-dom';
import {
  AlertOctagon, AlertTriangle, ArrowUpRight, Ban, CheckCircle2, Clock3, Info, Loader2, LucideIcon, Megaphone,
} from 'lucide-react';

export const cx = (...c: (string | false | null | undefined)[]) => c.filter(Boolean).join(' ');

/* ---------------------------------------------------------------- status palette (never colour-only) ---------- */
export type Tone = 'info' | 'advisory' | 'warning' | 'critical' | 'success' | 'unavailable' | 'stale' | 'neutral' | 'accent';

export const TONE_CLASS: Record<Tone, string> = {
  info: 'bg-info-bg text-info border-info-line',
  advisory: 'bg-advisory-bg text-advisory border-advisory-line',
  warning: 'bg-warning-bg text-warning border-warning-line',
  critical: 'bg-critical-bg text-critical border-critical-line',
  success: 'bg-success-bg text-success border-success-line',
  unavailable: 'bg-unavailable-bg text-unavailable border-unavailable-line',
  stale: 'bg-stale-bg text-stale border-stale-line border-dashed',
  neutral: 'bg-surface-3 text-fg-muted border-line',
  accent: 'bg-accent-soft text-accent border-accent/40',
};
export const TONE_TEXT: Record<Tone, string> = {
  info: 'text-info', advisory: 'text-advisory', warning: 'text-warning', critical: 'text-critical', success: 'text-success',
  unavailable: 'text-unavailable', stale: 'text-stale', neutral: 'text-fg-muted', accent: 'text-accent',
};
export const TONE_ICON: Partial<Record<Tone, LucideIcon>> = {
  info: Info, advisory: Megaphone, warning: AlertTriangle, critical: AlertOctagon, success: CheckCircle2, unavailable: Ban, stale: Clock3,
};

/** Small status label: colour + icon + text, so status never depends on colour alone. */
export const StatusPill: React.FC<{ tone?: Tone; icon?: LucideIcon | null; children: React.ReactNode; title?: string; className?: string; size?: 'xs' | 'sm' }> = (
  { tone = 'neutral', icon, children, title, className, size = 'xs' },
) => {
  const Icon = icon === null ? null : icon ?? TONE_ICON[tone];
  return (
    <span title={title} className={cx('inline-flex items-center gap-1 rounded-md border font-medium whitespace-nowrap leading-none align-middle',
      size === 'xs' ? 'text-2xs px-1.5 py-[3px]' : 'text-xs px-2 py-1', TONE_CLASS[tone], className)}>
      {Icon && <Icon size={size === 'xs' ? 11 : 13} aria-hidden strokeWidth={2.25} />}
      {children}
    </span>
  );
};

/** Plain neutral badge (counts, tags). */
export const Badge: React.FC<{ children: React.ReactNode; className?: string; title?: string }> = ({ children, className, title }) => (
  <span title={title} className={cx('inline-flex items-center rounded-md border border-line bg-surface-3 px-1.5 py-[3px] text-2xs font-medium text-fg-muted leading-none', className)}>{children}</span>
);

/** Data-kind tag: observation / incident / prediction / simulation … (distinguishes what a number *is*). */
const KIND_LABEL: Record<string, string> = {
  observation: 'Observation', incident: 'Incident', prediction: 'Prediction', simulation: 'Simulation', environment: 'Environment',
  historical: 'Historical', registry: 'Registry', monitoring: 'Monitoring', hypothetical: 'Hypothetical', measured: 'Measured',
};
const KIND_COLOR: Record<string, string> = {
  observation: 'var(--kind-observation)', incident: 'var(--kind-incident)', prediction: 'var(--kind-prediction)', simulation: 'var(--kind-simulation)',
  environment: 'var(--kind-environment)', historical: 'var(--kind-historical)', hypothetical: 'var(--advisory-fg)', measured: 'var(--success-fg)',
};
export const KindTag: React.FC<{ kind: string; className?: string }> = ({ kind, className }) => (
  <span className={cx('inline-flex items-center gap-1.5 text-2xs font-semibold uppercase tracking-wider text-fg-muted whitespace-nowrap', className)}>
    <span className="inline-block h-2 w-2 rounded-[2px]" style={{ background: KIND_COLOR[kind] ?? 'var(--fg-subtle)' }} aria-hidden />
    {KIND_LABEL[kind] ?? kind}
  </span>
);

/* ---------------------------------------------------------------- buttons ------------------------------------ */
type BtnVariant = 'primary' | 'secondary' | 'ghost' | 'danger' | 'subtle';
const BTN: Record<BtnVariant, string> = {
  primary: 'bg-accent text-accent-fg hover:bg-accent-hover border-transparent',
  secondary: 'bg-surface-2 text-fg border-line-strong hover:bg-surface-3',
  ghost: 'bg-transparent text-fg-muted border-transparent hover:bg-surface-3 hover:text-fg',
  danger: 'bg-critical-bg text-critical border-critical-line hover:brightness-110',
  subtle: 'bg-surface-3 text-fg border-transparent hover:bg-line',
};
export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: BtnVariant; size?: 'sm' | 'md'; icon?: LucideIcon; loading?: boolean;
}
export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(({ variant = 'secondary', size = 'md', icon: Icon, loading, className, children, disabled, type, ...rest }, ref) => (
  <button ref={ref} type={type ?? 'button'} disabled={disabled || loading} aria-busy={loading || undefined}
    className={cx('inline-flex items-center justify-center gap-1.5 rounded-md border font-medium transition-colors whitespace-nowrap select-none',
      'disabled:opacity-50 disabled:cursor-not-allowed', size === 'sm' ? 'h-7 px-2.5 text-xs' : 'h-8 px-3 text-[13px]', BTN[variant], className)} {...rest}>
    {loading ? <Loader2 size={size === 'sm' ? 13 : 15} className="animate-spin" aria-hidden /> : Icon && <Icon size={size === 'sm' ? 13 : 15} aria-hidden />}
    {children}
  </button>
));
Button.displayName = 'Button';

export const IconButton = React.forwardRef<HTMLButtonElement, Omit<ButtonProps, 'children'> & { label: string; icon: LucideIcon }>(
  ({ label, icon: Icon, variant = 'ghost', size = 'md', className, ...rest }, ref) => (
    <button ref={ref} type="button" aria-label={label} title={label}
      className={cx('inline-flex items-center justify-center rounded-md border transition-colors disabled:opacity-50',
        size === 'sm' ? 'h-7 w-7' : 'h-8 w-8', BTN[variant], className)} {...rest}>
      <Icon size={size === 'sm' ? 14 : 16} aria-hidden />
    </button>
  ));
IconButton.displayName = 'IconButton';

/** Link styled as a button (navigation, not action). */
export const ButtonLink: React.FC<{ to: string; variant?: BtnVariant; size?: 'sm' | 'md'; icon?: LucideIcon; children: React.ReactNode; className?: string }> = (
  { to, variant = 'secondary', size = 'md', icon: Icon, children, className },
) => (
  <Link to={to} className={cx('inline-flex items-center justify-center gap-1.5 rounded-md border font-medium transition-colors whitespace-nowrap',
    size === 'sm' ? 'h-7 px-2.5 text-xs' : 'h-8 px-3 text-[13px]', BTN[variant], className)}>
    {Icon && <Icon size={size === 'sm' ? 13 : 15} aria-hidden />}{children}
  </Link>
);

/* ---------------------------------------------------------------- layout -------------------------------------- */
export const PageHeader: React.FC<{
  title: string; description?: React.ReactNode; eyebrow?: React.ReactNode; actions?: React.ReactNode; meta?: React.ReactNode;
}> = ({ title, description, eyebrow, actions, meta }) => (
  <header className="mb-5 flex flex-col gap-3 md:flex-row md:items-end md:justify-between">
    <div className="min-w-0">
      {eyebrow && <div className="mb-1 text-2xs font-semibold uppercase tracking-wider text-fg-subtle">{eyebrow}</div>}
      <h1 className="text-xl font-semibold tracking-tight text-fg">{title}</h1>
      {description && <p className="mt-1 max-w-3xl text-[13px] text-fg-muted">{description}</p>}
      {meta && <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-fg-muted">{meta}</div>}
    </div>
    {actions && <div className="flex flex-wrap items-center gap-2 shrink-0">{actions}</div>}
  </header>
);

export interface CardProps {
  title?: React.ReactNode; subtitle?: React.ReactNode; actions?: React.ReactNode; to?: string; toLabel?: string;
  footer?: React.ReactNode; children?: React.ReactNode; className?: string; bodyClassName?: string; padded?: boolean; id?: string;
  as?: 'section' | 'div';
}
/** Panel with consistent header (title · subtitle · actions · optional drill-down link) and footer. */
export const Card: React.FC<CardProps> = ({ title, subtitle, actions, to, toLabel, footer, children, className, bodyClassName, padded = true, id, as = 'section' }) => {
  const Tag = as;
  const label = typeof title === 'string' ? title : undefined;
  return (
    <Tag id={id} aria-label={label} className={cx('rounded-lg border border-line bg-surface shadow-card min-w-0 flex flex-col', className)}>
      {(title || actions || to) && (
        <div className="flex flex-wrap items-start justify-between gap-x-3 gap-y-2 border-b border-line px-4 py-2.5 min-h-[44px]">
          <div className="min-w-0 flex-1 basis-44">
            {title && <h2 className="text-[13px] font-semibold text-fg leading-5">{title}</h2>}
            {subtitle && <div className="text-xs text-fg-subtle leading-4 mt-0.5">{subtitle}</div>}
          </div>
          <div className="flex flex-wrap items-center gap-2 shrink-0">
            {actions}
            {to && (
              <Link to={to} className="inline-flex items-center gap-0.5 text-xs text-fg-muted hover:text-accent" aria-label={`${toLabel ?? 'Open'}${label ? `: ${label}` : ''}`}>
                {toLabel ?? 'Open'}<ArrowUpRight size={13} aria-hidden />
              </Link>)}
          </div>
        </div>)}
      <div className={cx(padded && 'p-4', 'flex-1 min-w-0', bodyClassName)}>{children}</div>
      {footer && <div className="border-t border-line px-4 py-2 text-xs text-fg-subtle">{footer}</div>}
    </Tag>
  );
};

/** Key figure. `value` null → "—" with an explicit reason, never a fabricated 0. */
export const Kpi: React.FC<{
  label: string; value: React.ReactNode; unit?: string; hint?: React.ReactNode; tone?: Tone; to?: string; className?: string;
}> = ({ label, value, unit, hint, tone, to, className }) => {
  const body = (
    <>
      <div className="text-2xs font-medium uppercase tracking-wider text-fg-subtle">{label}</div>
      <div className={cx('mt-1 flex items-baseline gap-1 text-[22px] font-semibold leading-7 tabular-nums', tone ? TONE_TEXT[tone] : 'text-fg')}>
        {value ?? '—'}{unit && <span className="text-xs font-normal text-fg-muted">{unit}</span>}
      </div>
      {hint && <div className="mt-0.5 text-xs text-fg-muted leading-4">{hint}</div>}
    </>
  );
  const cls = cx('block rounded-md border border-line bg-surface-2 px-3 py-2.5 min-w-0', to && 'hover:border-line-strong hover:bg-surface-3 transition-colors', className);
  return to ? <Link to={to} className={cls}>{body}</Link> : <div className={cls}>{body}</div>;
};

/** Callout. Use for limitations, caveats and safety statements. */
export const Notice: React.FC<{ tone?: Tone; title?: React.ReactNode; children: React.ReactNode; className?: string; icon?: LucideIcon | null }> = (
  { tone = 'info', title, children, className, icon },
) => {
  const Icon = icon === null ? null : icon ?? TONE_ICON[tone] ?? Info;
  return (
    <div role={tone === 'critical' ? 'alert' : 'note'} className={cx('flex gap-2.5 rounded-md border px-3 py-2.5 text-[13px] leading-5', TONE_CLASS[tone], className)}>
      {Icon && <Icon size={16} className="mt-0.5 shrink-0" aria-hidden />}
      <div className="min-w-0 text-fg">{title && <div className="font-semibold">{title}</div>}<div className={title ? 'text-fg-muted' : ''}>{children}</div></div>
    </div>
  );
};

/** Labelled key/value list for detail panels. */
export const DescList: React.FC<{ items: [React.ReactNode, React.ReactNode][]; className?: string; cols?: 1 | 2 }> = ({ items, className, cols = 1 }) => (
  <dl className={cx('grid gap-x-6 gap-y-2 text-[13px]', cols === 2 ? 'sm:grid-cols-2' : '', className)}>
    {items.map(([k, v], i) => (
      <div key={i} className="min-w-0">
        <dt className="text-2xs font-medium uppercase tracking-wider text-fg-subtle">{k}</dt>
        <dd className="mt-0.5 text-fg break-words">{v ?? '—'}</dd>
      </div>))}
  </dl>
);

export const Divider: React.FC<{ className?: string }> = ({ className }) => <hr className={cx('border-line', className)} />;
