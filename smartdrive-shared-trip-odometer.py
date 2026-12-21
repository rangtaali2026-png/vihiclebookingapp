#!/usr/bin/env python3
"""SmartDrive shared trip odometer patch. Dry-run unless --apply; run from repo root."""
from pathlib import Path
from datetime import datetime
import argparse, shutil, re

ap=argparse.ArgumentParser(description=__doc__)
ap.add_argument('--apply',action='store_true')
args=ap.parse_args()
root=Path.cwd()
changes={}
def one(s,a,b,label):
    if s.count(a)!=1: raise SystemExit(f'Code mismatch: {label}. No files modified.')
    return s.replace(a,b,1)
def between(s,a,b,new,label):
    if s.count(a)!=1 or s.count(b)!=1 or s.index(a)>=s.index(b):
        raise SystemExit(f'Code mismatch: {label}. No files modified.')
    return s[:s.index(a)]+new+s[s.index(b):]
def get(rel):
    p=root/rel
    if not p.is_file(): raise SystemExit(f'Missing {rel}. Run from repository root.')
    return p,p.read_text()

p,s=get('workers/api/src/index.ts')
if 'smartdrive_confirm_dispatch' not in s:
    raise SystemExit('Apply the prior Smart Vehicle Allotment patch first.')
a='      // POST /api/driver/login (Mobile Number + Password 12345)'
b='      // GET /api/bookings/track (Authenticated Employee Self-Service Status Tracker)'
s=between(s,a,b,r"""      // Driver mobile login backed by a dedicated Supabase Auth account.
      if (request.method==='POST' && path==='/api/driver/login') {
        const body=await request.json() as {mobile?:string;password?:string};
        const mobile=String(body.mobile||'').replace(/\D/g,'').slice(-10);
        const pass=String(body.password||'');
        if(mobile.length!==10 || !pass)
          return jsonResponse({error:'Enter registered mobile and driver password.'},400,corsHeaders);
        const admin=smartdriveAdmin(env);
        const {data:rows,error}=await admin.from('drivers').select('id,site_id,name,mobile_number,license_number,is_active')
          .in('mobile_number',[mobile,'91'+mobile,'+91'+mobile]).eq('is_active',true).limit(2);
        if(error) throw error;
        if(rows?.length!==1) return jsonResponse({error:'Invalid driver mobile or password.'},401,corsHeaders);
        const d=rows[0];
        const auth=createCorporateAuthClient(env);
        const {data,error:loginError}=await auth.auth.signInWithPassword({email:'driver-'+d.id+'@smartdrive.local',password:pass});
        if(loginError || !data.user || !data.session || corporateRole(data.user)!=='DRIVER'
          || data.user.app_metadata?.driver_id!==d.id || data.user.app_metadata?.site_id!==d.site_id)
          return jsonResponse({error:'Invalid driver mobile or password.'},401,corsHeaders);
        return jsonResponse({success:true,driver:d,token:data.session.access_token,expires_at:data.session.expires_at},200,corsHeaders);
      }

      // Authenticate the driver for every trip read or mutation. Never trust a submitted driver ID.
      const driverAction=path.match(/^\/api\/bookings\/([0-9a-f-]{36})\/(send-otp|verify-otp|start-trip|end-trip)$/i);
      if ((request.method==='GET' && path==='/api/driver/trips') ||
          (request.method==='POST' && driverAction)) {
        const actor=await verifiedCorporateUser(request,env);
        if(!actor || corporateRole(actor)!=='DRIVER')
          return jsonResponse({error:'Driver session expired or missing. Sign in again.'},401,corsHeaders);
        const site=actor.app_metadata?.site_id,driverId=actor.app_metadata?.driver_id;
        if(typeof site!=='string'||typeof driverId!=='string')
          return jsonResponse({error:'Driver account is not linked to fleet inventory.'},403,corsHeaders);
        const admin=smartdriveAdmin(env);
        const {data:driver,error:driverError}=await admin.from('drivers').select('id,is_active').eq('id',driverId).eq('site_id',site).maybeSingle();
        if(driverError || !driver?.is_active) return jsonResponse({error:'Driver account is inactive or invalid.'},403,corsHeaders);

        if(request.method==='GET') {
          // Deliberately omit boarding_otp: only the employee should see their challenge.
          const {data,error}=await admin.from('bookings').select('id,booking_reference,employee_name,employee_id,mobile,employee_phone,origin_location,destination_location,passenger_count,status,otp_sent_at,passenger_onboarded_at,trip_started_at,start_odometer_km,scheduled_start_time,allotted_vehicle_id,shared_trip_id,vehicles!bookings_allotted_vehicle_id_fkey(id,registration_number,model),smartdrive_shared_trips(id,state,booking_count,passenger_count,route_notes,trip_started_at,start_odometer_km)')
            .eq('site_id',site).eq('allotted_driver_id',driverId).in('status',['DISPATCHED','IN_PROGRESS'].filter(status=>status==='DISPATCHED'||true))
            .order('scheduled_start_time',{ascending:true}).limit(200);
          // DISPATCHED plus trip_started_at also supports deployments with no IN_PROGRESS enum label.
          if(error) throw error;
          return jsonResponse({success:true,trips:data||[]},200,corsHeaders);
        }
        if(!driverAction) return jsonResponse({error:'Invalid action.'},400,corsHeaders);
        const body=await request.json().catch(()=>({})) as any;
        const action=({'send-otp':'send','verify-otp':'verify','start-trip':'start','end-trip':'end'} as Record<string,string>)[driverAction[2].toLowerCase()];
        let otp:string|null=null;
        let odo:number|null=null;
        if(action==='send') {
          // Rejection sampling eliminates modulo bias.
          const buf=new Uint32Array(1);
          do { crypto.getRandomValues(buf); } while(buf[0]>=4294800000);
          otp=String(100000+(buf[0]%900000));
        } else if(action==='verify') {
          otp=String(body.otp||'').trim();
          if(!/^\d{6}$/.test(otp)) return jsonResponse({error:'Enter the six-digit boarding OTP.'},400,corsHeaders);
        } else {
          const raw=action==='start'?body.start_odometer_km:body.end_odometer_km;
          if(typeof raw!=='number'||!Number.isFinite(raw)||raw<0||raw>99999999||Math.abs(raw*100-Math.round(raw*100))>0.00001)
            return jsonResponse({error:'Enter a valid odometer reading (up to two decimal places).'},400,corsHeaders);
          odo=raw;
        }
        const {data,error}=await admin.rpc('smartdrive_driver_action',{
          p_actor_id:actor.id,p_booking_id:driverAction[1],p_action:action,p_otp:otp,p_odometer:odo
        });
        if(error) return jsonResponse({error:error.code==='42501'?'This trip is not assigned to your driver account.':error.message},error.code==='42501'?403:409,corsHeaders);
        if(data?.error) return jsonResponse({error:data.error},409,corsHeaders);
        return jsonResponse(data||{success:true},200,corsHeaders);
      }

""",'driver API routes')
# Deliberately avoid casting an unavailable enum label by excluding the terminal/non-active statuses.
s=s.replace(".in('status',['DISPATCHED','IN_PROGRESS'].filter(status=>status==='DISPATCHED'||true))", ".not('status','in','(PENDING,APPROVED,COMPLETED,CANCELLED,REJECTED)')")
# Block the old one-booking controller completion path for a shared physical trip.
a="        const {data:booking,error}=await admin.from('bookings').update({status:'COMPLETED',updated_at:new Date().toISOString()})"
s=one(s,a,"""        const {data:target,error:targetError}=await admin.from('bookings').select('shared_trip_id').eq('id',path.split('/')[3]).eq('site_id',site).maybeSingle();
        if(targetError) throw targetError;
        if(target?.shared_trip_id) return jsonResponse({error:'The assigned driver must close the physical trip using the final odometer.'},409,corsHeaders);
"""+a,'prevent individual controller completion')
# Do not turn intentional zero distance on pooled member bookings into random distance.
old="b.billed_distance_km || Math.round((Math.random() * 25 + 15) * 10) / 10"
if s.count(old)!=2: raise SystemExit('Code mismatch: distance report; no files modified.')
s=s.replace(old,"b.billed_distance_km ?? 0")
changes[p]=s

