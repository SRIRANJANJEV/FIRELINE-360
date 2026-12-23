/* Form controls with labels, hints and accessible error messages. */
import React, { useId } from 'react';
import { cx } from './primitives';

const CONTROL = 'rounded-md border border-line-strong bg-surface-2 px-2.5 text-[13px] text-fg placeholder:text-fg-subtle '
  + 'transition-colors hover:border-fg-subtle focus:border-accent focus:outline-none focus-visible:outline-2 focus-visible:outline-accent '
  + 'disabled:opacity-60 disabled:cursor-not-allowed aria-[invalid=true]:border-critical-line';

/** Label + control + hint/error. Pass the control as a child; ids and aria wiring are added automatically. */
export const Field: React.FC<{ label: React.ReactNode; hint?: React.ReactNode; error?: string | null; required?: boolean; children: React.ReactElement;
  className?: string; inline?: boolean }> = ({ label, hint, error, required, children, className, inline }) => {
  const id = useId();
  const hintId = hint ? `${id}-hint` : undefined;
  const errId = error ? `${id}-err` : undefined;
  const child = React.cloneElement(children as React.ReactElement<Record<string, unknown>>, {
    id: (children.props as { id?: string }).id ?? id,
    'aria-describedby': [hintId, errId].filter(Boolean).join(' ') || undefined,
    'aria-invalid': error ? true : undefined,
    required: required ?? (children.props as { required?: boolean }).required,
  });
  return (
    <div className={cx(inline ? 'flex items-center gap-2' : 'flex flex-col gap-1', 'min-w-0', className)}>
      <label htmlFor={(children.props as { id?: string }).id ?? id} className="text-xs font-medium text-fg-muted">
        {label}{required && <span className="text-critical" aria-hidden> *</span>}
      </label>
      {child}
      {hint && !error && <div id={hintId} className="text-2xs text-fg-subtle">{hint}</div>}
      {error && <div id={errId} className="text-2xs text-critical" role="alert">{error}</div>}
    </div>
  );
};

/** Full width unless the caller sets a width (Tailwind cannot resolve two conflicting width classes by order). */
const width = (c?: string) => (/(^|\s)(w-|min-w-|max-w-|flex-1)/.test(c ?? '') ? '' : 'w-full');

export const Input = React.forwardRef<HTMLInputElement, React.InputHTMLAttributes<HTMLInputElement>>(({ className, ...p }, ref) => (
  <input ref={ref} className={cx(CONTROL, width(className), 'h-8', className)} {...p} />
));
Input.displayName = 'Input';

export const Select = React.forwardRef<HTMLSelectElement, React.SelectHTMLAttributes<HTMLSelectElement>>(({ className, children, ...p }, ref) => (
  <select ref={ref} className={cx(CONTROL, width(className), 'h-8 pr-7 cursor-pointer', className)} {...p}>{children}</select>
));
Select.displayName = 'Select';

export const Textarea = React.forwardRef<HTMLTextAreaElement, React.TextareaHTMLAttributes<HTMLTextAreaElement>>(({ className, ...p }, ref) => (
  <textarea ref={ref} className={cx(CONTROL, width(className), 'py-1.5 min-h-[72px]', className)} {...p} />
));
Textarea.displayName = 'Textarea';

export const Checkbox: React.FC<Omit<React.InputHTMLAttributes<HTMLInputElement>, 'type'> & { label: React.ReactNode; description?: React.ReactNode }> = (
  { label, description, className, ...p },
) => (
  <label className={cx('flex items-start gap-2 text-[13px] cursor-pointer select-none', p.disabled && 'opacity-60 cursor-not-allowed', className)}>
    <input type="checkbox" className="mt-0.5 h-3.5 w-3.5 rounded border-line-strong accent-[var(--accent)]" {...p} />
    <span className="min-w-0"><span className="text-fg">{label}</span>{description && <span className="block text-2xs text-fg-subtle">{description}</span>}</span>
  </label>
);

/** Segmented control (small set of mutually exclusive options, e.g. time ranges). */
export function Segmented<T extends string | number>({ value, onChange, options, label, size = 'md' }: {
  value: T; onChange: (v: T) => void; options: { value: T; label: React.ReactNode }[]; label: string; size?: 'sm' | 'md';
}) {
  return (
    <div role="radiogroup" aria-label={label} className="inline-flex rounded-md border border-line-strong bg-surface-2 p-0.5">
      {options.map((o) => {
        const active = o.value === value;
        return (
          <button key={String(o.value)} type="button" role="radio" aria-checked={active} onClick={() => onChange(o.value)}
            className={cx('rounded-[4px] font-medium transition-colors', size === 'sm' ? 'px-2 h-6 text-2xs' : 'px-2.5 h-7 text-xs',
              active ? 'bg-surface-3 text-fg shadow-card' : 'text-fg-muted hover:text-fg')}>
            {o.label}
          </button>);
      })}
    </div>
  );
}
