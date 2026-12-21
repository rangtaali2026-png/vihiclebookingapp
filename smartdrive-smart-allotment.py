#!/usr/bin/env python3
"""SmartDrive route pooling patch. Run from repo root. Dry-run unless --apply."""
from pathlib import Path
from datetime import datetime
import argparse
import shutil
import re

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--apply', action='store_true')
args = parser.parse_args()
root = Path.cwd()
changes = {}
def one(s, a, b, label):
    if s.count(a) != 1:
        raise SystemExit(f'Code mismatch: {label}; no files changed.')
    return s.replace(a,b,1)
def slice_between(s,a,b,new,label):
    if s.count(a)!=1 or s.count(b)!=1 or s.index(a)>s.index(b):
        raise SystemExit(f'Code mismatch: {label}; no files changed.')
    return s[:s.index(a)]+new+s[s.index(b):]
def stored_classification(s, obj, label):
    # Treat a stored boolean as authoritative; legacy NULL falls back to text heuristic.
    pattern = rf"{obj}\.is_outstation \|\|\s*\({obj}\.destination_location && !String\({obj}\.destination_location\)\.toLowerCase\(\)\.includes\('bharuch'\)\)(?: \|\|\s*\({obj}\.drop_location && !String\({obj}\.drop_location\)\.toLowerCase\(\)\.includes\('bharuch'\)\))?"
    out,n=re.subn(pattern,lambda m:f"(typeof {obj}.is_outstation === 'boolean' ? {obj}.is_outstation : ({m.group(0)}))",s)
    if not n: raise SystemExit(f'Code mismatch: {label}; no files changed.')
    return out