p,s=get('apps/web/src/lib/api.ts')
s=one(s,"response.status === 401 && token && !cleanPath.startsWith('/api/auth/')","response.status === 401 && token && !new Headers(options.headers).has('Authorization') && !cleanPath.startsWith('/api/driver/') && !cleanPath.startsWith('/api/auth/')",'separate driver session')
changes[p]=s

p,s=get('apps/web/src/app/driver/page.tsx')
s=one(s,'export default function DriverPortalPage() {', """function driverApi<T>(endpoint:string, options:RequestInit={}):Promise<T>{
  const token=typeof window==='undefined' ? null : sessionStorage.getItem('smartdrive_driver_token');
  if(!token) return Promise.reject(new Error('Driver session missing. Please sign in again.'));
  const headers=new Headers(options.headers);
  headers.set('Authorization','Bearer '+token);
  return fetchApi<T>(endpoint,{...options,headers});
}
const physicalKey=(b:any)=>b.shared_trip_id||b.id;
const physicalStart=(b:any)=>b.smartdrive_shared_trips?.trip_started_at||b.trip_started_at;
const physicalOdo=(b:any)=>Number(b.smartdrive_shared_trips?.start_odometer_km??b.start_odometer_km??0);

export default function DriverPortalPage() {""",'driver API helper')
s=one(s,"const saved = localStorage.getItem('driver_session');","const saved = sessionStorage.getItem('smartdrive_driver_session');\n      localStorage.removeItem('driver_session');",'restore dedicated driver session')
s=one(s,"if (parsed?.id) {","if (parsed?.id && sessionStorage.getItem('smartdrive_driver_token')) {",'require session token')
s=one(s,"const res = await fetchApi<{ driver: DriverSession }>", "const res = await fetchApi<{ driver: DriverSession; token: string }>",'driver token response')
s=one(s,"if (res?.driver) {","if (res?.driver && res.token) {",'validate login response')
s=one(s,"localStorage.setItem('driver_session', JSON.stringify(res.driver));","sessionStorage.setItem('smartdrive_driver_session', JSON.stringify(res.driver));\n          sessionStorage.setItem('smartdrive_driver_token',res.token);",'save driver token')
s=one(s,"const res = await fetchApi<{ trips?: any[] }>(", "const res = await driverApi<{ trips?: any[] }>(",'authenticated trip load')
s=one(s,"console.error('Failed to load driver trips:', err);","setTrips([]);\n      setBannerMsg({type:'err',text:err instanceof Error?err.message:'Unable to load trips. Sign in again.'});",'trip load error')
s=one(s,"await fetchApi(`/api/bookings/${bookingId}/send-otp`","await driverApi(`/api/bookings/${bookingId}/send-otp`",'authenticated send OTP')
s=one(s,"await fetchApi(`/api/bookings/${bookingId}/verify-otp`, {","const verified=await driverApi<{trip_started?:boolean}>(`/api/bookings/${bookingId}/verify-otp`, {",'authenticated verify OTP')
s=one(s,"text: 'OTP verified! Passenger is now ONBOARDED. Enter starting odometer (optional) and press Start Trip.'","text: verified.trip_started?'OTP verified. Passenger joined the running trip; no additional odometer needed.':'OTP verified. Enter the vehicle opening odometer once to start the trip.'",'boarding success')
s=between(s,"  const handleStartTrip = async (bookingId: string) => {","  const handleLogout = () => {",r"""  const handleStartTrip = async (bookingId:string) => {
    const booking=trips.find(t=>t.id===bookingId);
    if(!booking) return;
    const raw=startOdoInputs[physicalKey(booking)]||'';
    const odo=Number(raw);
    if(!raw.trim()||!Number.isFinite(odo)||odo<0){
      setBannerMsg({type:'err',text:'Enter the opening odometer reading.'});return;
    }
    setActionLoading(bookingId);setBannerMsg(null);
    try{
      const result=await driverApi<{start_odometer_km:number}>(`/api/bookings/${bookingId}/start-trip`,{
        method:'POST',body:JSON.stringify({start_odometer_km:odo})
      });
      setBannerMsg({type:'ok',text:`Vehicle trip started. Opening odometer: ${result.start_odometer_km} km. Verify later bookings without re-entering the meter.`});
      if(driver) await loadDriverTrips(driver.id);
    }catch(err:any){setBannerMsg({type:'err',text:err.message||'Failed to start trip'});}
    finally{setActionLoading(null);}
  };
  const handleEndTrip = async(booking:any)=>{
    const raw=endOdoInputs[physicalKey(booking)]||'';
    const endOdo=Number(raw), startOdo=physicalOdo(booking);
    if(!raw.trim()||!Number.isFinite(endOdo)||endOdo<startOdo){
      setBannerMsg({type:'err',text:'Enter a valid closing reading not less than the opening reading.'});return;
    }
    if(!window.confirm('Have all passengers reached their final drop-off? This closes the entire vehicle trip.')) return;
    setActionLoading(booking.id);setBannerMsg(null);
    try {
      const res=await driverApi<{billed_distance_km:number;booking_count:number;passenger_count:number}>(`/api/bookings/${booking.id}/end-trip`,{
        method:'POST',body:JSON.stringify({end_odometer_km:endOdo})
      });
      setCompletedSummary({booking_reference:booking.shared_trip_id?'Shared vehicle trip':booking.booking_reference,
        employee_name:`${res.booking_count} booking(s) / ${res.passenger_count} passenger(s)`,
        start_odometer_km:startOdo,end_odometer_km:endOdo,billed_distance_km:res.billed_distance_km});
      setBannerMsg({type:'ok',text:`Vehicle trip completed once. Total distance: ${res.billed_distance_km} km.`});
      if(driver) await loadDriverTrips(driver.id);
    }catch(err:any){setBannerMsg({type:'err',text:err.message||'Failed to close trip'});}
    finally{setActionLoading(null);}
  };

""".replace('\\`','`').replace('\\${','${'),'driver start/end handlers')
s=one(s,"localStorage.removeItem('driver_session');\n    }","localStorage.removeItem('driver_session');\n      sessionStorage.removeItem('smartdrive_driver_session');\n      sessionStorage.removeItem('smartdrive_driver_token');\n    }",'logout')
s=one(s,"placeholder=\"Enter your PIN\"","placeholder=\"Enter your assigned driver password\"",'driver password label')
# GPS: when switching to a later unboarded booking, continue using an already boarded booking in the same group.
s=one(s,"const currentTrip = trips.find((t) => t.id === selectedTripId) || trips[0];","const selected = trips.find((t) => t.id === selectedTripId) || trips[0];\n    const currentTrip = selected && (trips.find(t=>physicalKey(t)===physicalKey(selected)&&t.trip_started_at)||selected);",'GPS active booking')
s=one(s,"fetchApi(`/api/bookings/${currentTrip.id}/telemetry`,","driverApi(`/api/bookings/${currentTrip.id}/telemetry`,",'driver telemetry credentials')
s=one(s,"1. Select Passenger &amp; Assigned Trip ({trips.length})","1. Select booking for OTP ({trips.length})",'booking labels')
s=one(s,"const isOtpSent = Boolean(activeTrip.boarding_otp);","const isOtpSent = Boolean(activeTrip.otp_sent_at);",'do not expose OTP to driver')
s=one(s,"const isStarted = Boolean(activeTrip.trip_started_at || activeTrip.status === 'IN_PROGRESS');\n          const startOdoVal = Number(activeTrip.start_odometer_km || 0);\n          const enteredEndOdo = endOdoInputs[activeTrip.id];",
"""const isStarted = Boolean(physicalStart(activeTrip) || activeTrip.status === 'IN_PROGRESS');
          const startOdoVal = physicalOdo(activeTrip);
          const tripKey=physicalKey(activeTrip);
          const members=trips.filter(t=>physicalKey(t)===tripKey);
          const onboarded=members.filter(t=>t.passenger_onboarded_at);
          const allBoarded=members.length>0&&members.every(t=>t.passenger_onboarded_at);
          const pax=members.reduce((n,t)=>n+Number(t.passenger_count||1),0);
          const enteredEndOdo = endOdoInputs[tripKey];""",'shared trip display state')
