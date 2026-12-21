# SmartDrive — Grasim GCD UI & Employee Portal Update

## What's included

- Redesigned responsive employee/staff login page with an original industrial-fleet image and the supplied **Aditya Birla Cellulosic Fibres** and **Spandan IT Peripherals** logos (original WebP bytes).
- Shared branded navigation, role label, and sign-out. The existing corporate dashboards and approval pages remain in place.
- `/book` is now the employee's protected Vehicle Request Form. The root URL serves as a role-based entry point.
- Existing local/outstation fields, guest and self travel, traveler roster, field visibility, approval chain and submission are retained. The personal status view now uses the signed-in account rather than asking for a mobile number and ID.
- Unified login/session state, real Supabase password verification, and bearer-token handling. No demo-password bypass when the API is unavailable. Employee submissions/booking list/status requests require a verified token, and new bookings use the verified requester ID and site.
- Demo Access Credentials includes the existing employee email/password. The demo approver presets now use sandbox-only addresses rather than real email addresses. The demo buttons populate the form but still require authentic provisioned accounts.

## Development or sandbox test

From the repository root, use the package manager specified in package.json:

```sh
pnpm install --frozen-lockfile
```

Set `NEXT_PUBLIC_API_BASE_URL` in `apps/web/.env.local` to the sandbox Worker URL. To show the demo credential selector, set:

```ini
NEXT_PUBLIC_SHOW_DEMO_CREDENTIALS=true
```

In development the demo list defaults to visible; in a production build it defaults to hidden. Use a sandbox for demos and do not enable the demo list on a live corporate site.

### Provision the employee and staff test accounts

Prerequisites: sandbox Supabase project, existing site record, existing booking tables, and the Worker variables/secrets. The Worker needs `SUPABASE_URL` and `SUPABASE_ANON_KEY` (a valid Supabase Auth API key). Existing database access still needs the appropriate database permissions. The Worker must be deployed before using the new UI.

The optional script creates confirmed test accounts through the Supabase admin API. It explicitly requires sandbox opt-in and does not update pre-existing accounts. Do not enter the service-role key into frontend configuration or commit it.

```sh
# From the monorepo root; set the values securely in your local shell first.
export SUPABASE_URL='https://YOUR-SANDBOX.supabase.co'
export DEMO_SITE_ID='YOUR-SANDBOX-SITE-UUID'
export ENABLE_SANDBOX_DEMO=yes
read -rsp 'Sandbox service-role key: ' SUPABASE_SERVICE_ROLE_KEY; echo
export SUPABASE_SERVICE_ROLE_KEY
pnpm --filter @plant-transit/api-worker exec node scripts/provision-demo.mjs
unset SUPABASE_SERVICE_ROLE_KEY
```

Employee demo user:

| Field | Value |
|---|---|
| Email | employee@grasim.local |
| Password | Emp@2026 |
| App metadata role | EMPLOYEE_RIDER (REQUESTER and EMPLOYEE aliases also supported) |
| App metadata site_id | Valid sandbox site UUID |
| Redirect | /book |

For live accounts use Supabase Auth to create an account and set **administrator-managed app_metadata** for their role and site_id. Supported roles include SUPER_ADMIN, PLANT_ADMIN/FLEET_ADMIN, PLANT_SUPERVISOR, DISPATCHER, FH_APPROVER, UH_APPROVER, FH_HR_ADMIN, REQUESTER/EMPLOYEE/EMPLOYEE_RIDER. The role must never be taken from user-editable metadata. Optional site_users profiles prefill employee details. Active Supabase accounts with no configured site cannot make an employee booking.

The existing `public.users` directory must contain the correct FH/UH approver records for outstation trips (configure sandbox emails so tests cannot notify real staff). The script attempts to register sandbox approvers; if the deployed table schema differs, add them through the access list manually. Keep notification gateways disabled in sandbox testing.

## Deploy

1. Review the Worker changes and configure the test Supabase project. Deploy to a staging Worker first.
2. Deploy the Worker from `workers/api` with your normal Wrangler configuration/secret management.
3. Build the web app after configuring its environment variables:
   ```sh
   pnpm --filter @plant-transit/web build
   ```
4. Deploy `apps/web/out` to Cloudflare Pages. For Android, rerun the Capacitor sync and regenerate the APK; the original APK bundled under public/downloads has not been rebuilt.
5. Verify employee login, requester data, local and outstation approval, allotment, and tracking against the staging database. Disable demo credentials for production and rotate any historical preset passwords.

## Important implementation notes

- The existing project uses a static export, so the old Next.js middleware was not suitable for Cloudflare Pages. The new client gate prevents protected page mounting and the Worker independently validates tokens for employee booking creation and tracking.
- Sessions expire at the Supabase token expiry; sign in again when expired. There is no refresh-token storage or risk of a browser role-switch granting a server role.
- Previously submitted rows with a null/unrelated requester_id will not automatically appear in the new signed-in account's history. Migrate legacy records only after verifying ownership.
- Existing legacy Worker routes outside this booking/auth scope still need a full authorization and tenant isolation review before production. Do not treat a frontend route gate as a substitute for server-side authorization.
- No live database, notifications, deployment or APK publishing was performed.

## Automated UI smoke test and previews

The static Next export can be tested without touching live plant data. Install Python Playwright with its Chromium runtime (or set CHROMIUM_EXECUTABLE to an installed compatible Chromium), build against a mock endpoint, then run:

```sh
NEXT_PUBLIC_SHOW_DEMO_CREDENTIALS=true NEXT_PUBLIC_API_BASE_URL=http://localhost:8081 pnpm --filter @plant-transit/web build
python tests/smoke_ui.py
```

The test intercepts API requests and checks no-session redirect, demo credential selection, invalid password handling, employee redirect, requester prefill, authenticated submit, personal status, role routing, refresh, mobile layout width and logout. It writes local screenshots to docs/previews by default. This is a UI/integration smoke test with a mock API, not a verification of the live Supabase schema or real email notifications.

The Worker entrypoint was also bundled using Wrangler dry-run. The existing full Worker typecheck has unrelated legacy errors in the unused route/middleware files (missing database type imports and dispatch code); those were not broadly rewritten in this change.