p=root/'workers/api/src/index.ts'; s=p.read_text()
# Service-only client for the new master and atomic RPC, not the browser.
anchor='// Helper function to dispatch SMS / WhatsApp notification and log'
s=one(s,anchor,"""function smartdriveAdmin(env: Env) {
  const key = (env as any).SUPABASE_SERVICE_ROLE_KEY;
  if (!env.SUPABASE_URL || !key) throw new Error('SmartDrive requires the server-side service-role key.');
  return createClient(env.SUPABASE_URL, key, { auth: { persistSession: false, autoRefreshToken: false } });
}

"""+anchor,'admin client')
anchor='      // PATCH /api/dispatch/:id/assign'
local_routes="""      // Approved locality master (site-scoped).
      if (path === '/api/local-areas' && ['GET','POST','PATCH'].includes(request.method)) {
        const actor = await verifiedCorporateUser(request, env);
        if (!actor) return jsonResponse({ error: 'Please sign in.' }, 401, corsHeaders);
        const role = corporateRole(actor);
        const site = actor.app_metadata?.site_id;
        if (!role || role === 'DRIVER' || typeof site !== 'string' || !site) return jsonResponse({ error: 'Plant access required.' }, 403, corsHeaders);
        const admin = smartdriveAdmin(env);
        const { data: member, error: memberError } = await admin.from('site_users').select('is_active').eq('site_id',site).eq('user_id',actor.id).maybeSingle();
        if (memberError || member?.is_active === false) return jsonResponse({ error: 'Plant membership unavailable or inactive.' }, 403, corsHeaders);
        if (request.method === 'GET') {
          let q = admin.from('smartdrive_local_areas').select('id,area_name,kind,corridor,is_active').eq('site_id',site).order('area_name');
          if (!['FH_HR_ADMIN','FLEET_ADMIN'].includes(role)) q=q.eq('is_active',true);
          const { data,error }=await q;
          if (error) throw error;
          return jsonResponse({ areas:data || [] },200,corsHeaders);
        }
        if (!['FH_HR_ADMIN','FLEET_ADMIN'].includes(role)) return jsonResponse({error:'Locality administrator required.'},403,corsHeaders);
        const body=await request.json() as any;
        if (request.method==='PATCH') {
          if (typeof body.id!=='string' || typeof body.is_active!=='boolean') return jsonResponse({error:'Invalid locality update.'},400,corsHeaders);
          const {data,error}=await admin.from('smartdrive_local_areas').update({is_active:body.is_active}).eq('id',body.id).eq('site_id',site).select('id').maybeSingle();
          if(error) throw error;
          if(!data) return jsonResponse({error:'Locality not found.'},404,corsHeaders);
          return jsonResponse({success:true},200,corsHeaders);
        }
        const name=String(body.area_name||'').trim();
        const corridor=String(body.corridor||'').trim().toUpperCase();
        if(!name || name.length>80 || !/^[A-Z0-9_-]{1,40}$/.test(corridor) || !['PLANT','LOCAL'].includes(body.kind))
          return jsonResponse({error:'Enter an approved locality, type and corridor code.'},400,corsHeaders);
        const {data,error}=await admin.from('smartdrive_local_areas').insert({site_id:site,area_name:name,kind:body.kind,corridor}).select().single();
        if(error) return jsonResponse({error:error.message},409,corsHeaders);
        return jsonResponse({area:data},201,corsHeaders);
      }

"""
s=one(s,anchor,local_routes+anchor,'locality route')
# Replace current single assignment path with group RPC; notifications are per booking, after commit.
a='      // PATCH /api/dispatch/:id/assign'; b='      // PATCH /api/dispatch/:id/complete'
assignment="""      // PATCH /api/dispatch/:id/assign (atomic single or pooled trip).
      if (request.method === 'PATCH' && path.startsWith('/api/dispatch/') && path.endsWith('/assign')) {
        const actor=await verifiedCorporateUser(request,env);
        if(!actor) return jsonResponse({error:'Please sign in.'},401,corsHeaders);
        const role=corporateRole(actor), site=actor.app_metadata?.site_id;
        if(!role || !['FH_HR_ADMIN','DISPATCHER','FLEET_ADMIN'].includes(role) || typeof site!=='string' || !site)
          return jsonResponse({error:'Plant dispatch access required.'},403,corsHeaders);
        const bookingId=path.split('/')[3];
        const body=await request.json() as any;
        const ids=Array.isArray(body.booking_ids)?body.booking_ids:[bookingId];
        if(!ids.includes(bookingId) || !ids.length || ids.length>52 || ids.some((x:any)=>typeof x!=='string') ||
           !body.vehicle_id || !body.driver_id || (body.status && body.status!=='DISPATCHED'))
          return jsonResponse({error:'Invalid dispatch selection.'},400,corsHeaders);
        const admin=smartdriveAdmin(env);
        const {data:tripId,error}=await admin.rpc('smartdrive_confirm_dispatch',{
          p_site_id:site,p_actor_id:actor.id,p_booking_ids:ids,p_vehicle_id:body.vehicle_id,p_driver_id:body.driver_id,
          p_route_reviewed:body.route_reviewed===true,p_route_notes:String(body.route_notes||'').trim().slice(0,2000)||null
        });
        if(error) return jsonResponse({error:error.message},409,corsHeaders);
        // Dispatch is already committed; notification failures must never cause a duplicate retry.
        const {data:rows,error:readError}=await admin.from('bookings')
          .select('*, booking_passengers(*), vehicles!bookings_allotted_vehicle_id_fkey(*), drivers!bookings_allotted_driver_id_fkey(*)')
          .eq('site_id',site).eq('shared_trip_id',tripId);
        if(readError) console.error('Committed trip notification lookup failed',tripId,readError.message);
        for(const row of rows||[]) {
          try {
            if(env.NOTIFICATION_QUEUE && row.booking_passengers?.length) await env.NOTIFICATION_QUEUE.send({
              booking:row,vehicle:row.vehicles,driver:row.drivers,passengers:row.booking_passengers
            });
          } catch(err) { console.error('Committed trip notification enqueue failed',tripId); }
        }
        return jsonResponse({success:true,trip_id:tripId,booking:rows?.find((r:any)=>r.id===bookingId),message:'Dispatch confirmed.'},200,corsHeaders);
      }

"""
s=slice_between(s,a,b,assignment,'assignment route')
# Complete endpoint: scope to verified dispatch staff, only dispatched bookings. DB trigger handles all grouped releases.
a='      // PATCH /api/dispatch/:id/complete'
b='      // ==========================================\n      // DISPATCH: VERIFY PASSENGER BOARDING'
complete="""      // PATCH /api/dispatch/:id/complete
      if(request.method==='PATCH' && path.startsWith('/api/dispatch/') && path.endsWith('/complete')) {
        const actor=await verifiedCorporateUser(request,env);
        if(!actor) return jsonResponse({error:'Please sign in.'},401,corsHeaders);
        const role=corporateRole(actor),site=actor.app_metadata?.site_id;
        if(!role || !['FH_HR_ADMIN','DISPATCHER','FLEET_ADMIN'].includes(role) || typeof site!=='string' || !site)
          return jsonResponse({error:'Plant dispatch access required.'},403,corsHeaders);
        const admin=smartdriveAdmin(env);
        const {data:member,error:memberError}=await admin.from('site_users').select('is_active').eq('site_id',site).eq('user_id',actor.id).maybeSingle();
        if(memberError || member?.is_active===false) return jsonResponse({error:'Inactive or unverifiable plant account.'},403,corsHeaders);
        const {data:booking,error}=await admin.from('bookings').update({status:'COMPLETED',updated_at:new Date().toISOString()})
          .eq('id',path.split('/')[3]).eq('site_id',site).eq('status','DISPATCHED').select().maybeSingle();
        if(error) throw error;
        if(!booking) return jsonResponse({error:'Dispatched booking not found.'},409,corsHeaders);
        if(!booking.shared_trip_id && booking.allotted_driver_id) {
          // Legacy single trip; database guard prevents premature release.
          await admin.from('drivers').update({duty_status:'AVAILABLE'}).eq('id',booking.allotted_driver_id).eq('site_id',site).eq('duty_status','ON_TRIP');
        }
        return jsonResponse({success:true,booking,message:'Booking completed. Shared driver released after the final rider.'},200,corsHeaders);
      }

"""
s=slice_between(s,a,b,complete,'completion route')
s=stored_classification(s,'booking','approval stored classification')
s=one(s,"""          const isOutstation = Boolean(
            (destLoc && !String(destLoc).toLowerCase().includes('bharuch'))
          );""","""          const areaIds=[body.pickup_area_id,body.drop_area_id].filter(Boolean);
          const admin=smartdriveAdmin(env);
          let areas:any[]=[];
          if(areaIds.length) {
            const {data,error}=await admin.from('smartdrive_local_areas').select('id,area_name').eq('site_id',trustedSiteId).eq('is_active',true).in('id',areaIds);
            if(error) throw error;
            areas=data||[];
          }
          const pickupArea=areas.find(a=>a.id===body.pickup_area_id);
          const dropArea=areas.find(a=>a.id===body.drop_area_id);
          if((body.pickup_area_id&&!pickupArea)||(body.drop_area_id&&!dropArea)) return jsonResponse({error:'Select an active approved locality.'},400,corsHeaders);
          const isOutstation=!(pickupArea&&dropArea);
          if(isOutstation&&(!String(body.assigned_fh_approver_email||'').trim()||!String(body.assigned_uh_approver_email||'').trim()))
            return jsonResponse({error:'Select functional and unit head approvers for outstation travel.'},400,corsHeaders);
          const displayAddress=(area:any,address:string)=>area&&area.area_name.toLowerCase()!==address.trim().toLowerCase()?area.area_name+': '+address:address;""",'employee classification')