anchor='              {/* Step 2: Send 6-Digit Boarding OTP */}'
s=one(s,anchor,"""              <div className="rounded-xl border border-blue-200 bg-blue-50 p-4 space-y-3">
                <h3 className="font-black text-sm text-slate-900">{activeTrip.shared_trip_id?'Shared vehicle trip':'Vehicle trip'} — {activeTrip.vehicles?.registration_number}</h3>
                <div className="grid grid-cols-2 gap-2 font-semibold">
                  <span>{onboarded.length}/{members.length} bookings verified</span><span>{pax} passengers</span>
                  <span>{isStarted?'Trip running':'Awaiting opening odometer'}</span>
                  <span>{isStarted?`Opening: ${startOdoVal} km`:'Opening: not recorded'}</span>
                </div>
                {activeTrip.smartdrive_shared_trips?.route_notes&&<p className="text-slate-600">Controller route: {activeTrip.smartdrive_shared_trips.route_notes}</p>}
                <div className="space-y-1">
                  {members.map(m=><div key={m.id} className="flex justify-between gap-2 text-slate-700"><span>{m.booking_reference} • {m.destination_location}</span><span className={m.passenger_onboarded_at?'text-emerald-700':'text-amber-700'}>{m.passenger_onboarded_at?'Verified':'OTP pending'}</span></div>)}
                </div>
              </div>

"""+anchor,'physical trip summary')
s=one(s,"4. Start Official Trip","4. Start Vehicle Trip — once",'start label')
s=one(s,"new Date(activeTrip.trip_started_at).toLocaleTimeString('en-IN')","new Date(physicalStart(activeTrip)).toLocaleTimeString('en-IN')",'shared start timestamp')
s=s.replace("Passenger verified and onboarded. Enter starting odometer & start trip.","First verified booking: record opening odometer once.")
s=s.replace("startOdoInputs[activeTrip.id]","startOdoInputs[tripKey]").replace("[activeTrip.id]: e.target.value }))\n                      }\n                      placeholder=\"Start Odo (km)\"","[tripKey]: e.target.value }))\n                      }\n                      placeholder=\"Start Odo (km)\"")
s=one(s,"5. End Trip &amp; Record Closing Odometer","5. Close Entire Vehicle Trip — once",'end label')
s=one(s,"? `Enter closing odometer reading (Start: ${startOdoVal} km) to auto-calculate trip distance.`","? allBoarded ? `Enter one closing reading after the last drop-off (opening: ${startOdoVal} km).` : 'Verify all active booking OTPs before closing the vehicle trip.'",'end guidance')
s=s.replace("endOdoInputs[activeTrip.id]","endOdoInputs[tripKey]").replace("[activeTrip.id]: e.target.value }))\n                        }\n                        placeholder={`Closing Odometer","[tripKey]: e.target.value }))\n                        }\n                        placeholder={`Closing Odometer")
s=one(s,"{isStarted && (\n                  <div className=\"flex flex-wrap items-center gap-2.5\">","{isStarted && allBoarded && (\n                  <div className=\"flex flex-wrap items-center gap-2.5\">",'closing only after all board')
s=one(s,"End Trip &amp; Submit Distance","End Vehicle Trip &amp; Submit Distance",'close label')
s=s.replace("actionLoading === activeTrip.id","actionLoading !== null")
changes[p]=s

