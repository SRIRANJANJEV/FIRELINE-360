/* Dialog, dropdown menu, tabs and toasts. All keyboard accessible (Escape closes, focus is trapped and restored). */
import React, { createContext, useCallback, useContext, useEffect, useId, useLayoutEffect, useRef, useState } from 'react';
import { X } from 'lucide-react';
import { IconButton, StatusPill, TONE_ICON, TONE_TEXT, Tone, cx } from './primitives';

const FOCUSABLE = 'a[href],button:not([disabled]),input:not([disabled]),select:not([disabled]),textarea:not([disabled]),[tabindex]:not([tabindex="-1"])';

/** Trap Tab inside `ref` while active; restore focus to the opener on close. */
export function useFocusTrap(ref: React.RefObject<HTMLElement | null>, active: boolean, onEscape?: () => void) {
  useLayoutEffect(() => {
    if (!active || !ref.current) return undefined;
    const opener = document.activeElement as HTMLElement | null;
    const el = ref.current;
    const first = el.querySelector<HTMLElement>('[data-autofocus]') ?? el.querySelector<HTMLElement>(FOCUSABLE) ?? el;
    first.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') { e.stopPropagation(); onEscape?.(); return; }
      if (e.key !== 'Tab') return;
      const items = Array.from(el.querySelectorAll<HTMLElement>(FOCUSABLE)).filter((x) => x.offsetParent !== null);
      if (!items.length) return;
      const [a, b] = [items[0], items[items.length - 1]];
      if (e.shiftKey && document.activeElement === a) { e.preventDefault(); b.focus(); }
      else if (!e.shiftKey && document.activeElement === b) { e.preventDefault(); a.focus(); }
    };
    el.addEventListener('keydown', onKey);
    return () => { el.removeEventListener('keydown', onKey); opener?.focus?.(); };
  }, [active, ref, onEscape]);
}

export const Dialog: React.FC<{
  open: boolean; onClose: () => void; title: React.ReactNode; description?: React.ReactNode; children?: React.ReactNode; footer?: React.ReactNode;
  size?: 'sm' | 'md' | 'lg'; tone?: Tone;
}> = ({ open, onClose, title, description, children, footer, size = 'md', tone }) => {
  const ref = useRef<HTMLDivElement>(null);
  const id = useId();
  useFocusTrap(ref, open, onClose);
  if (!open) return null;
  const Icon = tone ? TONE_ICON[tone] : undefined;
  return (
    <div className="fixed inset-0 z-[1200] flex items-end sm:items-center justify-center p-0 sm:p-4" role="presentation">
      <div className="absolute inset-0 bg-[var(--overlay)]" onClick={onClose} aria-hidden />
      <div ref={ref} role="dialog" aria-modal="true" aria-labelledby={`${id}-t`} aria-describedby={description ? `${id}-d` : undefined}
        className={cx('fl-in relative w-full rounded-t-xl sm:rounded-xl border border-line bg-surface shadow-pop flex flex-col max-h-[90vh]',
          size === 'sm' ? 'sm:max-w-md' : size === 'lg' ? 'sm:max-w-3xl' : 'sm:max-w-xl')}>
        <div className="flex items-start gap-3 border-b border-line px-5 py-3.5">
          {Icon && <Icon size={18} className={cx('mt-0.5 shrink-0', tone && TONE_TEXT[tone])} aria-hidden />}
          <div className="min-w-0 flex-1">
            <h2 id={`${id}-t`} className="text-[15px] font-semibold text-fg">{title}</h2>
            {description && <p id={`${id}-d`} className="mt-0.5 text-xs text-fg-muted">{description}</p>}
          </div>
          <IconButton label="Close dialog" icon={X} size="sm" onClick={onClose} />
        </div>
        {children && <div className="overflow-y-auto px-5 py-4 text-[13px]">{children}</div>}
        {footer && <div className="flex flex-wrap justify-end gap-2 border-t border-line px-5 py-3">{footer}</div>}
      </div>
    </div>
  );
};