# Modify only the Grasim POST route, preserve user's schedule patch.
head, mid=s.split('      // POST /api/bookings (Grasim GCD Vehicle Request Form)',1)
mid,tail=mid.split('      // GET /api/bookings?site_id=...&requester_id=...',1)
mid=one(mid,"booking_type: 'PRIVATE',","""booking_type: body.booking_type === 'SHARED' ? 'SHARED' : 'PRIVATE',
            pickup_area_id: pickupArea?.id || null,
            drop_area_id: dropArea?.id || null,""",'sharing persistence')
mid=one(mid,"origin_location: originLoc,\n            destination_location: destLoc,","origin_location: displayAddress(pickupArea, originLoc),\n            destination_location: displayAddress(dropArea, destLoc),",'address labels')
mid=one(mid,"body.assigned_fh_approver_email || (isOutstation ? 'rangtaali2026@gmail.com' : null)","isOutstation ? String(body.assigned_fh_approver_email).trim().toLowerCase() : null",'FH email')
mid=one(mid,"body.assigned_uh_approver_email || (isOutstation ? 'dvmungara@gmail.com' : null)","isOutstation ? String(body.assigned_uh_approver_email).trim().toLowerCase() : null",'UH email')
s=head+'      // POST /api/bookings (Grasim GCD Vehicle Request Form)'+mid+'      // GET /api/bookings?site_id=...&requester_id=...'+tail
s=one(s,".update({ status: 'AVAILABLE', current_odometer_km: endOdo })",".update({ current_odometer_km: endOdo })",'preserve vehicle inventory status')
changes[p]=s

