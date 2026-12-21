'use client';

import React, { useState, useEffect, useMemo } from 'react';
import AppNavbar from '@/components/AppNavbar';
import { PartnerBrand } from '@/components/Branding';
import { useAuth } from '@/lib/auth-context';
import { fetchApi } from '@/lib/api';
import {
  Calendar, Clock, MapPin, Users, ShieldCheck, AlertTriangle,
  Plus, Trash2, CheckCircle2, FileText, Info, Search, Phone, Car, X
} from 'lucide-react';

interface TravelerRow {
  name: string;
  employee_id: string;
  department: string;
  mobile: string;
}

export default function VehicleRequestFormPage() {
  const { session } = useAuth();
  const todayStr = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Kolkata', year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date());

  // Dynamic Field Visibility Config controlled by Super Admin -> Form Fields
  const [enabledFields, setEnabledFields] = useState<Record<string, boolean>>({
    requester_name: true,
    employee_id: true,
    department: true,
    contact_no: true,
    request_for: true,
    trip_type: true,
    passenger_count: true,
    traveler_manifest: true,
    pickup_location: true,
    drop_location: true,
    travel_date: true,
    return_date: true,
    pickup_time: true,
    purpose_of_travel: true,
    approval_workflow: true,
    vehicle_category: false,
    cost_center: false,
    pickup_gate_point: false,
    priority_flag: false,
    whatsapp_notify: true
  });

  useEffect(() => {
    fetchApi<{ fields: any[] }>('/api/config/booking-fields')
      .then((res) => {
        if (res?.fields && Array.isArray(res.fields)) {
          const map: Record<string, boolean> = {};
          res.fields.forEach((f) => {
            map[f.key] = Boolean(f.enabled);
          });
          setEnabledFields((prev) => ({ ...prev, ...map }));
        }
      })
      .catch(() => {});
  }, []);

  // Grasim GCD Form State
  const [requestDate] = useState(todayStr);
  const [requesterName, setRequesterName] = useState(session?.fullName || '');
  const [employeeId, setEmployeeId] = useState(session?.employeeId || '');
  const [department, setDepartment] = useState(session?.department || '');
  const [contactNo, setContactNo] = useState(session?.mobile || '');
  const [employeeEmail] = useState(session?.email || '');

  const [requestFor, setRequestFor] = useState<'Self' | 'Guest'>('Self');
  const [tripType, setTripType] = useState<'One Way Trip' | 'Round Trip'>('One Way Trip');
  const [passengerCount, setPassengerCount] = useState(1);

  const [travelers, setTravelers] = useState<TravelerRow[]>([
    { name: session?.fullName || '', employee_id: session?.employeeId || '', department: session?.department || '', mobile: session?.mobile || '' }
  ]);

  const [pickupLocation, setPickupLocation] = useState('Bharuch Plant Gate 1');
  const [dropLocation, setDropLocation] = useState('Vadodara (Baroda)');
  const [localAreas,setLocalAreas]=useState<{id:string;area_name:string;kind:string;is_active:boolean}[]>([]);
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
  const [travelDate, setTravelDate] = useState(todayStr);
  const [returnDate, setReturnDate] = useState(todayStr);
  const [pickupTime, setPickupTime] = useState('09:00');
  const [purposeOfTravel, setPurposeOfTravel] = useState('');

  const [fhApprovers, setFhApprovers] = useState<any[]>([]);
  const [uhApprovers, setUhApprovers] = useState<any[]>([]);
  const [selectedFhEmail, setSelectedFhEmail] = useState('');
  const [selectedUhEmail, setSelectedUhEmail] = useState('');

  useEffect(() => {
    fetchApi<{ fh_approvers?: any[]; uh_approvers?: any[] }>('/api/users/approvers')
      .then((res) => {
        const fhList = Array.isArray(res?.fh_approvers) ? res.fh_approvers : [];
        const uhList = Array.isArray(res?.uh_approvers) ? res.uh_approvers : [];
        setFhApprovers(fhList);
        setUhApprovers(uhList);
        if (fhList.length === 1) setSelectedFhEmail(fhList[0].email);
        if (uhList.length === 1) setSelectedUhEmail(uhList[0].email);
      })
      .catch(() => {});
  }, []);


  // Extra Configured Fields (shown only when toggled ON by Super Admin)
  const [vehicleCategory, setVehicleCategory] = useState('SEDAN_4');
  const [costCenter, setCostCenter] = useState('');
  const [pickupGatePoint, setPickupGatePoint] = useState('');
  const [priorityFlag, setPriorityFlag] = useState(false);

  const [submitting, setSubmitting] = useState(false);
  const [submittedRef, setSubmittedRef] = useState<string | null>(null);

  // Employee Self-Service Status Tracker State
  const [showStatusModal, setShowStatusModal] = useState(false);
  const [trackingLoading, setTrackingLoading] = useState(false);
  const [trackedBookings, setTrackedBookings] = useState<any[] | null>(null);
  const [trackError, setTrackError] = useState<string | null>(null);

  useEffect(() => {
    if (!showStatusModal) return;
    const close = (e: KeyboardEvent) => { if (e.key === 'Escape') setShowStatusModal(false); };
    window.addEventListener('keydown', close);
    return () => window.removeEventListener('keydown', close);
  }, [showStatusModal]);

  const openStatusTracker = () => {
    setShowStatusModal(true);
    void handleTrackLookup();
  };

  const handleTrackLookup = async () => {
    setTrackingLoading(true);
    setTrackError(null);
    try {
      const res = await fetchApi<{ bookings?: any[] }>(
        '/api/bookings/track'
      );
      setTrackedBookings(Array.isArray(res?.bookings) ? res.bookings : []);
    } catch (err: any) {
      setTrackError(err.message || 'Unable to fetch requisition status.');
      setTrackedBookings([]);
    } finally {
      setTrackingLoading(false);
    }
  };


  // Sync Traveler rows count with Number of Travelers
  const handlePassengerCountChange = (count: number) => {
    const validCount = Math.max(1, Math.min(20, count));
    setPassengerCount(validCount);
    setTravelers((prev) => {
      if (validCount > prev.length) {
        const extra = Array.from({ length: validCount - prev.length }, () => ({
          name: '',
          employee_id: '',
          department: department || '',
          mobile: ''
        }));
        return [...prev, ...extra];
      }
      return prev.slice(0, validCount);
    });
  };

  // Auto-populate Traveler #1 when Request For = Self
  useEffect(() => {
    if (requestFor === 'Self' && travelers.length > 0) {
      setTravelers((prev) => {
        const copy = [...prev];
        copy[0] = {
          name: requesterName || copy[0].name,
          employee_id: employeeId || copy[0].employee_id,
          department: department || copy[0].department,
          mobile: contactNo || copy[0].mobile
        };
        return copy;
      });
    }
  }, [requestFor, requesterName, employeeId, department, contactNo]);

  // Calculate Total No. of Days
  const totalDays = useMemo(() => {
    if (tripType === 'One Way Trip' || !returnDate || !travelDate) return 1;
    const start = new Date(travelDate);
    const end = new Date(returnDate);
    const diff = Math.ceil((end.getTime() - start.getTime()) / (1000 * 60 * 60 * 24)) + 1;
    return diff > 0 ? diff : 1;
  }, [tripType, travelDate, returnDate]);

  // Both endpoints must be selected from the approved locality master.
  const isOutstation=!(pickupAreaId && dropAreaId);

  // 24-Hour Advance Notice Check
  const isLessThan24Hours = useMemo(() => {
    if (!travelDate || !pickupTime) return false;
    const departure = new Date(`${travelDate}T${pickupTime}:00+05:30`);
    const hoursDiff = (departure.getTime() - Date.now()) / (1000 * 60 * 60);
    return hoursDiff < 24;
  }, [travelDate, pickupTime]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submittedRef) return;
    if(localAreaError) { alert(localAreaError); return; }
    if (new Date(`${travelDate}T${pickupTime}:00+05:30`).getTime() <= Date.now()) {
      alert('Please choose a future travel date and time (IST).');
      return;
    }
    if (tripType === 'Round Trip' && returnDate < travelDate) {
      alert('Return date must be on or after the travel date.');
      return;
    }
    setSubmitting(true);
    try {
      const chosenFh = fhApprovers.find((a) => a.email === selectedFhEmail);
      const chosenUh = uhApprovers.find((a) => a.email === selectedUhEmail);
      const payload = {
        request_date: requestDate,
        employee_name: requesterName,
        employee_id: employeeId,
        department,
        mobile: contactNo,
        employee_email: employeeEmail.trim() || null,
        request_for: requestFor,
        trip_type: tripType,
        passenger_count: passengerCount,
        passenger_manifest: travelers.map((t) => ({
          name: t.name || requesterName,
          employee_id: t.employee_id || employeeId,
          department: t.department || department,
          mobile: t.mobile || contactNo,
          boarded: false
        })),
        pickup_location: pickupGatePoint ? `${pickupLocation} (${pickupGatePoint})` : pickupLocation,
        drop_location: dropLocation,
        travel_date: travelDate,
        return_date: tripType === 'Round Trip' ? returnDate : travelDate,
        total_days: totalDays,
        pickup_time: pickupTime,
        purpose_of_travel: purposeOfTravel,
        is_outstation: isOutstation,
        pickup_area_id: pickupAreaId || null,
        drop_area_id: dropAreaId || null,
        booking_type: bookingType,
        assigned_fh_approver_id: chosenFh?.id || null,
        assigned_fh_approver_email: chosenFh?.email || null,
        assigned_fh_approver_name: chosenFh?.full_name || null,
        assigned_uh_approver_id: chosenUh?.id || null,
        assigned_uh_approver_email: chosenUh?.email || null,
        assigned_uh_approver_name: chosenUh?.full_name || null,
        vehicle_category: enabledFields.vehicle_category ? vehicleCategory : 'SEDAN_4',
        cost_center: enabledFields.cost_center ? costCenter : null,
        priority_flag: enabledFields.priority_flag ? priorityFlag : false,
        approval_chain: isOutstation
          ? ['Functional Head (FH) Approval', 'Unit Head (UH) Approval', 'FH-HR/Admin Confirmation']
          : ['FH-HR/Admin Confirmation']
      };

      const res = await fetchApi<{ booking?: any; booking_reference?: string }>('/api/bookings', {
        method: 'POST',
        body: JSON.stringify(payload)
      });

      const reference = res?.booking?.booking_reference || res?.booking_reference;
      if (!reference) throw new Error('No booking reference returned. Please check your request status before retrying.');
      setSubmittedRef(reference);
      window.scrollTo({ top: 0, behavior: 'smooth' });
    } catch (err: any) {
      alert(err.message || 'Failed to submit Vehicle Request Form');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="request-page">
      <AppNavbar />
      <main className="request-main">
        <section className="request-hero">
          <div>
            <span className="eyebrow">EMPLOYEE TRANSPORT • GRASIM GCD</span>
            <h1>Vehicle Request Form</h1>
            <p>Book local or outstation transport, add travelers and follow your requisition from approval to allotment.</p>
          </div>
          <div className="request-hero-actions"><button type="button" onClick={openStatusTracker}><Search size={17} /> My requests &amp; status</button></div>
        </section>
        <div className="request-meta"><span>Welcome, <strong>{session?.fullName}</strong></span><span>Request date: <strong>{requestDate}</strong> (IST)</span></div>

        {submittedRef && (
          <div className="bg-emerald-50 border border-emerald-200 rounded-2xl p-5 flex flex-wrap items-center justify-between gap-4 mb-6">
            <div className="flex items-center gap-3">
              <CheckCircle2 className="w-6 h-6 text-emerald-600 shrink-0" />
              <div>
                <h3 className="text-sm font-black text-emerald-900">
                  Vehicle Request Submitted ({submittedRef})
                </h3>
                <p className="text-xs text-emerald-700">
                  {isOutstation
                    ? 'Routed for mandatory Functional Head (FH) & Unit Head (UH) approval prior to Admin cab allotment.'
                    : 'Routed to FH-HR / Admin for approval and subsequent cab allotment.'}
                </p>
              </div>
            </div>
            <div className="flex items-center gap-2 shrink-0">
              <button
                type="button"
                onClick={openStatusTracker}
                className="px-4 py-2 rounded-xl bg-white text-emerald-800 border border-emerald-300 text-xs font-black hover:bg-emerald-100"
              >
                Track Status
              </button>
              <button
                type="button"
                onClick={() => { setSubmittedRef(null); setPurposeOfTravel(''); handlePassengerCountChange(1); }}
                className="px-4 py-2 rounded-xl bg-emerald-600 text-white text-xs font-bold hover:bg-emerald-700"
              >
                New Request
              </button>
            </div>
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-6">
          {/* Section 1: Requester Details */}
          <div className="request-section space-y-4">
            <h2 className="text-sm font-black uppercase tracking-wider text-slate-800 border-b border-slate-100 pb-2">
              Requester Details
            </h2>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 text-xs">
              {enabledFields.requester_name && (
                <div>
                  <label className="block font-bold text-slate-700 mb-1">Requester Name *</label>
                  <input
                    type="text"
                    required
                    value={requesterName}
                    onChange={(e) => setRequesterName(e.target.value)} readOnly={!!session?.fullName}
                    placeholder="Full Name"
                    className="w-full px-3 py-2 rounded-xl border border-slate-300 text-slate-900 font-semibold"
                  />
                </div>
              )}
              {enabledFields.employee_id && (
                <div>
                  <label className="block font-bold text-slate-700 mb-1">Employee ID & Sign *</label>
                  <input
                    type="text"
                    required
                    value={employeeId}
                    onChange={(e) => setEmployeeId(e.target.value.toUpperCase())} readOnly={!!session?.employeeId}
                    placeholder="e.g. EMP-1042"
                    className="w-full px-3 py-2 rounded-xl border border-slate-300 font-mono text-slate-900 font-bold"
                  />
                </div>
              )}
              {enabledFields.department && (
                <div>
                  <label className="block font-bold text-slate-700 mb-1">Department *</label>
                  <input
                    type="text"
                    required
                    value={department}
                    onChange={(e) => setDepartment(e.target.value)} readOnly={!!session?.department}
                    placeholder="e.g. Operations / HR / IT"
                    className="w-full px-3 py-2 rounded-xl border border-slate-300 text-slate-900 font-semibold"
                  />
                </div>
              )}
              {enabledFields.contact_no && (
                <div>
                  <label className="block font-bold text-slate-700 mb-1">Contact No *</label>
                  <input
                    type="tel"
                    required
                    value={contactNo}
                    onChange={(e) => setContactNo(e.target.value)} readOnly={!!session?.mobile}
                    placeholder="+91 98XXXXXXXX"
                    className="w-full px-3 py-2 rounded-xl border border-slate-300 font-mono text-slate-900 font-semibold"
                  />
                </div>
              )}
                <div>
                  <label className="block font-bold text-slate-700 mb-1">Official Email (For Cab Allotment Alerts)</label>
                  <input
                    type="email"
                    value={employeeEmail}
                    readOnly
                    placeholder="name@company.com"
                    className="w-full px-3.5 py-2.5 rounded-xl border border-slate-300 text-slate-900 font-medium focus:outline-none focus:border-blue-500"
                  />
                </div>
            </div>
          </div>

          {/* Section 2: Request For, Trip Mode & Travelers */}
          <div className="request-section space-y-4">
            <h2 className="text-sm font-black uppercase tracking-wider text-slate-800 border-b border-slate-100 pb-2">
              Travelers & Trip Type
            </h2>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 text-xs">
              {enabledFields.request_for && (
                <div>
                  <label className="block font-bold text-slate-700 mb-1.5">Request For *</label>
                  <div className="grid grid-cols-2 gap-2">
                    {(['Self', 'Guest'] as const).map((opt) => (
                      <button
                        key={opt}
                        type="button"
                        onClick={() => setRequestFor(opt)}
                        className={`py-2 px-3 rounded-xl font-bold border transition ${
                          requestFor === opt
                            ? 'bg-blue-600 text-white border-blue-600'
                            : 'bg-slate-50 text-slate-700 border-slate-200 hover:bg-slate-100'
                        }`}
                      >
                        {opt}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {enabledFields.trip_type && (
                <div>
                  <label className="block font-bold text-slate-700 mb-1.5">Trip Type *</label>
                  <div className="grid grid-cols-2 gap-2">
                    {(['One Way Trip', 'Round Trip'] as const).map((mode) => (
                      <button
                        key={mode}
                        type="button"
                        onClick={() => setTripType(mode)}
                        className={`py-2 px-3 rounded-xl font-bold border transition ${
                          tripType === mode
                            ? 'bg-blue-600 text-white border-blue-600'
                            : 'bg-slate-50 text-slate-700 border-slate-200 hover:bg-slate-100'
                        }`}
                      >
                        {mode}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {enabledFields.passenger_count && (
                <div>
                  <label className="block font-bold text-slate-700 mb-1.5">Number Of Travelers *</label>
                  <div className="flex items-center gap-2">
                    <Users className="w-4 h-4 text-slate-400" />
                    <input
                      type="number"
                      min={1}
                      max={20}
                      required
                      value={passengerCount}
                      onChange={(e) => handlePassengerCountChange(Number(e.target.value))}
                      className="w-full px-3 py-2 rounded-xl border border-slate-300 font-bold text-slate-900"
                    />
                  </div>
                </div>
              )}
            </div>

            {/* Traveler Detail Rows */}
            {enabledFields.traveler_manifest && (
              <div className="space-y-2 pt-2">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-extrabold text-slate-700">
                    Traveler Detail ({travelers.length} {travelers.length === 1 ? 'Person' : 'Persons'})
                  </span>
                  <button
                    type="button"
                    onClick={() => handlePassengerCountChange(passengerCount + 1)}
                    className="inline-flex items-center gap-1 text-xs font-bold text-blue-600 hover:underline"
                  >
                    <Plus className="w-3.5 h-3.5" /> Add Traveler
                  </button>
                </div>

                <div className="space-y-2">
                  {travelers.map((t, idx) => (
                    <div
                      key={idx}
                      className="grid grid-cols-1 sm:grid-cols-12 gap-2 items-center bg-slate-50 p-2.5 rounded-xl border border-slate-200 text-xs"
                    >
                      <div className="sm:col-span-4">
                        <input
                          type="text"
                          required
                          placeholder={`Employee / Guest Name #${idx + 1}`}
                          value={t.name}
                          onChange={(e) => {
                            const copy = [...travelers];
                            copy[idx].name = e.target.value;
                            setTravelers(copy);
                          }}
                          className="w-full px-2.5 py-1.5 rounded-lg border border-slate-300 bg-white font-semibold text-slate-900"
                        />
                      </div>
                      <div className="sm:col-span-3">
                        <input
                          type="text"
                          required
                          placeholder="Employee / Guest Code"
                          value={t.employee_id}
                          onChange={(e) => {
                            const copy = [...travelers];
                            copy[idx].employee_id = e.target.value.toUpperCase();
                            setTravelers(copy);
                          }}
                          className="w-full px-2.5 py-1.5 rounded-lg border border-slate-300 bg-white font-mono font-semibold text-slate-900"
                        />
                      </div>
                      <div className="sm:col-span-2">
                        <input
                          type="text"
                          placeholder="Department"
                          value={t.department}
                          onChange={(e) => {
                            const copy = [...travelers];
                            copy[idx].department = e.target.value;
                            setTravelers(copy);
                          }}
                          className="w-full px-2.5 py-1.5 rounded-lg border border-slate-300 bg-white text-slate-900"
                        />
                      </div>
                      <div className="sm:col-span-2">
                        <input
                          type="tel"
                          required
                          placeholder="Contact Number"
                          value={t.mobile}
                          onChange={(e) => {
                            const copy = [...travelers];
                            copy[idx].mobile = e.target.value;
                            setTravelers(copy);
                          }}
                          className="w-full px-2.5 py-1.5 rounded-lg border border-slate-300 bg-white font-mono text-slate-900"
                        />
                      </div>
                      <div className="sm:col-span-1 text-right">
                        {travelers.length > 1 && (
                          <button
                            type="button"
                            onClick={() => { setTravelers(prev => prev.filter((_, row) => row !== idx)); setPassengerCount(prev => prev - 1); }}
                            className="p-1.5 text-rose-500 hover:bg-rose-50 rounded-lg"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>

          {/* Section 3: Route, Schedule & Purpose */}
          <div className="request-section space-y-4">
            <h2 className="text-sm font-black uppercase tracking-wider text-slate-800 border-b border-slate-100 pb-2">
              Route, Schedule & Purpose Of Travel
            </h2>

            <div className="rounded-xl border border-blue-200 bg-blue-50 p-4 space-y-3 text-xs">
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

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-xs">
              {enabledFields.pickup_location && (
                <div>
                  <label className="block font-bold text-slate-700 mb-1">Travel From *</label>
                  <div className="relative">
                    <MapPin className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
                    <input
                      type="text"
                      required
                      value={pickupLocation}
                      onChange={(e) => setPickupLocation(e.target.value)}
                      className="w-full pl-9 pr-3 py-2 rounded-xl border border-slate-300 text-slate-900 font-semibold"
                    />
                  </div>
                </div>
              )}

              {enabledFields.drop_location && (
                <div>
                  <label className="block font-bold text-slate-700 mb-1">Travel Destination *</label>
                  <input
                    type="text"
                    required
                    value={dropLocation}
                    onChange={(e) => setDropLocation(e.target.value)}
                    placeholder="Bharuch, Vadodara, Surat, Ahmedabad..."
                    className="w-full px-3 py-2 rounded-xl border border-slate-300 text-slate-900 font-semibold"
                  />
                  <div className="flex flex-wrap gap-1.5 mt-1.5">
                    {['Vadodara (Baroda)', 'Surat', 'Ahmedabad'].map((city) => (
                      <button
                        key={city}
                        type="button"
                        onClick={() => { setDropAreaId(''); setDropLocation(city); }}
                        className="px-2 py-0.5 rounded-md bg-slate-100 hover:bg-blue-50 hover:text-blue-700 text-[10px] font-bold text-slate-600 transition"
                      >
                        {city}
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-4 gap-4 text-xs">
              {enabledFields.travel_date && (
                <div>
                  <label className="block font-bold text-slate-700 mb-1">Date Of Travel *</label>
                  <div className="relative">
                    <Calendar className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
                    <input
                      type="date"
                      required
                      min={todayStr}
                      value={travelDate}
                      onChange={(e) => setTravelDate(e.target.value)}
                      className="w-full pl-9 pr-3 py-2 rounded-xl border border-slate-300 font-semibold text-slate-900"
                    />
                  </div>
                </div>
              )}

              {enabledFields.return_date && (
                <div>
                  <label className="block font-bold text-slate-700 mb-1">Return Date</label>
                  <input
                    type="date"
                    disabled={tripType === 'One Way Trip'}
                    min={travelDate}
                    value={tripType === 'Round Trip' ? returnDate : travelDate}
                    onChange={(e) => setReturnDate(e.target.value)}
                    className="w-full px-3 py-2 rounded-xl border border-slate-300 font-semibold text-slate-900 disabled:bg-slate-100 disabled:text-slate-400"
                  />
                </div>
              )}

              {enabledFields.return_date && (
                <div>
                  <label className="block font-bold text-slate-700 mb-1">Total No. of Days</label>
                  <div className="px-3 py-2 rounded-xl border border-slate-200 bg-slate-50 font-mono font-black text-slate-800">
                    {totalDays} {totalDays === 1 ? 'Day' : 'Days'}
                  </div>
                </div>
              )}

              {enabledFields.pickup_time && (
                <div>
                  <label className="block font-bold text-slate-700 mb-1">Pickup Time *</label>
                  <div className="relative">
                    <Clock className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
                    <input
                      type="time"
                      required
                      value={pickupTime}
                      onChange={(e) => setPickupTime(e.target.value)}
                      className="w-full pl-9 pr-3 py-2 rounded-xl border border-slate-300 font-mono font-semibold text-slate-900"
                    />
                  </div>
                </div>
              )}
            </div>

            {enabledFields.purpose_of_travel && (
              <div className="text-xs">
                <label className="block font-bold text-slate-700 mb-1">Purpose Of Travel *</label>
                <textarea
                  rows={2}
                  required
                  value={purposeOfTravel}
                  onChange={(e) => setPurposeOfTravel(e.target.value)}
                  placeholder="Specify official visit, plant audit, vendor meeting, or client work..."
                  className="w-full px-3 py-2 rounded-xl border border-slate-300 text-slate-900 font-medium"
                />
              </div>
            )}

            {/* Extra Configured Fields (Rendered ONLY if toggled ON by Super Admin) */}
            {(enabledFields.vehicle_category ||
              enabledFields.cost_center ||
              enabledFields.pickup_gate_point ||
              enabledFields.priority_flag) && (
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 pt-3 border-t border-slate-100 text-xs">
                {enabledFields.vehicle_category && (
                  <div>
                    <label className="block font-bold text-slate-700 mb-1">Vehicle Category</label>
                    <select
                      value={vehicleCategory}
                      onChange={(e) => setVehicleCategory(e.target.value)}
                      className="w-full px-3 py-2 rounded-xl border border-slate-300 bg-white font-semibold text-slate-900"
                    >
                      <option value="SEDAN_4">Sedan (4 Seater)</option>
                      <option value="SUV_6">SUV / Innova (6 Seater)</option>
                      <option value="BUS">Plant Shuttle / Bus</option>
                    </select>
                  </div>
                )}
                {enabledFields.cost_center && (
                  <div>
                    <label className="block font-bold text-slate-700 mb-1">Cost Center / WBS</label>
                    <input
                      type="text"
                      value={costCenter}
                      onChange={(e) => setCostCenter(e.target.value)}
                      placeholder="e.g. CC-4401"
                      className="w-full px-3 py-2 rounded-xl border border-slate-300 font-mono text-slate-900"
                    />
                  </div>
                )}
                {enabledFields.pickup_gate_point && (
                  <div>
                    <label className="block font-bold text-slate-700 mb-1">Plant Gate / Sub-Point</label>
                    <input
                      type="text"
                      value={pickupGatePoint}
                      onChange={(e) => setPickupGatePoint(e.target.value)}
                      placeholder="Admin Block / Main Gate"
                      className="w-full px-3 py-2 rounded-xl border border-slate-300 text-slate-900"
                    />
                  </div>
                )}
                {enabledFields.priority_flag && (
                  <div className="flex items-end pb-1">
                    <label className="inline-flex items-center gap-2 font-bold text-slate-800 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={priorityFlag}
                        onChange={(e) => setPriorityFlag(e.target.checked)}
                        className="rounded border-slate-300 text-blue-600"
                      />
                      Urgent / VIP Priority
                    </label>
                  </div>
                )}
              </div>
            )}
          </div>

          {/* Section 4: Grasim GCD Approval Matrix & Policy Notes */}
          {enabledFields.approval_workflow && (
            <div className="request-section space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-2">
                <h2 className="text-sm font-black uppercase tracking-wider text-slate-800 flex items-center gap-2 approval-heading">
                  <ShieldCheck className="w-4 h-4 text-blue-600" />
                  Required Approval Chain
                </h2>
                <span
                  className={`px-3 py-1 rounded-full text-[11px] font-extrabold ${
                    isOutstation
                      ? 'bg-amber-50 text-amber-800 border border-amber-200'
                      : 'bg-emerald-50 text-emerald-700 border border-emerald-200'
                  }`}
                >
                  {isOutstation
                    ? 'OUTSTATION (Outside Bharuch): Mandatory FH & UH Approval'
                    : 'LOCAL (Within Bharuch): FH-HR / Admin Approval'}
                </span>
              </div>

                            {/* Assigned FH & UH Approver Selection Dropdowns (from Access List) */}
              {isOutstation && (
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 pt-1 pb-2 text-xs">
                  <div>
                    <label className="block font-bold text-slate-800 mb-1">
                      Select Functional Head (FH) Approver *
                    </label>
                    <select
                      required={isOutstation}
                      value={selectedFhEmail}
                      onChange={(e) => setSelectedFhEmail(e.target.value)}
                      className="w-full px-3 py-2.5 rounded-xl border border-amber-300 bg-amber-50/30 font-semibold text-slate-900 focus:outline-none focus:border-blue-500"
                    >
                      <option value="">-- Choose Functional Head from Access List --</option>
                      {fhApprovers.map((fh) => (
                        <option key={fh.email} value={fh.email}>
                          {fh.full_name} ({fh.department || 'Operations'}) — {fh.email}
                        </option>
                      ))}
                    </select>
                  </div>

                  <div>
                    <label className="block font-bold text-slate-800 mb-1">
                      Select Unit Head (UH) Approver *
                    </label>
                    <select
                      required={isOutstation}
                      value={selectedUhEmail}
                      onChange={(e) => setSelectedUhEmail(e.target.value)}
                      className="w-full px-3 py-2.5 rounded-xl border border-amber-300 bg-amber-50/30 font-semibold text-slate-900 focus:outline-none focus:border-blue-500"
                    >
                      <option value="">-- Choose Unit Head from Access List --</option>
                      {uhApprovers.map((uh) => (
                        <option key={uh.email} value={uh.email}>
                          {uh.full_name} ({uh.department || 'Leadership'}) — {uh.email}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>
              )}

              <div className={`grid grid-cols-1 ${isOutstation ? 'sm:grid-cols-3' : ''} gap-3 text-xs`}>
                {isOutstation && <>

                <div
                  className={`p-3 rounded-xl border ${
                    isOutstation
                      ? 'border-amber-300 bg-amber-50/70'
                      : 'border-slate-200 bg-slate-50 opacity-60'
                  }`}
                >
                  <span className="block text-[10px] font-bold uppercase text-amber-700">Step 1 (Outstation)</span>
                  <span className="font-black text-slate-900">FH Approval</span>
                  <span className="block text-[11px] text-slate-500 mt-0.5">
                    {isOutstation ? 'Mandatory Functional Head sign-off' : 'Not required for Bharuch local'}
                  </span>
                </div>

                <div
                  className={`p-3 rounded-xl border ${
                    isOutstation
                      ? 'border-amber-300 bg-amber-50/70'
                      : 'border-slate-200 bg-slate-50 opacity-60'
                  }`}
                >
                  <span className="block text-[10px] font-bold uppercase text-amber-700">Step 2 (Outstation)</span>
                  <span className="font-black text-slate-900">UH Approval</span>
                  <span className="block text-[11px] text-slate-500 mt-0.5">
                    {isOutstation ? 'Mandatory Unit Head sign-off' : 'Not required for Bharuch local'}
                  </span>
                </div>

                </>}
                <div className="p-3 rounded-xl border border-emerald-200 bg-emerald-50/50">
                  <span className="block text-[10px] font-bold uppercase text-emerald-700">{isOutstation ? 'Step 3' : 'Step 1'}</span>
                  <span className="font-black text-slate-900">FH-HR / Admin Approval</span>
                  <span className="block text-[11px] text-slate-500 mt-0.5">Cab allotment & driver SMS/WhatsApp</span>
                </div>
              </div>

              {/* Policy Notes from Grasim GCD Form */}
              <div className="bg-slate-50 border border-slate-200 rounded-xl p-4 text-xs text-slate-600 space-y-1.5">
                <div className="font-extrabold text-slate-800 flex items-center gap-1.5">
                  <Info className="w-3.5 h-3.5 text-blue-600" /> Policy Guidelines:
                </div>
                <ul className="list-disc pl-5 space-y-1">
                  <li>Vehicle allotment is on a <strong>first-come, first-serve basis</strong> subject to fleet availability.</li>
                  <li>
                    For all <strong>outstation requirements (outside of Bharuch)</strong> such as Baroda (Vadodara), Surat, Ahmedabad, etc.,{' '}
                    <strong>Functional Head&apos;s (FH) and Unit Head&apos;s (UH) approval is mandatory</strong>.
                  </li>
                  <li>
                    For any planned visit, please inform Admin <strong>at least 24 hours in advance</strong> (applicable to both local and outstation trips).
                  </li>
                </ul>
              </div>

              {isLessThan24Hours && (
                <div className="flex items-center gap-2 p-3 rounded-xl bg-amber-50 border border-amber-300 text-xs text-amber-900 font-semibold">
                  <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0" />
                  Advisory: Travel is within 24 hours. Please coordinate directly with the Admin Desk after submitting.
                </div>
              )}
            </div>
          )}

          <div className="flex justify-end">
            <button
              type="submit"
              disabled={submitting || !!submittedRef}
              className="request-submit"
            >
              {submitting ? 'Submitting…' : submittedRef ? 'Request submitted' : 'Submit Vehicle Request'} <CheckCircle2 size={18} />
            </button>
          </div>
        </form>
        <footer className="request-footer"><PartnerBrand /></footer>
      </main>
    
      {/* Employee Request Status Tracker Modal */}
      {showStatusModal && (
        <div
          onClick={() => setShowStatusModal(false)}
          className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/50 backdrop-blur-sm"
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="w-full max-w-2xl bg-white border border-slate-200 rounded-2xl p-6 shadow-2xl space-y-5 max-h-[88vh] flex flex-col"
          >
            <div className="flex items-center justify-between border-b border-slate-200 pb-3">
              <div>
                <h2 className="text-base font-black text-slate-900">My requests & status</h2>
                <p className="text-xs text-slate-500">
                  View the requisitions submitted through your signed-in account.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setShowStatusModal(false)}
                className="p-1.5 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="flex items-center justify-between gap-3">
              <span className="text-xs font-semibold text-slate-600">{session?.email}</span>
              <button type="button" onClick={handleTrackLookup} disabled={trackingLoading} className="px-4 py-2 rounded-xl bg-blue-600 text-white text-xs font-bold disabled:opacity-50">
                {trackingLoading ? 'Checking…' : 'Refresh'}
              </button>
            </div>

            {trackError && (
              <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-xs font-semibold text-rose-700">
                {trackError}
              </div>
            )}

            <div className="overflow-y-auto space-y-3 pr-1 flex-1">
              {trackedBookings !== null && trackedBookings.length === 0 && !trackingLoading && (
                <div className="p-8 text-center bg-slate-50 rounded-xl border border-slate-200 text-xs text-slate-500">
                  No vehicle requests have been submitted from your account yet.
                </div>
              )}

              {trackedBookings &&
                trackedBookings.map((b) => {
                  const isRejected =
                    b.status === 'REJECTED' ||
                    b.status === 'CANCELLED' ||
                    b.fh_approval_status === 'REJECTED' ||
                    b.uh_approval_status === 'REJECTED' ||
                    b.admin_hr_approval_status === 'REJECTED';

                  const overallLabel = isRejected
                    ? 'REJECTED'
                    : b.status === 'COMPLETED'
                    ? 'TRIP COMPLETED'
                    : (b.trip_started_at || b.status === 'IN_PROGRESS')
                    ? 'TRIP IN PROGRESS'
                    : b.passenger_onboarded_at
                    ? 'PASSENGER ONBOARDED'
                    : b.status === 'DISPATCHED'
                    ? 'CAB DISPATCHED'
                    : b.status === 'APPROVED'
                    ? 'APPROVED (AWAITING CAB)'
                    : 'PENDING APPROVAL';

                  const badgeStyle = isRejected
                    ? 'bg-rose-50 text-rose-700 border-rose-200'
                    : b.status === 'DISPATCHED'
                    ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                    : b.status === 'APPROVED'
                    ? 'bg-blue-50 text-blue-700 border-blue-200'
                    : 'bg-amber-50 text-amber-800 border-amber-200';

                  return (
                    <div
                      key={b.id}
                      className="p-4 rounded-xl border border-slate-200 bg-slate-50/60 space-y-3 text-xs"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 pb-2">
                        <div>
                          <span className="font-mono font-black text-blue-600">{b.booking_reference}</span>
                          <span className="block font-bold text-slate-900 mt-0.5">
                            {b.origin_location || b.pickup_location} → {b.destination_location || b.drop_location}
                          </span>
                          <span className="text-[11px] text-slate-500">
                            {b.travel_date || (b.scheduled_start_time || '').slice(0, 10)} at {b.pickup_time || '09:00'} • {b.trip_type || 'One Way Trip'}
                          </span>
                        </div>
                        <span className={`px-3 py-1 rounded-full text-[11px] font-extrabold border ${badgeStyle}`}>
                          {overallLabel}
                        </span>
                      </div>

                      {/* Stage-by-Stage Approval Progress */}
                      <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 text-[11px]">
                        <div className="p-2.5 rounded-lg bg-white border border-slate-200">
                          <span className="text-slate-400 font-semibold block">1. FH Sign-Off</span>
                          <span className="font-extrabold text-slate-800">{b.fh_approval_status || 'PENDING'}</span>
                          {b.fh_remarks && (
                            <span className="block text-[10px] italic text-slate-500 mt-0.5">&ldquo;{b.fh_remarks}&rdquo;</span>
                          )}
                        </div>
                        <div className="p-2.5 rounded-lg bg-white border border-slate-200">
                          <span className="text-slate-400 font-semibold block">2. UH Sign-Off</span>
                          <span className="font-extrabold text-slate-800">{b.uh_approval_status || 'PENDING'}</span>
                          {b.uh_remarks && (
                            <span className="block text-[10px] italic text-slate-500 mt-0.5">&ldquo;{b.uh_remarks}&rdquo;</span>
                          )}
                        </div>
                        <div className="p-2.5 rounded-lg bg-white border border-slate-200">
                          <span className="text-slate-400 font-semibold block">3. FH-HR / Admin</span>
                          <span className="font-extrabold text-slate-800">{b.admin_hr_approval_status || 'PENDING'}</span>
                          {b.admin_hr_remarks && (
                            <span className="block text-[10px] italic text-slate-500 mt-0.5">&ldquo;{b.admin_hr_remarks}&rdquo;</span>
                          )}
                        </div>
                      </div>

                                            {/* Live 6-Digit Boarding OTP & Trip Status for Passenger */}
                      {b.boarding_otp && (
                        <div className="p-3.5 rounded-xl bg-blue-600 text-white flex flex-wrap items-center justify-between gap-3 shadow-sm">
                          <div>
                            <span className="text-[10px] font-extrabold uppercase tracking-wider text-blue-100 block">
                              {b.trip_started_at || b.status === 'IN_PROGRESS'
                                ? 'Trip In Progress'
                                : b.passenger_onboarded_at
                                ? 'Passenger Onboarded'
                                : 'Share 6-Digit Boarding OTP With Driver'}
                            </span>
                            <span className="text-xs text-blue-50">
                              {b.passenger_onboarded_at
                                ? 'OTP verified by Driver. Enjoy your ride!'
                                : 'Provide this OTP to your driver to confirm boarding & start trip.'}
                            </span>
                          </div>
                          <div className="px-4 py-1.5 rounded-lg bg-white text-blue-700 font-mono text-lg font-black tracking-widest">
                            {b.boarding_otp}
                          </div>
                        </div>
                      )}

                                            {b.status === 'COMPLETED' && (
                        <div className="p-3 rounded-lg bg-slate-900 text-white flex flex-wrap items-center justify-between gap-2 text-[11px]">
                          <span className="font-black">Trip Completed</span>
                          <span className="font-mono">
                            Odometer: {b.start_odometer_km || 0} → {b.end_odometer_km || 0} km •{' '}
                            <strong className="text-emerald-400">{b.shared_trip_id ? 'Vehicle Distance' : 'Total Distance'}: {b.shared_trip_id && b.start_odometer_km != null && b.end_odometer_km != null ? Number((Number(b.end_odometer_km)-Number(b.start_odometer_km)).toFixed(2)) : (b.billed_distance_km || 0)} km</strong>
                          </span>
                        </div>
                      )}

                                                {(b.status === 'DISPATCHED' || b.status === 'IN_PROGRESS' || b.trip_started_at) && b.status !== 'COMPLETED' && (
                            <a
                              href={`/track?tripId=${b.id}`}
                              target="_blank"
                              rel="noreferrer"
                              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-900 text-white text-[11px] font-black hover:bg-slate-800 transition"
                            >
                              Live GPS Radar →
                            </a>
                          )}
                      {/* Dispatched Vehicle & Driver Details (if allotted) */}
                      {(b.vehicles || b.drivers || b.status === 'DISPATCHED') && (
                        <div className="p-3 rounded-lg bg-emerald-50/70 border border-emerald-200 flex flex-wrap items-center justify-between gap-2 text-[11px]">
                          <div className="flex items-center gap-2 font-bold text-emerald-900">
                            <Car className="w-4 h-4 text-emerald-600" />
                            <span>
                              Allotted Cab: {b.vehicles?.registration_number || 'Assigned'} ({b.vehicles?.model || 'Vehicle'})
                            </span>
                          </div>
                          {b.drivers && (
                            <div className="flex items-center gap-1.5 font-semibold text-emerald-800">
                              <Phone className="w-3.5 h-3.5" />
                              <span>
                                Driver: {b.drivers.name} ({b.drivers.mobile_number})
                              </span>
                            </div>
                          )}
                        </div>
                      )}
                    </div>
                  );
                })}
            </div>
          </div>
        </div>
      )}

    </div>
  );
}
