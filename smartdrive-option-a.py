#!/usr/bin/env python3
"""SmartDrive Option A: run from repository root. Defaults to validation only."""
import argparse
from datetime import datetime
from pathlib import Path
import shutil
import sys

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--apply', action='store_true', help='Write validated patch and create backups')
args = parser.parse_args()
root = Path.cwd()
changes = {}

def one(s, old, new, label):
    if s.count(old) != 1:
        raise SystemExit(f'Mismatch: {label}. Stopped before changing files.')
    return s.replace(old, new, 1)

def segment(s, a, b):
    if s.count(a) != 1 or s.count(b) != 1:
        raise SystemExit('Unexpected route markers. Stopped before changing files.')
    head, tail = s.split(a, 1)
    middle, tail = tail.split(b, 1)
    return head, a + middle, b + tail

# Worker: initialize DH as skipped and require verified identity for approval.
p = root / 'workers/api/src/index.ts'
s = p.read_text()
s = one(s, "dh_approval_status: 'PENDING',", "dh_approval_status: 'NOT_REQUIRED',", 'initial DH status')
s = one(s, 'Approval Matrix (Dept DH, FH, FH-HR/Admin, UH)', 'Approval Matrix (FH, UH, FH-HR/Admin)', 'config label')
head, part, tail = segment(s,
    '// PATCH /api/bookings/:id/approve (Strict Sequential Grasim GCD Approval)',
    '// PATCH /api/bookings/:id/cancel')
part = one(part, "stage: 'DH' | 'FH' | 'UH' | 'FH_HR_ADMIN';",
    "stage: 'FH' | 'UH' | 'FH_HR_ADMIN';", 'approval stage type')
part = one(part, """          const decision = body.decision || 'APPROVED';
          const stage = body.stage || 'FH_HR_ADMIN';""", """          const decision = body.decision;
          const stage = body.stage;
          const approver = await verifiedCorporateUser(request, env);
          if (!approver) return jsonResponse({ error: 'Please sign in to continue.' }, 401, corsHeaders);
          const role = corporateRole(approver);
          const siteId = approver.app_metadata?.site_id;
          const actorEmail = String(approver.email || '').trim().toLowerCase();
          if (!['FH', 'UH', 'FH_HR_ADMIN'].includes(stage) ||
              !['APPROVED', 'REJECTED'].includes(String(decision))) {
            return jsonResponse({ error: 'A valid approval stage and decision are required.' }, 400, corsHeaders);
          }
          const requiredRole = stage === 'FH' ? 'FH_APPROVER'
            : stage === 'UH' ? 'UH_APPROVER' : 'FH_HR_ADMIN';
          if (role !== requiredRole || typeof siteId !== 'string' || !siteId || !actorEmail) {
            return jsonResponse({ error: 'Your account is not authorized for this approval stage.' }, 403, corsHeaders);
          }
          const { data: membership, error: membershipError } = await supabase.from('site_users')
            .select('is_active').eq('user_id', approver.id).eq('site_id', siteId).maybeSingle();
          if (membershipError) return jsonResponse({ error: 'Could not verify plant account.' }, 500, corsHeaders);
          if (membership?.is_active === false) return jsonResponse({ error: 'Inactive account.' }, 403, corsHeaders);
          // Never trust caller-supplied approver identity.
          body.approver_email = actorEmail;
          body.approver_name = actorEmail;""", 'approval authentication')
part = one(part, """            .eq('id', bookingId)
            .single();

          if (fetchErr || !booking)""", """            .eq('id', bookingId)
            .eq('site_id', siteId)
            .single();

          if (fetchErr || !booking)""", 'approval site scope')