# Employee form: select approved locality independently from street/society, explicitly opt into sharing.
p=root/'apps/web/src/app/book/page.tsx';s=p.read_text()
anchor="  const [travelDate, setTravelDate] = useState(todayStr);"
s=one(s,anchor,"""  const [localAreas,setLocalAreas]=useState<{id:string;area_name:string;kind:string;is_active:boolean}[]>([]);
  const [localAreaError,setLocalAreaError]=useState('');
  const [pickupAreaId,setPickupAreaId]=useState('');
  const [dropAreaId,setDropAreaId]=useState('');
  const [bookingType,setBookingType]=useState<'PRIVATE'|'SHARED'>('PRIVATE');
  useEffect(()=>{
    fetchApi<{areas:any[]}>('/api/local-areas').then(r=>{
      const areas=(r.areas||[]).filter(a=>a.is_active);
      setLocalAreas(areas);
      const gate=areas.find(a=>a.area_name==='Bharuch Plant Gate 1');
      if(gate) setPickupAreaId(gate.id);
    }).catch(()=>setLocalAreaError('Approved localities could not be loaded. Please refresh before submitting.'));
  },[]);
"""+anchor,'local area state')
a='  // Outstation Detection (Outside Bharuch -> Mandatory FH + UH Approval)'
b='  // 24-Hour Advance Notice Check'
s=slice_between(s,a,b,"""  // Both endpoints must be selected from the approved locality master.
  const isOutstation=!(pickupAreaId && dropAreaId);

""",'approval classification')
s=one(s,"    if (submittedRef) return;","    if (submittedRef) return;\n    if(localAreaError) { alert(localAreaError); return; }",'location fetch validation')
s=one(s,"        is_outstation: isOutstation,","""        is_outstation: isOutstation,
        pickup_area_id: pickupAreaId || null,
        drop_area_id: dropAreaId || null,
        booking_type: bookingType,""",'local payload')
