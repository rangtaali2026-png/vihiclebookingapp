// Run only against an isolated Supabase sandbox. Never use public demo passwords
// in a live plant environment. This script does not modify existing users.
import { createClient } from '@supabase/supabase-js';

const { SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY, DEMO_SITE_ID, ENABLE_SANDBOX_DEMO } = process.env;
if (ENABLE_SANDBOX_DEMO !== 'yes' || !SUPABASE_URL || !SUPABASE_SERVICE_ROLE_KEY || !DEMO_SITE_ID) {
  console.error('Set ENABLE_SANDBOX_DEMO=yes, SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY and DEMO_SITE_ID for an isolated sandbox.');
  process.exit(1);
}
const client = createClient(SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY, {
  auth: { persistSession: false, autoRefreshToken: false }
});
const { data: site, error: siteError } = await client.from('sites').select('id,site_name').eq('id', DEMO_SITE_ID).maybeSingle();
if (siteError || !site) throw new Error('Choose a valid sandbox site ID.');
const demos = [
  ['employee@grasim.local', 'Emp@2026', 'EMPLOYEE_RIDER', 'Demo Employee'],
  ['superadmin@smartdrive.local', 'Admin@2026', 'SUPER_ADMIN', 'Demo Super Admin'],
  ['fleet.dahej@smartdrive.local', 'Fleet@2026', 'DISPATCHER', 'Demo Ride Controller'],
  ['fh@smartdrive.local', 'Approver@2026', 'FH_APPROVER', 'Demo Functional Head'],
  ['uh@smartdrive.local', 'Approver@2026', 'UH_APPROVER', 'Demo Unit Head'],
  ['hr@smartdrive.local', 'Approver@2026', 'FH_HR_ADMIN', 'Demo HR Admin'],
];
for (const [email, password, role, fullName] of demos) {
  const appMetadata = { role, site_id: role === 'SUPER_ADMIN' ? null : site.id, site_name: site.site_name };
  if (role === 'EMPLOYEE_RIDER') {
    appMetadata.employee_id = 'DEMO-001';
    appMetadata.department = 'Plant Operations';
  }
  const { data, error } = await client.auth.admin.createUser({
    email, password, email_confirm: true,
    app_metadata: appMetadata, user_metadata: { full_name: fullName },
  });
  if (error) {
    console.error(email + ': ' + error.message + ' (existing accounts are not modified).');
    process.exitCode = 1;
  } else {
    console.log('Created ' + email + ' (' + role + ')');
    // The existing requisition flow reads the public.users approver directory.
    // If that directory exists, register the test approvers without replacing records.
    if (role === 'FH_APPROVER' || role === 'UH_APPROVER') {
      const { error: directoryError } = await client.from('users').insert({
        id: data.user.id, full_name: fullName, email, role, department: 'Demo', is_active: true,
      });
      if (directoryError) console.warn('Approver directory: register ' + email + ' manually in the public.users access list.');
    }
  }
}