part = one(part, """          // Enforce assigned approver ownership check
          const actorEmail = body.approver_email ? String(body.approver_email).trim().toLowerCase() : '';
          if (stage === 'FH' && booking.assigned_fh_approver_email && actorEmail) {""", """          // Only pending requests and pending stages may be decided.
          if (booking.status !== 'PENDING') return jsonResponse({ error: 'This booking is no longer pending.' }, 409, corsHeaders);
          if (!isOutstation && stage !== 'FH_HR_ADMIN') {
            return jsonResponse({ error: 'Local trips require only FH-HR / Admin approval.' }, 400, corsHeaders);
          }
          const stageField = stage === 'FH' ? 'fh_approval_status'
            : stage === 'UH' ? 'uh_approval_status' : 'admin_hr_approval_status';
          if (booking[stageField] !== 'PENDING') return jsonResponse({ error: 'This approval stage is not pending.' }, 409, corsHeaders);
          if (stage === 'FH') {""", 'pending and assignment restriction')
part = one(part, "String(booking.assigned_fh_approver_email).trim().toLowerCase()", "String(booking.assigned_fh_approver_email || '').trim().toLowerCase()", 'FH assignment')
part = one(part, "if (stage === 'UH' && booking.assigned_uh_approver_email && actorEmail)", "if (stage === 'UH')", 'UH assignment required')
part = one(part, "String(booking.assigned_uh_approver_email).trim().toLowerCase()", "String(booking.assigned_uh_approver_email || '').trim().toLowerCase()", 'UH assignment')
part = one(part, """          const updates: any = { updated_at: new Date().toISOString() };
          if (stage === 'DH') updates.dh_approval_status = decision;""", """          const updates: any = { updated_at: new Date().toISOString() };""", 'remove DH mutation')
# Compare the previously read row version so competing approval calls cannot overwrite it.
start = part.index("          let { data: updated, error: upErr }")
end = part.index("          // Send stage update or rejection email", start)
part = part[:start] + """          const { data: updated, error: upErr } = await supabase
            .from('bookings')
            .update(updates)
            .eq('id', bookingId)
            .eq('site_id', siteId)
            .eq('status', 'PENDING')
            .eq(stageField, 'PENDING')
            .eq('updated_at', booking.updated_at)
            .select()
            .maybeSingle();

          if (upErr) return jsonResponse({ error: upErr.message }, 500, corsHeaders);
          if (!updated) return jsonResponse({ error: 'Booking changed. Refresh and try again.' }, 409, corsHeaders);

""" + part[end:]
part = one(part, """                    : stage === 'DH'
                    ? 'Department Head (DH)'
                    : 'FH-HR / Admin';""", """                    : 'FH-HR / Admin';""", 'approval notification label')
s = head + part + tail

# Restrict corporate booking lists by authenticated plant and assigned approval email.
s = one(s, """        if (siteId) query = query.eq('site_id', siteId);
        if (bookingRole === 'EMPLOYEE_RIDER') query = query.eq('requester_id', bookingUser!.id);
        else if (requesterId) query = query.eq('requester_id', requesterId);""", """        if (bookingRole !== 'SUPER_ADMIN') {
          const verifiedSite = bookingUser?.app_metadata?.site_id;
          if (typeof verifiedSite !== 'string' || !verifiedSite) return jsonResponse({ error: 'Plant assignment required.' }, 403, corsHeaders);
          if (siteId && siteId !== verifiedSite) return jsonResponse({ error: 'Cross-plant access denied.' }, 403, corsHeaders);
          query = query.eq('site_id', verifiedSite);
        } else if (siteId) query = query.eq('site_id', siteId);
        if (bookingRole === 'EMPLOYEE_RIDER') query = query.eq('requester_id', bookingUser!.id);
        else if (bookingRole === 'FH_APPROVER' || bookingRole === 'UH_APPROVER') {
          const email = String(bookingUser?.email || '').trim().toLowerCase();
          if (!email) return jsonResponse({ error: 'Verified email required.' }, 403, corsHeaders);
          query = query.eq(bookingRole === 'FH_APPROVER' ? 'assigned_fh_approver_email' : 'assigned_uh_approver_email', email);
        } else if (requesterId) query = query.eq('requester_id', requesterId);""", 'GET bookings tenant scope')

