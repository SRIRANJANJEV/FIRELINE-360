import React, { useEffect, useRef } from 'react';
import { NavLink } from 'react-router-dom';
import { ChevronsLeft, ChevronsRight, X } from 'lucide-react';
import { NAV_SECTIONS } from '../navigation';
import { useAuth } from '../auth/AuthContext';
import { ROLE_LABEL } from '../api/services/identity.service';
import { cx, useFocusTrap } from '../design';
import { VERSION } from '../version';

export const Logo: React.FC<{ compact?: boolean }> = ({ compact }) => (
  <div className="flex items-center gap-2.5 min-w-0">
    <svg width="28" height="28" viewBox="0 0 32 32" aria-hidden className="shrink-0">
      <rect width="32" height="32" rx="7" fill="var(--accent)" />
      <path d="M16.6 5.5c.6 3.6-1.6 5.3-3.4 7.5-1.6 2-2.7 3.9-2.7 6.4a5.5 5.5 0 0 0 11 0c0-2.2-.9-3.9-2.2-5.4.1 1.6-.5 2.7-1.6 3.4.4-3.9-.5-8.6-1.1-11.9Z"
        fill="var(--accent-fg)" />
      <circle cx="16" cy="16" r="13" fill="none" stroke="var(--accent-fg)" strokeOpacity=".35" strokeWidth="1.3" strokeDasharray="2 3" />
    </svg>
    {!compact && (
      <div className="min-w-0 leading-tight">
        <div className="text-[13px] font-semibold tracking-wide text-fg">FIRELINE 360</div>
        <div className="text-2xs text-fg-subtle truncate">Wildfire intelligence</div>
      </div>)}
  </div>
);

interface SidebarProps {
  /** desktop rail mode (icons only) */
  collapsed: boolean;
  /** false on tablet widths, where the rail stays compact */
  canExpand?: boolean;
  onToggleCollapsed: () => void;
  /** mobile drawer */
  mobileOpen: boolean;
  onCloseMobile: () => void;
}

const NavList: React.FC<{ compact: boolean; onNavigate?: () => void }> = ({ compact, onNavigate }) => {
  const { can } = useAuth();
  return (
    <nav aria-label="Sections" className="flex-1 overflow-y-auto px-2 py-2">
      {NAV_SECTIONS.map((s) => ({ ...s, items: s.items.filter((it) => !it.perm || can(it.perm)) })).filter((s) => s.items.length > 0).map((section) => (
        <div key={section.title} className="mb-3">
          {compact ? <div className="mx-2 my-2 border-t border-line" aria-hidden />
            : <div className="px-2.5 pb-1 pt-1 text-2xs font-semibold uppercase tracking-wider text-fg-subtle">{section.title}</div>}
          <ul className="space-y-px">
            {section.items.map(({ name, path, icon: Icon }) => (
              <li key={path}>
                <NavLink to={path} onClick={onNavigate} title={compact ? name : undefined} aria-label={compact ? name : undefined}
                  className={({ isActive }) => cx('group relative flex items-center gap-2.5 rounded-md text-[13px] transition-colors',
                    compact ? 'h-9 justify-center' : 'h-8 px-2.5',
                    isActive ? 'bg-accent-soft text-fg font-medium' : 'text-fg-muted hover:bg-surface-3 hover:text-fg')}>
                  {({ isActive }) => (
                    <>
                      {isActive && <span className="absolute left-0 top-1.5 bottom-1.5 w-[3px] rounded-r bg-accent" aria-hidden />}
                      <Icon size={16} className={isActive ? 'text-accent' : ''} aria-hidden />
                      {!compact && <span className="truncate">{name}</span>}
                    </>)}
                </NavLink>
              </li>))}
          </ul>
        </div>))}
    </nav>
  );
};

const OrgFooter: React.FC<{ compact: boolean }> = ({ compact }) => {
  const { user } = useAuth();
  if (!user || compact) return null;
  return (
    <div className="border-t border-line px-3 py-2.5 text-2xs text-fg-subtle">
      <div className="truncate text-xs text-fg-muted" title={user.organisation?.name ?? ''}>{user.organisation?.name ?? 'No organisation'}</div>
      <div className="truncate">{ROLE_LABEL[user.role]} · v{VERSION}</div>
    </div>
  );
};

const Sidebar: React.FC<SidebarProps> = ({ collapsed, canExpand = true, onToggleCollapsed, mobileOpen, onCloseMobile }) => {
  const drawer = useRef<HTMLDivElement>(null);
  useFocusTrap(drawer, mobileOpen, onCloseMobile);
  useEffect(() => {
    if (!mobileOpen) return undefined;
    const prev = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => { document.body.style.overflow = prev; };
  }, [mobileOpen]);

  return (
    <>
      {/* desktop: persistent, collapsible rail */}
      <aside aria-label="Main navigation"
        className={cx('hidden md:flex shrink-0 h-full flex-col border-r border-line bg-surface transition-[width] duration-150', collapsed ? 'w-[60px]' : 'w-[232px]')}>
        <div className={cx('flex h-12 items-center border-b border-line', collapsed ? 'justify-center' : 'px-3 justify-between')}>
          <Logo compact={collapsed} />
        </div>
        <NavList compact={collapsed} />
        <OrgFooter compact={collapsed} />
        {canExpand && <button type="button" onClick={onToggleCollapsed} aria-label={collapsed ? 'Expand navigation' : 'Collapse navigation'} aria-expanded={!collapsed}
          className="flex h-9 items-center justify-center gap-2 border-t border-line text-xs text-fg-subtle hover:bg-surface-3 hover:text-fg">
          {collapsed ? <ChevronsRight size={15} /> : <><ChevronsLeft size={15} /> Collapse</>}
        </button>}
      </aside>

      {/* mobile: overlay drawer */}
      {mobileOpen && (
        <div className="md:hidden fixed inset-0 z-[1150]" role="presentation">
          <div className="absolute inset-0 bg-[var(--overlay)]" onClick={onCloseMobile} aria-hidden />
          <div ref={drawer} role="dialog" aria-modal="true" aria-label="Navigation"
            className="fl-in absolute inset-y-0 left-0 flex w-[272px] max-w-[85vw] flex-col border-r border-line bg-surface shadow-pop">
            <div className="flex h-12 items-center justify-between border-b border-line px-3">
              <Logo />
              <button type="button" onClick={onCloseMobile} aria-label="Close navigation" className="rounded-md p-1.5 text-fg-muted hover:bg-surface-3"><X size={18} /></button>
            </div>
            <NavList compact={false} onNavigate={onCloseMobile} />
            <OrgFooter compact={false} />
          </div>
        </div>)}
    </>
  );
};

export default Sidebar;
