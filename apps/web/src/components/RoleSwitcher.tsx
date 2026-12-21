'use client';
import { useAuth } from '@/lib/auth-context';
import { UserRound } from 'lucide-react';

const roleLabel: Record<string,string> = {
  SUPER_ADMIN: 'Super Admin', PLANT_SUPERVISOR: 'Plant Supervisor',
  FLEET_ADMIN: 'Fleet Admin', DISPATCHER: 'Ride Controller', FH_HR_ADMIN: 'HR / Admin',
  FH_APPROVER: 'Functional Head', UH_APPROVER: 'Unit Head',
  EMPLOYEE_RIDER: 'Employee', DRIVER: 'Driver',
};

export default function RoleSwitcher() {
  const { session } = useAuth();
  if (!session) return null;
  return (
    <div className="flex items-center gap-2 min-w-0" title={session.fullName + ' • ' + roleLabel[session.role]}>
      <div className="w-9 h-9 shrink-0 rounded-full bg-blue-50 text-blue-700 grid place-items-center"><UserRound className="w-4 h-4" /></div>
      <div className="hidden md:block min-w-0">
        <p className="text-xs font-bold truncate max-w-[145px] text-slate-900">{session.fullName}</p>
        <p className="text-[11px] text-slate-500">{roleLabel[session.role]}</p>
      </div>
    </div>
  );
}
