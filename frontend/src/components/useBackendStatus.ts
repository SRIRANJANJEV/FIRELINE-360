import { useEffect, useState } from 'react';
import { platformService } from '../api/services/platform.service';

export interface BackendStatus {
  state: 'checking' | 'online' | 'degraded' | 'offline';
  checkedAt: Date | null;
}

/** Polls /api/health so connection indicators reflect the real backend state. */
export function useBackendStatus(intervalMs = 30000): BackendStatus {
  const [status, setStatus] = useState<BackendStatus>({ state: 'checking', checkedAt: null });
  useEffect(() => {
    let cancelled = false;
    const check = async () => {
      try {
        const h = await platformService.health();
        if (!cancelled) setStatus({ state: h.status === 'healthy' ? 'online' : 'degraded', checkedAt: new Date() });
      } catch {
        if (!cancelled) setStatus({ state: 'offline', checkedAt: new Date() });
      }
    };
    check();
    const id = setInterval(check, intervalMs);
    return () => { cancelled = true; clearInterval(id); };
  }, [intervalMs]);
  return status;
}