anchor='            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-xs">\n              {enabledFields.pickup_location && ('
s=one(s,anchor,"""            <div className="rounded-xl border border-blue-200 bg-blue-50 p-4 space-y-3 text-xs">
              <div className="font-bold text-blue-900">Travel area and sharing preference</div>
              {localAreaError && <p className="text-red-700">{localAreaError}</p>}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <label className="font-semibold text-slate-700">Pickup locality
                  <select className="block w-full mt-1 rounded-lg border border-slate-300 p-2 bg-white" value={pickupAreaId} onChange={e=>{
                    setPickupAreaId(e.target.value); const a=localAreas.find(x=>x.id===e.target.value); if(a)setPickupLocation(a.area_name);
                  }}>
                    <option value="">Outside approved areas / not listed</option>
                    {localAreas.map(a=><option key={a.id} value={a.id}>{a.area_name}</option>)}
                  </select>
                </label>
                <label className="font-semibold text-slate-700">Drop locality
                  <select className="block w-full mt-1 rounded-lg border border-slate-300 p-2 bg-white" value={dropAreaId} onChange={e=>{
                    setDropAreaId(e.target.value); const a=localAreas.find(x=>x.id===e.target.value); if(a)setDropLocation(a.area_name);
                  }}>
                    <option value="">Outside approved areas / not listed</option>
                    {localAreas.map(a=><option key={a.id} value={a.id}>{a.area_name}</option>)}
                  </select>
                </label>
              </div>
              <p className="text-slate-600">Choose the actual approved locality, then type the exact society, gate or landmark in the fields below. An unlisted endpoint requires FH and UH approval until the administrator adds the area.</p>
              <label className="font-semibold text-slate-700 block">Booking preference
                <select className="block w-full mt-1 rounded-lg border border-slate-300 p-2 bg-white" value={bookingType} onChange={e=>setBookingType(e.target.value as 'PRIVATE'|'SHARED')}>
                  <option value="PRIVATE">Private — separate vehicle</option>
                  <option value="SHARED">Shared — compatible riders within 60 minutes</option>
                </select>
              </label>
              {tripType==='Round Trip'&&bookingType==='SHARED'&&<p className="text-amber-700">Round trips are not pooled in this release.</p>}
            </div>

"""+anchor,'locality controls')
s=one(s,"['Bharuch Local', 'Vadodara (Baroda)', 'Surat', 'Ahmedabad']","['Vadodara (Baroda)', 'Surat', 'Ahmedabad']",'quick destinations')
s=one(s,"onClick={() => setDropLocation(city)}","onClick={() => { setDropAreaId(''); setDropLocation(city); }}",'clear locality on outstation shortcut')
changes[p]=s

p=root/'apps/web/src/app/approvals/page.tsx';s=stored_classification(p.read_text(),'b','approval UI classification');changes[p]=s

# Dispatch UI with compatible suggestions and controller override.
p=root/'apps/web/src/app/dispatch/page.tsx';s=stored_classification(p.read_text(),'b','dispatch UI classification')
s=one(s,"type DispatchBooking = Booking & {","""type DispatchBooking = Booking & {
  pool_route_key?: string | null;
  shared_trip_id?: string | null;
  trip_type?: string | null;
  is_outstation?: boolean | null;""",'dispatch fields')
s=one(s,"  const [assigningBooking, setAssigningBooking] = useState<Booking | null>(null);","""  const [assigningBooking, setAssigningBooking] = useState<DispatchBooking | null>(null);
  const [poolCandidates,setPoolCandidates]=useState<DispatchBooking[]>([]);
  const [poolIds,setPoolIds]=useState<string[]>([]);
  const [routeReviewed,setRouteReviewed]=useState(false);
  const [routeNotes,setRouteNotes]=useState('');
  const [localAreas,setLocalAreas]=useState<any[]>([]);
  const [areaName,setAreaName]=useState('');
  const [corridor,setCorridor]=useState('BHARUCH_CITY');
  const [areaMessage,setAreaMessage]=useState('');
  const [areaKind,setAreaKind]=useState<'LOCAL'|'PLANT'>('LOCAL');
  const canManageAreas=session?.role==='FH_HR_ADMIN'||session?.role==='FLEET_ADMIN';
  const refreshAreas=async()=>{
    try { const r=await fetchApi<{areas:any[]}>('/api/local-areas');setLocalAreas(r.areas||[]); }
    catch(e:any){setAreaMessage(e.message||'Localities unavailable.');}
  };
  useEffect(()=>{if(canManageAreas)void refreshAreas();},[canManageAreas]);
  const saveArea=async(e:React.FormEvent)=>{
    e.preventDefault();
    try{
      await fetchApi('/api/local-areas',{method:'POST',body:JSON.stringify({area_name:areaName,kind:areaKind,corridor})});
      setAreaName('');setAreaMessage('Locality added.');await refreshAreas();
    }catch(e:any){setAreaMessage(e.message||'Unable to save locality.');}
  };
  const toggleArea=async(a:any)=>{
    try{await fetchApi('/api/local-areas',{method:'PATCH',body:JSON.stringify({id:a.id,is_active:!a.is_active})});await refreshAreas();}
    catch(e:any){setAreaMessage(e.message||'Unable to update locality.');}
  };""",'pool state')
