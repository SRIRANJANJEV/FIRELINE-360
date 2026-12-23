/** Primary product navigation, grouped by workflow. `perm` only hides links the user cannot use; the API enforces every
 *  permission independently and routes show a "not available to your role" page. */
import {
  Activity, AlertTriangle, BarChart3, Gauge, HeartPulse, Bell, Building2, CloudSun, Cpu, Database, FileText, Flame, History, KeyRound, LayoutDashboard, LucideIcon,
  Map, MessageSquare, RadioTower, Satellite, ScrollText, Shield, Smartphone, Thermometer, Truck, Users, Wind,
} from 'lucide-react';

export interface NavItem { name: string; path: string; perm?: string; icon: LucideIcon }
export interface NavSection { title: string; items: NavItem[] }

export const NAV_SECTIONS: NavSection[] = [
  { title: 'Overview', items: [
    { name: 'Command overview', path: '/dashboard', perm: 'engine.read', icon: LayoutDashboard },
    { name: 'Alerts', path: '/alerts', icon: Bell },
  ] },
  { title: 'Monitor', items: [
    { name: 'Operational map', path: '/map', perm: 'engine.read', icon: Map },
    { name: 'Satellite intelligence', path: '/intel/satellite', perm: 'engine.read', icon: Satellite },
    { name: 'Detection feed', path: '/fires', perm: 'engine.read', icon: AlertTriangle },
    { name: 'Conditions & trends', path: '/intel/environment', perm: 'engine.read', icon: CloudSun },
    { name: 'Weather', path: '/weather', perm: 'engine.read', icon: Thermometer },
    { name: 'NASA API Monitor', path: '/nasa-api-monitor', perm: 'engine.read', icon: RadioTower },
  ] },
  { title: 'Analyse', items: [
    { name: 'Risk intelligence', path: '/risk', perm: 'engine.read', icon: BarChart3 },
    { name: 'ML performance', path: '/ml-performance', perm: 'engine.read', icon: Gauge },
    { name: 'BLACKOUT simulation', path: '/blackout', perm: 'engine.read', icon: Wind },
    { name: 'Historical analysis', path: '/history', perm: 'engine.read', icon: History },
    { name: 'AI assistant', path: '/assistant', perm: 'assistant.use', icon: MessageSquare },
  ] },
  { title: 'Operate', items: [
    { name: 'Incidents', path: '/incidents', icon: Flame },
    { name: 'Resources', path: '/resources', perm: 'resources.read', icon: Truck },
    { name: 'Field mode', path: '/field', icon: Smartphone },
    { name: 'Reports', path: '/reports', perm: 'engine.read', icon: FileText },
  ] },
  { title: 'Platform', items: [
    { name: 'System health', path: '/system-health', perm: 'engine.read', icon: HeartPulse },
    { name: 'System status', path: '/system', perm: 'engine.read', icon: Activity },
    { name: 'Data sources', path: '/intel/sources', perm: 'engine.read', icon: Database },
    { name: 'Models & monitoring', path: '/intel/models', perm: 'engine.read', icon: Cpu },
    { name: 'Audit & platform', path: '/admin', perm: 'audit.read', icon: ScrollText },
    { name: 'Users', path: '/users', perm: 'users.read', icon: Users },
    { name: 'Organisations', path: '/orgs', icon: Building2 },
    { name: 'Roles & permissions', path: '/roles', icon: KeyRound },
  ] },
];

const EXTRA: Record<string, { name: string; section: string; icon: LucideIcon }> = {
  '/account': { name: 'My account', section: 'Account', icon: Shield },
};

/** Section + item for a path (longest-prefix match), used for the page title and breadcrumb in the top bar. */
export function navFor(pathname: string): { section: string; name: string; icon: LucideIcon } | null {
  let best: { section: string; name: string; icon: LucideIcon; len: number } | null = null;
  for (const s of NAV_SECTIONS) {
    for (const it of s.items) {
      if ((pathname === it.path || pathname.startsWith(`${it.path}/`)) && (!best || it.path.length > best.len)) {
        best = { section: s.title, name: it.name, icon: it.icon, len: it.path.length };
      }
    }
  }
  if (best) return best;
  const x = EXTRA[pathname];
  return x ? { ...x } : null;
}