# Dispatcher cannot use Assign & Dispatch before HR approval or choose another tenant's assets.
head, part, tail = segment(s, '// PATCH /api/dispatch/:id/assign', '// PATCH /api/dispatch/:id/complete')
part = one(part, """        // Update booking allotment""", """        const dispatcher = await verifiedCorporateUser(request, env);
        if (!dispatcher) return jsonResponse({ error: 'Please sign in to continue.' }, 401, corsHeaders);
        const role = corporateRole(dispatcher);
        const siteId = dispatcher.app_metadata?.site_id;
        if (!role || !['DISPATCHER', 'FH_HR_ADMIN', 'FLEET_ADMIN'].includes(role) ||
            typeof siteId !== 'string' || !siteId) {
          return jsonResponse({ error: 'Plant dispatch access required.' }, 403, corsHeaders);
        }
        if (status !== 'DISPATCHED') return jsonResponse({ error: 'Invalid dispatch status.' }, 400, corsHeaders);
        const { data: existing, error: existingError } = await supabase.from('bookings')
          .select('*').eq('id', bookingId).eq('site_id', siteId).maybeSingle();
        if (existingError) return jsonResponse({ error: 'Could not verify booking.' }, 500, corsHeaders);
        if (!existing) return jsonResponse({ error: 'Booking not found.' }, 404, corsHeaders);
        const outstation = Boolean(existing.is_outstation ||
          (existing.destination_location && !String(existing.destination_location).toLowerCase().includes('bharuch')));
        if (existing.status !== 'APPROVED' ||
            existing.admin_hr_approval_status !== 'APPROVED' ||
            (outstation && (existing.fh_approval_status !== 'APPROVED' || existing.uh_approval_status !== 'APPROVED'))) {
          return jsonResponse({ error: 'Complete all required approvals before dispatch.' }, 409, corsHeaders);
        }
        const [vehicleCheck, driverCheck] = await Promise.all([
          supabase.from('vehicles').select('id').eq('id', vehicle_id).eq('site_id', siteId).maybeSingle(),
          supabase.from('drivers').select('id').eq('id', driver_id).eq('site_id', siteId).maybeSingle()
        ]);
        if (vehicleCheck.error || driverCheck.error || !vehicleCheck.data || !driverCheck.data) {
          return jsonResponse({ error: 'Select vehicle and driver from this plant.' }, 400, corsHeaders);
        }

        // Update booking allotment""", 'dispatch prerequisites')
part = one(part, """          .eq('id', bookingId)
          .select()
          .single();

        if (bookingErr) throw bookingErr;""", """          .eq('id', bookingId)
          .eq('site_id', siteId)
          .eq('status', 'APPROVED')
          .eq('admin_hr_approval_status', 'APPROVED')
          .eq('updated_at', existing.updated_at)
          .select()
          .maybeSingle();

        if (bookingErr) throw bookingErr;
        if (!updatedBooking) return jsonResponse({ error: 'Booking changed. Refresh and try again.' }, 409, corsHeaders);""", 'conditional dispatch mutation')
s = head + part + tail
changes[p] = s

# Employee form: remove DH step, make FH/UH cards appear only for outstation.
p = root / 'apps/web/src/app/book/page.tsx'
s = p.read_text()
for a,b,label in [
    ("['Dept. DH Approval', 'Functional Head (FH) Approval',", "['Functional Head (FH) Approval',", 'outstation chain'),
    ("['Dept. DH Approval', 'FH-HR/Admin Confirmation']", "['FH-HR/Admin Confirmation']", 'local chain'),
    ('Routed to Dept. DH & Admin Team for first-come-first-serve cab allotment.', 'Routed to FH-HR / Admin for approval and subsequent cab allotment.', 'success copy'),
    ('LOCAL (Within Bharuch): Dept. DH & Admin Approval', 'LOCAL (Within Bharuch): FH-HR / Admin Approval', 'local badge'),
    ("""              <div className="grid grid-cols-1 sm:grid-cols-4 gap-3 text-xs">
                <div className="p-3 rounded-xl border border-blue-200 bg-blue-50/50">
                  <span className="block text-[10px] font-bold uppercase text-blue-600">Step 1</span>
                  <span className="font-black text-slate-900">Dept. DH Approval</span>
                  <span className="block text-[11px] text-slate-500 mt-0.5">Required for all requests</span>
                </div>""",
     """              <div className={`grid grid-cols-1 ${isOutstation ? 'sm:grid-cols-3' : ''} gap-3 text-xs`}>
                {isOutstation && <>""", 'remove DH card'),
    ('Step 2 (Outstation)', 'Step 1 (Outstation)', 'FH step'),
    ('Step 3 (Outstation)', 'Step 2 (Outstation)', 'UH step'),
    ("""                <div className="p-3 rounded-xl border border-emerald-200 bg-emerald-50/50">
                  <span className="block text-[10px] font-bold uppercase text-emerald-700">Final Step</span>""",
     """                </>}
                <div className="p-3 rounded-xl border border-emerald-200 bg-emerald-50/50">
                  <span className="block text-[10px] font-bold uppercase text-emerald-700">{isOutstation ? 'Step 3' : 'Step 1'}</span>""", 'final step'),
]:
    s = one(s,a,b,label)
