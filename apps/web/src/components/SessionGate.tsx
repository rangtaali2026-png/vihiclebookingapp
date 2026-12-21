'use client';

import { useEffect } from 'react';
import { usePathname, useRouter } from 'next/navigation';
import { homeForRole, useAuth } from '@/lib/auth-context';

// The website is a static Next.js export; middleware is not executed by Pages/Capacitor.
// This gate prevents protected page mounting before a local session is present.
// The Worker separately verifies access tokens on the request/booking API.
export default function SessionGate({ children }: { children: React.ReactNode }) {
  const { session } = useAuth();
  const path = (usePathname() || '/').replace(/\/$/, '') || '/';
  const router = useRouter();
  const publicPage = path === '/login' || ['/driver', '/board', '/track'].some(
    route => path === route || path.startsWith(route + '/')
  );
  let target: string | null = null;
  if (!publicPage) {
    if (!session) target = '/login';
    else if (path === '/') target = homeForRole(session.role);
    else if (session.role === 'EMPLOYEE_RIDER' && path !== '/book') target = '/book';
    else if (['FH_APPROVER', 'UH_APPROVER'].includes(session.role) && !['/approvals', '/reports'].includes(path)) target = '/approvals';
    else if (session.role === 'DRIVER') target = '/driver';
    else if (path.startsWith('/super-admin') && session.role !== 'SUPER_ADMIN') target = homeForRole(session.role);
    else if (path === '/book' && session.role !== 'EMPLOYEE_RIDER') target = homeForRole(session.role);
  } else if (path === '/login' && session) {
    target = homeForRole(session.role);
  }

  useEffect(() => {
    if (target && target !== path) router.replace(target);
  }, [target, path, router]);

  if (target) return <div className="session-loader"><span className="loading-dot" /> Opening your workspace…</div>;
  return <>{children}</>;
}