/* ---------------------------------------------------------------- dropdown menu ------------------------------- */
export const Menu: React.FC<{ trigger: (p: { open: boolean; toggle: () => void; id: string }) => React.ReactNode; children: (close: () => void) => React.ReactNode;
  align?: 'left' | 'right'; width?: string }> = ({ trigger, children, align = 'right', width = 'w-64' }) => {
  const [open, setOpen] = useState(false);
  const wrap = useRef<HTMLDivElement>(null);
  const pop = useRef<HTMLDivElement>(null);
  const id = useId();
  const close = useCallback(() => setOpen(false), []);
  useFocusTrap(pop, open, close);
  useEffect(() => {
    if (!open) return undefined;
    const onDown = (e: MouseEvent) => { if (!wrap.current?.contains(e.target as Node)) setOpen(false); };
    document.addEventListener('mousedown', onDown);
    return () => document.removeEventListener('mousedown', onDown);
  }, [open]);
  return (
    <div ref={wrap} className="relative">
      {trigger({ open, toggle: () => setOpen((o) => !o), id })}
      {open && (
        <div ref={pop} id={id} role="menu" className={cx('fl-in absolute z-[1100] mt-1.5 rounded-lg border border-line bg-surface shadow-pop py-1', width,
          align === 'right' ? 'right-0' : 'left-0')}>
          {children(close)}
        </div>)}
    </div>
  );
};
export const MenuItem: React.FC<{ onSelect?: () => void; icon?: React.ElementType; children: React.ReactNode; danger?: boolean; as?: 'button' }> = (
  { onSelect, icon: Icon, children, danger },
) => (
  <button type="button" role="menuitem" onClick={onSelect}
    className={cx('flex w-full items-center gap-2.5 px-3 py-1.5 text-left text-[13px] hover:bg-surface-3 focus:bg-surface-3 focus:outline-none',
      danger ? 'text-critical' : 'text-fg')}>
    {Icon && <Icon size={15} className={danger ? '' : 'text-fg-muted'} aria-hidden />}{children}
  </button>
);

/* ---------------------------------------------------------------- tabs ---------------------------------------- */
export function Tabs<T extends string>({ value, onChange, tabs, label, className }: {
  value: T; onChange: (v: T) => void; tabs: { value: T; label: React.ReactNode; badge?: React.ReactNode }[]; label: string; className?: string;
}) {
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  const onKey = (e: React.KeyboardEvent, i: number) => {
    const n = tabs.length;
    const j = e.key === 'ArrowRight' ? (i + 1) % n : e.key === 'ArrowLeft' ? (i - 1 + n) % n : e.key === 'Home' ? 0 : e.key === 'End' ? n - 1 : -1;
    if (j < 0) return;
    e.preventDefault(); onChange(tabs[j].value); refs.current[j]?.focus();
  };
  return (
    <div role="tablist" aria-label={label} className={cx('flex gap-1 overflow-x-auto overflow-y-hidden border-b border-line', className)}>
      {tabs.map((t, i) => {
        const active = t.value === value;
        return (
          <button key={t.value} ref={(el) => { refs.current[i] = el; }} role="tab" type="button" aria-selected={active} tabIndex={active ? 0 : -1}
            onClick={() => onChange(t.value)} onKeyDown={(e) => onKey(e, i)}
            className={cx('-mb-px inline-flex items-center gap-1.5 whitespace-nowrap border-b-2 px-3 py-2 text-[13px] font-medium transition-colors',
              active ? 'border-accent text-fg' : 'border-transparent text-fg-muted hover:text-fg')}>
            {t.label}{t.badge}
          </button>);
      })}
    </div>
  );
}

/* ---------------------------------------------------------------- toasts -------------------------------------- */
interface ToastItem { id: number; tone: Tone; message: React.ReactNode }
const ToastCtx = createContext<(tone: Tone, message: React.ReactNode) => void>(() => undefined);
export const useToast = () => useContext(ToastCtx);

export const ToastProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [items, setItems] = useState<ToastItem[]>([]);
  const push = useCallback((tone: Tone, message: React.ReactNode) => {
    const id = Date.now() + Math.random();
    setItems((xs) => [...xs.slice(-3), { id, tone, message }]);
    setTimeout(() => setItems((xs) => xs.filter((x) => x.id !== id)), tone === 'critical' ? 9000 : 5000);
  }, []);
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="pointer-events-none fixed bottom-4 right-4 z-[1300] flex w-[min(380px,calc(100vw-2rem))] flex-col gap-2" aria-live="polite" role="status">
        {items.map((t) => (
          <div key={t.id} className="fl-in pointer-events-auto flex items-start gap-2 rounded-lg border border-line bg-surface p-3 shadow-pop text-[13px]">
            <StatusPill tone={t.tone}>{t.tone === 'critical' ? 'Error' : t.tone === 'success' ? 'Done' : 'Notice'}</StatusPill>
            <div className="min-w-0 flex-1 text-fg">{t.message}</div>
            <button type="button" aria-label="Dismiss notification" onClick={() => setItems((xs) => xs.filter((x) => x.id !== t.id))}
              className="text-fg-subtle hover:text-fg"><X size={14} /></button>
          </div>))}
      </div>
    </ToastCtx.Provider>
  );
};