# Replace assignment open function, use all currently loaded plant booking rows; server rechecks beyond list.
a='  const openAssignModal = (b: Booking) => {';b='  const handleAssignSubmit = async (e: React.FormEvent) => {'
s=slice_between(s,a,b,"""  const passengerSeats=(v:Vehicle)=>Math.max(0,Number(v.seat_capacity)-1);
  const timeMs=(b:DispatchBooking)=>Date.parse(b.scheduled_start_time);
  const dayIST=(b:DispatchBooking)=>new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Kolkata',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date(b.scheduled_start_time));
  const activeOther=(ids:string[])=>bookings.filter(x=>!ids.includes(x.id) && ['DISPATCHED','IN_PROGRESS','APPROVED'].includes(x.status));
  const suggestedAssets=(selected:DispatchBooking[])=>{
    const ids=selected.map(x=>x.id);
    const pax=selected.reduce((a,b)=>a+Number(b.passenger_count),0);
    const start=Math.min(...selected.map(timeMs)),end=Math.max(...selected.map(b=>Date.parse(b.scheduled_end_time)));
    const conflicts=activeOther(ids).filter(x=>['DISPATCHED','IN_PROGRESS'].includes(x.status)||
      (Date.parse(x.scheduled_start_time)<end+1800000 && Date.parse(x.scheduled_end_time)>start-1800000));
    const fleet=vehicles.filter(v=>v.site_id===session?.siteId && ['ACTIVE','AVAILABLE'].includes(v.status) && passengerSeats(v)>=pax&&!conflicts.some(x=>x.allotted_vehicle_id===v.id))
      .sort((a,b)=>passengerSeats(a)-passengerSeats(b)||a.registration_number.localeCompare(b.registration_number));
    const pool=drivers.filter(d=>d.site_id===session?.siteId && d.is_active && d.duty_status==='AVAILABLE'&&!conflicts.some(x=>x.allotted_driver_id===d.id));
    return {fleet,pool,pax};
  };
  const selectPool=(selected:DispatchBooking[])=>{
    setPoolIds(selected.map(x=>x.id));
    setRouteReviewed(false);
    const {fleet,pool}=suggestedAssets(selected);
    const v=fleet[0],d=pool.find(x=>x.id===v?.default_driver_id)||pool[0];
    setSelectedVehicleId(v?.id||'');setSelectedDriverId(d?.id||'');
  };
  const openAssignModal=(b:DispatchBooking)=>{
    setAssigningBooking(b);setRouteNotes('');
    const candidates=(b.booking_type==='SHARED' && b.trip_type==='One Way Trip'&&b.pool_route_key)?
      bookings.filter(x=>x.id!==b.id && x.site_id===b.site_id && x.booking_type==='SHARED' && x.trip_type==='One Way Trip' &&
        x.pool_route_key===b.pool_route_key && x.status==='APPROVED' && x.admin_hr_approval_status==='APPROVED' && !x.shared_trip_id &&
        !x.allotted_vehicle_id && !x.allotted_driver_id && Number.isFinite(timeMs(x)) &&
        Math.abs(timeMs(x)-timeMs(b))<=3600000 && dayIST(x)===dayIST(b))
      .sort((x,y)=>timeMs(x)-timeMs(y)):[];
    setPoolCandidates(candidates);
    const selected=[b];
    for(const x of candidates){
      const test=[...selected,x], times=test.map(timeMs);
      if(Math.max(...times)-Math.min(...times)<=3600000 && suggestedAssets(test).fleet.length)selected.push(x);
    }
    selectPool(selected);
  };
  const currentPool=assigningBooking?[assigningBooking,...poolCandidates.filter(x=>poolIds.includes(x.id))]:[];
  const currentAssets=currentPool.length?suggestedAssets(currentPool):{fleet:[],pool:[],pax:0};
HOLDER
""".replace('HOLDER',''),'suggestion engine')
s=one(s,"    if (!assigningBooking || !selectedVehicleId || !selectedDriverId) return;","""    if (!assigningBooking || !selectedVehicleId || !selectedDriverId) return;
    if(currentPool.length>1 && (!routeReviewed||!routeNotes.trim())){alert('Review the common route and enter stop sequence / detour notes.');return;}""",'confirm reviewed route')