changes[p] = s

# Dispatch frontend: HR role alone sees approval actions; assignment only after approval.
p = root / 'apps/web/src/app/dispatch/page.tsx'
s = p.read_text()
s = one(s, "import { fetchApi } from '@/lib/api';", "import { fetchApi } from '@/lib/api';\nimport { useAuth } from '@/lib/auth-context';", 'dispatch auth import')
s = one(s, "type DispatchBooking = Booking & {", "type DispatchBooking = Booking & {\n  admin_hr_approval_status?: string | null;", 'approval status type')
s = one(s, "export default function DispatchPage() {", """export default function DispatchPage() {
  const { session } = useAuth();
  const canApproveHr = session?.role === 'FH_HR_ADMIN';
  const canDispatch = ['FH_HR_ADMIN', 'DISPATCHER', 'FLEET_ADMIN'].includes(session?.role || '');""", 'dispatch permissions')
s = one(s, """                        {(b.status === 'PENDING' || b.status === 'APPROVED') && (
                          <button""", """                        {canDispatch && b.status === 'APPROVED' && b.admin_hr_approval_status === 'APPROVED' && (
                          <button""", 'dispatch button')
s = one(s, """                        {(b.status === 'PENDING' || b.status === 'APPROVED') && (
                          <div className="mt-2 pt-2 border-t border-slate-100 space-y-1.5 text-left">""", """                        {canApproveHr && b.status === 'PENDING' && b.admin_hr_approval_status === 'PENDING' && (
                          <div className="mt-2 pt-2 border-t border-slate-100 space-y-1.5 text-left">""", 'HR action')
s = one(s, """    return isReadyOrActiveForDispatch(b);
  });""", """    if (!canApproveHr && b.status === 'PENDING') return false;
    return isReadyOrActiveForDispatch(b);
  });""", 'hide unapproved bookings from ride controller')
changes[p] = s

# Preserve historical DH report records; display HR as final authority when present.
p = root / 'apps/web/src/app/reports/page.tsx'
s = p.read_text()
s = one(s, """        b.uh_approval_status === 'APPROVED'
          ? 'UH'
          : b.fh_approval_status === 'APPROVED'
          ? 'FH'
          : b.dh_approval_status === 'APPROVED'
          ? 'DH'
          : b.admin_hr_approval_status === 'APPROVED'
          ? 'HR'""", """        b.admin_hr_approval_status === 'APPROVED'
          ? 'HR'
          : b.uh_approval_status === 'APPROVED'
          ? 'UH'
          : b.fh_approval_status === 'APPROVED'
          ? 'FH'
          : b.dh_approval_status === 'APPROVED'
          ? 'DH'""", 'report authority')
changes[p] = s

for p in changes:
    print(('READY: ' if not args.apply else 'PATCH: ') + str(p.relative_to(root)))
if not args.apply:
    print('Validation passed. Run again with --apply to write changes.')
    sys.exit(0)
backup = Path.home() / ('smartdrive-option-a-backup-' + datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
for p in changes:
    dst = backup / p.relative_to(root)
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(p, dst)
for p,s in changes.items():
    p.write_text(s)
print('Applied. Backups:', backup)
