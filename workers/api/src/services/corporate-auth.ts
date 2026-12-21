import { createClient, type User } from '@supabase/supabase-js';

export interface AuthEnv {
  SUPABASE_URL: string;
  SUPABASE_ANON_KEY?: string;
  SUPABASE_AUTH_ANON_KEY?: string;
}

// Never accept a role from user_metadata or from a browser-supplied profile.
const ROLE_MAP: Record<string, string> = {
  REQUESTER: 'EMPLOYEE_RIDER', EMPLOYEE: 'EMPLOYEE_RIDER', EMPLOYEE_RIDER: 'EMPLOYEE_RIDER',
  PLANT_ADMIN: 'FLEET_ADMIN', FLEET_ADMIN: 'FLEET_ADMIN',
  SUPER_ADMIN: 'SUPER_ADMIN', PLANT_SUPERVISOR: 'PLANT_SUPERVISOR',
  DISPATCHER: 'DISPATCHER', FH_APPROVER: 'FH_APPROVER', UH_APPROVER: 'UH_APPROVER',
  FH_HR_ADMIN: 'FH_HR_ADMIN', DRIVER: 'DRIVER',
};

export function corporateRole(user: User): string | null {
  const role = String(user.app_metadata?.role || '').trim().toUpperCase();
  return Object.prototype.hasOwnProperty.call(ROLE_MAP, role) ? ROLE_MAP[role] : null;
}

function corporatePublicKey(env: AuthEnv): string {
  const key = env.SUPABASE_AUTH_ANON_KEY || env.SUPABASE_ANON_KEY;
  if (!env.SUPABASE_URL || !key) {
    throw new Error('Corporate authentication key is not configured.');
  }
  return key;
}

export function createCorporateAuthClient(env: AuthEnv) {
  // A distinct auth client avoids changing the database client's Authorization token.

  return createClient(env.SUPABASE_URL, corporatePublicKey(env), {
    auth: { persistSession: false, autoRefreshToken: false, detectSessionInUrl: false }
  });
}

// Forward the verified account token for employee data queries so existing RLS
// policies can enforce auth.uid() and site_id as well as the API's filters.
export function createCorporateDataClient(env: AuthEnv, token: string) {
  return createClient(env.SUPABASE_URL, corporatePublicKey(env), {
    auth: { persistSession: false, autoRefreshToken: false, detectSessionInUrl: false },
    global: { headers: { Authorization: 'Bearer ' + token } }
  });
}

export async function verifiedCorporateUser(request: Request, env: AuthEnv): Promise<User | null> {
  const auth = request.headers.get('Authorization') || '';
  if (!auth.startsWith('Bearer ')) return null;
  const token = auth.slice(7).trim();
  if (!token) return null;
  const { data, error } = await createCorporateAuthClient(env).auth.getUser(token);
  return error ? null : data.user;
}

export function corporateProfile(user: User, expiresAt: number, profile?: any, siteName?: string) {
  const role = corporateRole(user);
  const siteId = typeof user.app_metadata?.site_id === 'string' ? user.app_metadata.site_id : null;
  return {
    userId: user.id,
    fullName: profile?.full_name || user.user_metadata?.full_name || user.email || 'Employee',
    email: user.email || '',
    role,
    siteId,
    siteName: siteName || user.app_metadata?.site_name || 'Grasim GCD',
    employeeId: profile?.employee_id || user.app_metadata?.employee_id || '',
    department: profile?.department || user.app_metadata?.department || '',
    mobile: profile?.mobile_number || user.app_metadata?.mobile || '',
    expiresAt,
  };
}