s=one(s,"          status: 'DISPATCHED',","          status: 'DISPATCHED',\n          booking_ids:poolIds, route_reviewed:routeReviewed, route_notes:routeNotes,", 'group payload')
s=one(s,"alert(`Booking ${assigningBooking.booking_reference} successfully dispatched!`);","alert(`${poolIds.length} booking(s) successfully dispatched.`);",'group notification')
# Insert admin locality control panel before main content; never claim roads are automatically optimized.
anchor='      <AppNavbar />'
s=one(s,anchor,anchor+"""
      {canManageAreas&&<details className="my-4 rounded-xl border border-slate-200 bg-white p-4">
        <summary className="font-bold text-slate-800 cursor-pointer">Approved Local Area Master</summary>
        <p className="my-2 text-xs text-slate-500">Approve Bharuch city / surrounding localities only. Corridor codes suggest groups; controllers must review actual route and detours.</p>
        <form onSubmit={saveArea} className="grid grid-cols-1 sm:grid-cols-4 gap-2">
          <input required maxLength={80} value={areaName} onChange={e=>setAreaName(e.target.value)} placeholder="Approved locality name" className="border rounded-lg p-2 text-sm"/>
          <select value={areaKind} onChange={e=>setAreaKind(e.target.value as 'LOCAL'|'PLANT')} className="border rounded-lg p-2 text-sm"><option value="LOCAL">Locality</option><option value="PLANT">Plant gate</option></select>
          <input required value={corridor} onChange={e=>setCorridor(e.target.value)} placeholder="Corridor code" className="border rounded-lg p-2 text-sm"/>
          <button className="bg-blue-600 text-white rounded-lg p-2 text-sm" type="submit">Add approved area</button>
        </form>
        <p className="text-xs mt-2" role="status">{areaMessage}</p>
        <div className="flex flex-wrap gap-2 mt-2">{localAreas.map(a=><button type="button" key={a.id} onClick={()=>toggleArea(a)} className={'border rounded-lg px-2 py-1 text-xs '+(a.is_active?'bg-emerald-50':'bg-slate-100')}>{a.area_name} · {a.is_active?'Active (disable)':'Disabled (enable)'}</button>)}</div>
      </details>}
""",'area master controls')
s=one(s,'<div className="bg-white rounded-xl shadow-xl max-w-md w-full p-6 space-y-4">','<div className="bg-white rounded-xl shadow-xl max-w-2xl w-full max-h-[90vh] overflow-y-auto p-6 space-y-4">','pool dialog size')
s=one(s,"                  Required: {assigningBooking.target_category} • {assigningBooking.passenger_count} Passenger(s)","                  {currentPool.length} booking(s) • {currentAssets.pax} passenger(s)",'group count')
anchor='            <form onSubmit={handleAssignSubmit} className="space-y-4">'
s=one(s,anchor,anchor+"""
              <div className="rounded-xl border border-blue-200 bg-blue-50 p-3 space-y-2 text-xs text-slate-800">
                <div className="font-bold">Compatible requests — maximum 60 minutes</div>
                <div>{assigningBooking.booking_reference}: {assigningBooking.origin_location} → {assigningBooking.destination_location}</div>
                {poolCandidates.length===0&&<div>No other compatible shared request in the loaded queue.</div>}
                {poolCandidates.map(x=><label key={x.id} className="flex items-start gap-2">
                  <input type="checkbox" checked={poolIds.includes(x.id)} onChange={e=>{
                    const selected=[assigningBooking,...poolCandidates.filter(y=>y.id===x.id?e.target.checked:poolIds.includes(y.id))];
                    const times=selected.map(timeMs);
                    if(Math.max(...times)-Math.min(...times)>3600000){alert('All pickups must fit the same 60-minute window.');return;}
                    selectPool(selected);
                  }}/>
                  <span>{x.booking_reference} · {x.passenger_count} passenger(s) · {new Date(x.scheduled_start_time).toLocaleTimeString('en-IN',{timeZone:'Asia/Kolkata',hour:'2-digit',minute:'2-digit'})} · {x.origin_location} → {x.destination_location}</span>
                </label>)}
                <div className="font-bold">{currentAssets.pax} passengers · {currentAssets.fleet[0]?('Recommended: '+currentAssets.fleet[0].registration_number+' ('+passengerSeats(currentAssets.fleet[0])+' passenger seats)'):'No available vehicle fits this selection'}</div>
                {currentPool.length>1&&<>
                  <label className="block font-semibold">Controller stop order / route notes
                    <textarea required value={routeNotes} onChange={e=>setRouteNotes(e.target.value)} maxLength={2000} className="block w-full border rounded-md p-2 bg-white" placeholder="Confirm actual stop order, compatible pickup times and reasonable detours"/>
                  </label>
                  <label className="flex gap-2 items-center"><input type="checkbox" required checked={routeReviewed} onChange={e=>setRouteReviewed(e.target.checked)}/> I reviewed the actual route and pickup times.</label>
                </>}
              </div>
""",'pool modal')
# Restrict dropdown options to eligible assets. Default driver must be among eligible candidates.
s=one(s,"{vehicles.map((v) => (","{currentAssets.fleet.map((v) => (",'eligible vehicles')
s=one(s,"{drivers.map((d) => (","{currentAssets.pool.map((d) => (",'eligible drivers')
s=one(s,"if (matched?.default_driver_id) {","if (matched?.default_driver_id && currentAssets.pool.some(d=>d.id===matched.default_driver_id)) {",'check default driver')
s=one(s,"{v.seat_capacity} seats [{v.status}]","{passengerSeats(v)} passenger seats [{v.status}]",'capacity label')
s=one(s,"fetchApi<{ success: boolean; vehicles: Vehicle[] }>('/api/fleet/vehicles')","fetchApi<{ success: boolean; vehicles: Vehicle[] }>('/api/fleet/vehicles?site_id='+encodeURIComponent(session?.siteId||''))",'plant vehicle filter')
s=one(s,"fetchApi<{ success: boolean; drivers: Driver[] }>('/api/drivers?site_id=11111111-1111-1111-1111-111111111111')","fetchApi<{ success: boolean; drivers: Driver[] }>('/api/drivers?site_id='+encodeURIComponent(session?.siteId||''))",'plant driver filter')
s=one(s,'{b.booking_type} • {b.target_category}</div>','{b.booking_type} • {b.target_category}</div>{b.shared_trip_id&&<div className="mt-1 text-[10px] text-blue-700 font-mono">Trip {b.shared_trip_id.slice(0,8)}</div>}','shared trip badge')
s=one(s,'<h3 className="text-base font-semibold text-white">\n                  Assign Ride Assets:', '<h3 className="text-base font-semibold text-slate-900">\n                  Assign Ride Assets:','modal title contrast')
changes[p]=s

for p in changes:print('READY:',p.relative_to(root))
if args.apply:
    backup=Path.home()/('smartdrive-pooling-backup-'+datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
    for p in changes:
        dst=backup/p.relative_to(root);dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,dst)
    for p,s in changes.items():p.write_text(s)
    print('Applied. Backups:',backup)
else:print('Validation passed. Re-run with --apply.')
