'use client';

import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import RoleSwitcher from './RoleSwitcher';
import { homeForRole, useAuth } from '@/lib/auth-context';
import { ClientBrand, PartnerBrand } from './Branding';
import { CarFront, CalendarDays, Layers, BarChart3, FileSpreadsheet, LogOut, ClipboardList, ShieldCheck, Settings, Truck } from 'lucide-react';

export default function AppNavbar() {
  const path = usePathname();
  const router = useRouter();
  const { session, logout } = useAuth();
  if (!session) return null;
  const employee = session.role === 'EMPLOYEE_RIDER';
  const approver = ['FH_APPROVER', 'UH_APPROVER'].includes(session.role);
  const navLinks = employee
    ? [{ href: '/book', label: 'Vehicle request', icon: ClipboardList }]
    : approver
      ? [{ href: '/approvals', label: 'Approvals', icon: ShieldCheck }, { href: '/reports', label: 'Reports', icon: FileSpreadsheet }]
      : [
        { href: '/dispatch', label: 'Dispatch', icon: CarFront },
        { href: '/bookings', label: 'Bookings', icon: CalendarDays },
        { href: '/fleet', label: 'Fleet', icon: Truck },
        { href: '/shifts', label: 'Shifts', icon: Layers },
        { href: '/analytics', label: 'Analytics', icon: BarChart3 },
        { href: '/audit', label: 'Audit', icon: FileSpreadsheet },
        { href: '/reports', label: 'Reports', icon: FileSpreadsheet },
        ...(session.role === 'SUPER_ADMIN' ? [{ href: '/super-admin/sites', label: 'Settings', icon: Settings }] : []),
      ];

  return (
    <header className="app-header">
      <div className="app-header-main">
        <div className="flex items-center gap-3 sm:gap-5 min-w-0">
          <Link href={homeForRole(session.role)} className="flex items-center gap-2.5 shrink-0">
            <span className="app-brand-icon"><CarFront className="w-5 h-5" /></span>
            <span className="text-lg tracking-tight font-extrabold text-slate-900">SmartDrive</span>
          </Link>
          <div className="hidden sm:block h-9 w-px bg-slate-200" />
          <ClientBrand compact />
        </div>
        <div className="flex items-center gap-3 sm:gap-5">
          <div className="header-partner"><PartnerBrand /></div>
          <RoleSwitcher />
          <button type="button" onClick={() => { logout(); router.replace('/login'); }} className="logout-button" aria-label="Sign out" title="Sign out"><LogOut className="w-4 h-4" /><span className="hidden sm:inline">Sign out</span></button>
        </div>
      </div>
      <nav className="app-nav" aria-label="Workspace navigation">
        {navLinks.map(({href, label, icon: Icon}) => (
          <Link key={href} href={href} className={`app-nav-link ${path === href || path?.startsWith(href + '/') ? 'active' : ''}`}>
            <Icon className="w-4 h-4 shrink-0" /> {label}
          </Link>
        ))}
      </nav>
    </header>
  );
}
