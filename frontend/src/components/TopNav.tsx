import React, { useEffect, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { Activity, Bell, ChevronDown, KeyRound, LogOut, Menu as MenuIcon, Moon, Sun, UserCircle, WifiOff } from 'lucide-react';
import { BackendStatus } from './useBackendStatus';
import { useAuth } from '../auth/AuthContext';
import { ROLE_LABEL } from '../api/services/identity.service';
import { opsService } from '../api/services/operations.service';
import { useTheme } from './theme';
import { navFor } from '../navigation';
import { IconButton, Menu, MenuItem, StatusPill, Tone, cx } from '../design';

const STATE: Record<BackendStatus['state'], { text: string; tone: Tone }> = {
  checking: { text: 'Checking', tone: 'neutral' },
  online: { text: 'Online', tone: 'success' },
  degraded: { text: 'Degraded', tone: 'warning' },
  offline: { text: 'Unreachable', tone: 'critical' },
};

export function useOnline(): boolean {
  const [on, setOn] = useState(navigator.onLine);
  useEffect(() => {
    const a = () => setOn(true), b = () => setOn(false);
    window.addEventListener('online', a); window.addEventListener('offline', b);
    return () => { window.removeEventListener('online', a); window.removeEventListener('offline', b); };
  }, []);
  return on;
}

const initials = (name: string) => name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]?.toUpperCase()).join('') || '?';

const TopNav: React.FC<{ status: BackendStatus; onMenu?: () => void }> = ({ status, onMenu }) => {
  const s = STATE[status.state];
  const { user, logout, can } = useAuth();
  const { theme, toggle } = useTheme();
  const online = useOnline();
  const loc = useLocation();
  const nav = useNavigate();
  const here = navFor(loc.pathname);
  const [unread, setUnread] = useState<number | null>(null);
  useEffect(() => {
    if (!user) return undefined;
    let alive = true;
    const poll = () => { if (!document.hidden) opsService.alerts({ limit: 1 }).then((r) => alive && setUnread(r.unread)).catch(() => alive && setUnread(null)); };
    poll();
    const id = setInterval(poll, 60000);
    return () => { alive = false; clearInterval(id); };
  }, [user, loc.pathname === '/alerts']); // refresh the count after visiting the alert centre

  return (
    <header className="flex h-12 shrink-0 items-center justify-between gap-3 border-b border-line bg-surface px-3 md:px-5">
      <div className="flex min-w-0 items-center gap-2">
        {onMenu && <IconButton label="Open navigation" icon={MenuIcon} onClick={onMenu} className="md:hidden" />}
        {here && (
          <nav aria-label="Breadcrumb" className="flex min-w-0 items-center gap-1.5 text-[13px]">
            <span className="hidden text-fg-subtle sm:inline">{here.section}</span>
            <span className="hidden text-fg-subtle sm:inline" aria-hidden>/</span>
            <span className="truncate font-medium text-fg" aria-current="page">{here.name}</span>
          </nav>)}
      </div>

      <div className="flex items-center gap-1.5 md:gap-2">
        {!online && <StatusPill tone="warning" icon={WifiOff} size="sm">Offline</StatusPill>}
        <Link to={can('engine.read') ? '/system' : '#'} className="hidden md:inline-flex" aria-label={`Backend ${s.text}. Open system status`}
          title={status.checkedAt ? `API health last checked ${status.checkedAt.toLocaleTimeString()}` : undefined}>
          <StatusPill tone={s.tone} icon={Activity} size="sm">API {s.text.toLowerCase()}</StatusPill>
        </Link>
        <IconButton label={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`} icon={theme === 'dark' ? Sun : Moon} onClick={toggle} />
        {user && (
          <Link to="/alerts" className="relative inline-flex h-8 w-8 items-center justify-center rounded-md text-fg-muted hover:bg-surface-3 hover:text-fg"
            aria-label={`Alerts${unread ? `, ${unread} unread` : ''}`} title="Alerts">
            <Bell size={16} aria-hidden />
            {!!unread && (
              <span className="absolute -right-0.5 -top-0.5 min-w-[16px] rounded-full bg-critical px-1 text-center text-[10px] font-semibold leading-4 text-white"
                style={{ background: 'var(--critical-fg)', color: 'var(--surface)' }}>
                {unread > 99 ? '99+' : unread}
              </span>)}
          </Link>)}
        {user && (
          <Menu width="w-72" trigger={({ open, toggle: t, id }) => (
            <button type="button" onClick={t} aria-haspopup="menu" aria-expanded={open} aria-controls={open ? id : undefined} aria-label={`Account menu for ${user.display_name}`}
              className={cx('flex items-center gap-2 rounded-md py-1 pl-1 pr-1.5 hover:bg-surface-3', open && 'bg-surface-3')}>
              <span className="flex h-7 w-7 items-center justify-center rounded-full bg-surface-3 text-2xs font-semibold text-fg ring-1 ring-line-strong" aria-hidden>
                {initials(user.display_name)}</span>
              <span className="hidden text-left leading-tight lg:block">
                <span className="block max-w-[160px] truncate text-xs font-medium text-fg">{user.display_name}</span>
                <span className="block max-w-[160px] truncate text-2xs text-fg-subtle">{ROLE_LABEL[user.role]}</span>
              </span>
              <ChevronDown size={14} className="text-fg-subtle" aria-hidden />
              <span className="sr-only">Account menu</span>
            </button>)}>
            {(close) => (
              <>
                <div className="border-b border-line px-3 pb-2.5 pt-1.5">
                  <div className="truncate text-[13px] font-medium text-fg">{user.display_name}</div>
                  <div className="truncate text-xs text-fg-muted">{user.email}</div>
                  <div className="mt-1.5 flex flex-wrap gap-1">
                    <StatusPill tone="accent" icon={null}>{ROLE_LABEL[user.role]}</StatusPill>
                    <StatusPill tone="neutral" icon={null}>{user.organisation?.name ?? 'No organisation'}</StatusPill>
                  </div>
                </div>
                <div className="py-1">
                  <MenuItem icon={UserCircle} onSelect={() => { close(); nav('/account'); }}>My account & sessions</MenuItem>
                  <MenuItem icon={KeyRound} onSelect={() => { close(); nav('/roles'); }}>Roles & permissions</MenuItem>
                  {can('engine.read') && <MenuItem icon={Activity} onSelect={() => { close(); nav('/system'); }}>System status</MenuItem>}
                </div>
                <div className="border-t border-line py-1">
                  <MenuItem icon={LogOut} danger onSelect={() => { close(); logout(); }}>Sign out</MenuItem>
                </div>
              </>)}
          </Menu>)}
      </div>
    </header>
  );
};

export default TopNav;