p,s=get('apps/web/src/app/dispatch/page.tsx')
a="""                            <button
                              type="button"
                              onClick={() => handleCompleteTrip(b.id, b.booking_reference)}"""
s=one(s,a,"""                            {!b.shared_trip_id ? <button
                              type="button"
                              onClick={() => handleCompleteTrip(b.id, b.booking_reference)}""",'hide old complete control')
s=one(s,"""                              Complete Trip
                            </button>""","""                              Complete Trip
                            </button> : <span className="text-xs font-medium text-slate-500">Driver closes vehicle trip</span>}""",'controller status')
changes[p]=s

# Preserve an explicit zero on other shared member bookings in the interactive report.
p,s=get('apps/web/src/app/reports/page.tsx')
s=one(s,"b.billed_distance_km !== undefined && b.billed_distance_km !== null && Number(b.billed_distance_km) > 0","b.billed_distance_km !== undefined && b.billed_distance_km !== null",'report zero distance')
s=one(s,"'Total KM': totalKm || '',","'Total KM': b.shared_trip_id ? totalKm : totalKm || '',",'report shared zero')
s=one(s,"        b.purpose_of_travel || b.purpose,","        b.purpose_of_travel || b.purpose,\n        b.shared_trip_id ? 'Shared vehicle trip: '+b.shared_trip_id : '',",'report shared reference')
changes[p]=s
# Employee receipt shows physical ride distance, not apportioned legacy export value.
p,s=get('apps/web/src/app/book/page.tsx')
s=one(s,"Total Distance: {b.billed_distance_km || 0} km","{b.shared_trip_id ? 'Vehicle Distance' : 'Total Distance'}: {b.shared_trip_id && b.start_odometer_km != null && b.end_odometer_km != null ? Number((Number(b.end_odometer_km)-Number(b.start_odometer_km)).toFixed(2)) : (b.billed_distance_km || 0)} km",'employee physical mileage')
changes[p]=s

# Add a dedicated Auth-account provisioner, with no credentials printed or stored.
p=root/'workers/api/scripts/provision-driver-odometer.mjs'
if p.exists(): raise SystemExit('Driver provisioner already exists; no files modified.')
changes[p]=r"""import {createClient} from '@supabase/supabase-js';
const {SUPABASE_URL,SUPABASE_SERVICE_ROLE_KEY,DRIVER_SITE_ID,DRIVER_MOBILE,DRIVER_PASSWORD}=process.env;
if(!SUPABASE_URL||!SUPABASE_SERVICE_ROLE_KEY||!DRIVER_SITE_ID||!DRIVER_MOBILE||!DRIVER_PASSWORD||DRIVER_PASSWORD.length<12)
  throw new Error('Set Supabase URL/key, site ID, mobile and a password of at least 12 characters.');
const mobile=DRIVER_MOBILE.replace(/\D/g,'').slice(-10);
if(mobile.length!==10) throw new Error('Enter a valid 10 digit mobile.');
const admin=createClient(SUPABASE_URL,SUPABASE_SERVICE_ROLE_KEY,{auth:{persistSession:false,autoRefreshToken:false}});
const {data:drivers,error}=await admin.from('drivers').select('id,name,site_id,mobile_number').eq('site_id',DRIVER_SITE_ID).eq('is_active',true).in('mobile_number',[mobile,'91'+mobile,'+91'+mobile]);
if(error) throw error;
if(drivers?.length!==1) throw new Error('Active driver not uniquely found in this site.');
const d=drivers[0];
const {data,error:authError}=await admin.auth.admin.createUser({
  email:'driver-'+d.id+'@smartdrive.local',password:DRIVER_PASSWORD,email_confirm:true,
  app_metadata:{role:'DRIVER',site_id:d.site_id,driver_id:d.id},user_metadata:{full_name:d.name}
});
if(authError) throw new Error('Driver account not created: '+authError.message+' (existing account passwords are never reset by this script).');
console.log('Driver login provisioned for '+d.name+'; use registered mobile and the password entered.');
"""
# Ensure helper replacements applied; don't leave per-booking odometer input keys.
if "[activeTrip.id]: e.target.value }))" in changes[root/'apps/web/src/app/driver/page.tsx']:
    raise SystemExit('Code mismatch: shared odometer input keys. No files modified.')
for p in changes: print(f"Will {'update' if p.exists() else 'create'} {p.relative_to(root)}")
if not args.apply:
    print('Dry run passed. Re-run with --apply after database migration.')
else:
    backup=Path.home()/('smartdrive-odometer-backup-'+datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
    for p in changes:
        if p.exists():
            dest=backup/p.relative_to(root);dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,dest)
    for p,src in changes.items(): p.parent.mkdir(parents=True,exist_ok=True);p.write_text(src)
    print('Applied. Backup:',backup)
