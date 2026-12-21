-- SmartDrive demo/staging: one odometer pair per physical trip.
-- Requires the existing shared-trip migration and schema-qualified legacy triggers.
BEGIN;

ALTER TABLE public.smartdrive_shared_trips
  ADD COLUMN IF NOT EXISTS trip_started_at timestamptz,
  ADD COLUMN IF NOT EXISTS start_odometer_km numeric(12,2),
  ADD COLUMN IF NOT EXISTS end_odometer_km numeric(12,2),
  ADD COLUMN IF NOT EXISTS billed_distance_km numeric(12,2);
ALTER TABLE public.bookings ADD COLUMN IF NOT EXISTS smartdrive_otp_attempts integer NOT NULL DEFAULT 0;
ALTER TABLE public.vehicles ADD COLUMN IF NOT EXISTS current_odometer_km numeric(12,2);

-- Do not fabricate a shared opening reading for a journey already started in the old portal.
DO $preflight$
BEGIN
  IF EXISTS (SELECT 1 FROM public.smartdrive_shared_trips t
    JOIN public.bookings b ON b.shared_trip_id=t.id
    WHERE t.state='DISPATCHED' AND t.trip_started_at IS NULL AND b.trip_started_at IS NOT NULL)
  THEN RAISE EXCEPTION 'Finish or reconcile running legacy shared trips before migrating'; END IF;
END;
$preflight$;

CREATE OR REPLACE FUNCTION public.smartdrive_driver_action(
  p_actor_id uuid, p_booking_id uuid, p_action text,
  p_otp text DEFAULT NULL, p_odometer numeric DEFAULT NULL
) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path='pg_catalog, pg_temp' AS $body$
DECLARE
  b public.bookings%ROWTYPE;
  t public.smartdrive_shared_trips%ROWTYPE;
  d public.drivers%ROWTYPE;
  site uuid;
  driver uuid;
  group_id uuid;
  ts timestamptz := clock_timestamp();
  opened timestamptz;
  start_km numeric;
  dist numeric;
  head_id uuid;
  member_count integer;
  pax_count integer;
BEGIN
  SELECT b0.site_id,b0.allotted_driver_id,b0.shared_trip_id INTO site,driver,group_id
    FROM public.bookings b0 WHERE b0.id=p_booking_id;
  IF NOT FOUND OR driver IS NULL OR NOT EXISTS (
    SELECT 1 FROM auth.users u WHERE u.id=p_actor_id
      AND upper(u.raw_app_meta_data->>'role')='DRIVER'
      AND u.raw_app_meta_data->>'driver_id'=driver::text
      AND u.raw_app_meta_data->>'site_id'=site::text
      AND (u.banned_until IS NULL OR u.banned_until<=ts)
  ) THEN RAISE EXCEPTION 'Driver not authorized for this booking' USING ERRCODE='42501'; END IF;

  -- Serialize with this plant's smart dispatch and all other driver actions.
  PERFORM pg_advisory_xact_lock(hashtextextended(site::text,0));
  SELECT * INTO d FROM public.drivers WHERE id=driver AND site_id=site FOR UPDATE;
  IF NOT FOUND OR d.is_active IS DISTINCT FROM true THEN
    RAISE EXCEPTION 'Driver is inactive' USING ERRCODE='42501';
  END IF;
  IF group_id IS NOT NULL THEN
    SELECT * INTO t FROM public.smartdrive_shared_trips WHERE id=group_id AND site_id=site AND driver_id=driver FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'Shared trip not assigned to this driver'; END IF;
    PERFORM 1 FROM public.bookings WHERE shared_trip_id=group_id ORDER BY id FOR UPDATE;
  ELSE
    PERFORM 1 FROM public.bookings WHERE id=p_booking_id FOR UPDATE;
  END IF;
  SELECT * INTO b FROM public.bookings WHERE id=p_booking_id;
  IF NOT FOUND OR b.site_id IS DISTINCT FROM site OR b.allotted_driver_id IS DISTINCT FROM driver
     OR b.shared_trip_id IS DISTINCT FROM group_id OR b.allotted_vehicle_id IS NULL
     OR (group_id IS NOT NULL AND b.allotted_vehicle_id IS DISTINCT FROM t.vehicle_id)
  THEN RAISE EXCEPTION 'Booking assignment changed; refresh your trips'; END IF;

  -- A repeated closing request is idempotent, not another odometer update.
  IF p_action='end' AND b.status::text='COMPLETED' THEN
    IF group_id IS NOT NULL AND t.state='COMPLETED' AND t.end_odometer_km=p_odometer THEN
      SELECT count(*),coalesce(sum(passenger_count),0) INTO member_count,pax_count FROM public.bookings WHERE shared_trip_id=t.id AND status::text='COMPLETED';
      RETURN jsonb_build_object('success',true,'billed_distance_km',t.billed_distance_km,'booking_count',member_count,'passenger_count',pax_count);
    ELSIF group_id IS NULL AND b.end_odometer_km=p_odometer AND b.trip_ended_at IS NOT NULL THEN
      RETURN jsonb_build_object('success',true,'billed_distance_km',b.billed_distance_km,'booking_count',1,'passenger_count',b.passenger_count);
    END IF;
  END IF;
  IF b.status::text NOT IN ('DISPATCHED','IN_PROGRESS') OR (group_id IS NOT NULL AND t.state<>'DISPATCHED') THEN
    RAISE EXCEPTION 'Trip is not active'; END IF;
  IF group_id IS NOT NULL AND EXISTS (
    SELECT 1 FROM public.bookings m WHERE m.shared_trip_id=group_id
      AND m.status::text IN ('DISPATCHED','IN_PROGRESS')
      AND (m.site_id IS DISTINCT FROM site OR m.allotted_driver_id IS DISTINCT FROM driver OR m.allotted_vehicle_id IS DISTINCT FROM t.vehicle_id)
  ) THEN RAISE EXCEPTION 'Shared trip contains an inconsistent assignment'; END IF;

  opened := CASE WHEN group_id IS NULL THEN b.trip_started_at ELSE t.trip_started_at END;
  start_km := CASE WHEN group_id IS NULL THEN b.start_odometer_km ELSE t.start_odometer_km END;

  IF p_action='send' THEN
    IF b.passenger_onboarded_at IS NOT NULL THEN RETURN jsonb_build_object('success',true); END IF;
    IF p_otp IS NULL OR p_otp !~ '^[0-9]{6}$' THEN RAISE EXCEPTION 'Invalid OTP'; END IF;
    IF b.otp_sent_at IS NOT NULL AND b.otp_sent_at>ts-interval '30 seconds' THEN
      RETURN jsonb_build_object('error','Please wait 30 seconds before resending OTP');
    END IF;
    UPDATE public.bookings SET boarding_otp=(jsonb_populate_record(NULL::public.bookings,jsonb_build_object('boarding_otp',p_otp))).boarding_otp,otp_sent_at=ts,smartdrive_otp_attempts=0,updated_at=ts WHERE id=b.id;
    RETURN jsonb_build_object('success',true);
  ELSIF p_action='verify' THEN
    IF b.passenger_onboarded_at IS NOT NULL THEN RETURN jsonb_build_object('success',true,'trip_started',opened IS NOT NULL); END IF;
    IF b.otp_sent_at IS NULL OR b.otp_sent_at<ts-interval '10 minutes' OR b.smartdrive_otp_attempts>=5 THEN
      RETURN jsonb_build_object('error','OTP expired or attempts exhausted. Send a new OTP.');
    END IF;
    IF p_otp IS NULL OR p_otp !~ '^[0-9]{6}$' OR b.boarding_otp::text IS DISTINCT FROM p_otp THEN
      UPDATE public.bookings SET smartdrive_otp_attempts=smartdrive_otp_attempts+1 WHERE id=b.id;
      RETURN jsonb_build_object('error','Invalid boarding OTP');
    END IF;
    UPDATE public.bookings SET passenger_onboarded_at=ts,boarding_otp=NULL,
      trip_started_at=coalesce(opened,trip_started_at),
      start_odometer_km=CASE WHEN opened IS NULL THEN start_odometer_km ELSE start_km END,updated_at=ts WHERE id=b.id;
    RETURN jsonb_build_object('success',true,'trip_started',opened IS NOT NULL);
  ELSIF p_action='start' THEN
    IF b.passenger_onboarded_at IS NULL THEN RAISE EXCEPTION 'Verify booking OTP before starting'; END IF;
    IF opened IS NOT NULL THEN
      -- Already started: a second device cannot replace the opening reading.
      RETURN jsonb_build_object('success',true,'trip_started',true,'start_odometer_km',start_km);
    END IF;
    IF p_odometer IS NULL OR p_odometer<0 OR p_odometer>99999999 OR p_odometer<>trunc(p_odometer,2) THEN
      RAISE EXCEPTION 'Enter a valid non-negative opening odometer (up to two decimals)';
    END IF;
    IF group_id IS NOT NULL THEN
      UPDATE public.smartdrive_shared_trips SET trip_started_at=ts,start_odometer_km=p_odometer WHERE id=group_id;
    END IF;
    UPDATE public.bookings SET trip_started_at=ts,start_odometer_km=p_odometer,updated_at=ts
      WHERE ((group_id IS NOT NULL AND shared_trip_id=group_id) OR (group_id IS NULL AND id=b.id))
        AND status::text IN ('DISPATCHED','IN_PROGRESS') AND passenger_onboarded_at IS NOT NULL;
    RETURN jsonb_build_object('success',true,'trip_started',true,'start_odometer_km',p_odometer);
  ELSIF p_action='end' THEN
    IF opened IS NULL OR start_km IS NULL THEN RAISE EXCEPTION 'Start the trip before ending it'; END IF;
    IF p_odometer IS NULL OR p_odometer<start_km OR p_odometer>99999999 OR p_odometer<>trunc(p_odometer,2) THEN
      RAISE EXCEPTION 'Closing odometer must be valid and not less than opening odometer';
    END IF;
    IF EXISTS (SELECT 1 FROM public.bookings m
      WHERE ((group_id IS NOT NULL AND m.shared_trip_id=group_id) OR (group_id IS NULL AND m.id=b.id))
      AND m.status::text IN ('DISPATCHED','IN_PROGRESS') AND m.passenger_onboarded_at IS NULL)
    THEN RAISE EXCEPTION 'Verify every active booking OTP before closing the vehicle trip; request controller cancellation for a no-show'; END IF;
    IF group_id IS NOT NULL AND EXISTS (SELECT 1 FROM public.bookings WHERE shared_trip_id=group_id AND status::text NOT IN ('DISPATCHED','IN_PROGRESS','COMPLETED','CANCELLED','REJECTED')) THEN
      RAISE EXCEPTION 'Shared trip has a member with an unexpected status'; END IF;
    dist := p_odometer-start_km;
    SELECT count(*),coalesce(sum(passenger_count),0) INTO member_count,pax_count FROM public.bookings
      WHERE ((group_id IS NOT NULL AND shared_trip_id=group_id) OR (group_id IS NULL AND id=b.id))
      AND status::text IN ('DISPATCHED','IN_PROGRESS');
    SELECT id INTO head_id FROM public.bookings
      WHERE ((group_id IS NOT NULL AND shared_trip_id=group_id) OR (group_id IS NULL AND id=b.id))
      AND status::text IN ('DISPATCHED','IN_PROGRESS')
      ORDER BY scheduled_start_time,id LIMIT 1;
    IF group_id IS NOT NULL THEN
      UPDATE public.smartdrive_shared_trips SET end_odometer_km=p_odometer,billed_distance_km=dist WHERE id=group_id;
    END IF;
    -- Retain same readings for each booking. Attribute distance to one booking
    -- for legacy exports only; do not triple-count physical vehicle kilometres.
    UPDATE public.bookings SET status='COMPLETED',start_odometer_km=start_km,end_odometer_km=p_odometer,
      billed_distance_km=CASE WHEN id=head_id THEN dist ELSE 0 END,
      trip_ended_at=ts,boarding_otp=NULL,updated_at=ts
      WHERE ((group_id IS NOT NULL AND shared_trip_id=group_id) OR (group_id IS NULL AND id=b.id))
        AND status::text IN ('DISPATCHED','IN_PROGRESS');
    IF group_id IS NOT NULL THEN
      UPDATE public.smartdrive_shared_trips SET state='COMPLETED',completed_at=coalesce(completed_at,ts) WHERE id=group_id;
    END IF;
    UPDATE public.vehicles SET current_odometer_km=p_odometer WHERE id=b.allotted_vehicle_id AND site_id=site;
    UPDATE public.drivers SET duty_status='AVAILABLE' WHERE id=driver AND site_id=site AND duty_status::text='ON_TRIP'
      AND NOT EXISTS (SELECT 1 FROM public.bookings WHERE allotted_driver_id=driver AND status::text IN ('DISPATCHED','IN_PROGRESS'));
    RETURN jsonb_build_object('success',true,'billed_distance_km',dist,'booking_count',member_count,'passenger_count',pax_count);
  END IF;
  RAISE EXCEPTION 'Unsupported driver action';
END;
$body$;
REVOKE ALL ON FUNCTION public.smartdrive_driver_action(uuid,uuid,text,text,numeric) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.smartdrive_driver_action(uuid,uuid,text,text,numeric) TO service_role;
-- Prevent old per-booking completion routes from bypassing shared closing readings.
CREATE OR REPLACE FUNCTION app.smartdrive_guard_shared_completion()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path='pg_catalog, pg_temp' AS $guard$
BEGIN
  IF OLD.shared_trip_id IS NULL THEN RETURN NEW; END IF;
  IF NEW.shared_trip_id IS DISTINCT FROM OLD.shared_trip_id THEN
    RAISE EXCEPTION 'A confirmed booking cannot be detached from its physical trip';
  END IF;
  IF NEW.status IS DISTINCT FROM OLD.status THEN
    IF NEW.status::text='COMPLETED' AND NOT EXISTS (
      SELECT 1 FROM public.smartdrive_shared_trips t WHERE t.id=OLD.shared_trip_id
        AND t.trip_started_at IS NOT NULL AND t.start_odometer_km IS NOT NULL AND t.end_odometer_km IS NOT NULL
    ) THEN RAISE EXCEPTION 'Close the vehicle trip with its final odometer reading'; END IF;
    IF NEW.status::text IN ('CANCELLED','REJECTED') AND OLD.passenger_onboarded_at IS NOT NULL
      AND OLD.status::text IN ('DISPATCHED','IN_PROGRESS') THEN
      RAISE EXCEPTION 'An onboarded booking cannot be cancelled; close the physical trip instead';
    END IF;
  END IF;
  RETURN NEW;
END;
$guard$;
REVOKE ALL ON FUNCTION app.smartdrive_guard_shared_completion() FROM PUBLIC, anon, authenticated;
DROP TRIGGER IF EXISTS smartdrive_guard_shared_completion ON public.bookings;
CREATE TRIGGER smartdrive_guard_shared_completion BEFORE UPDATE OF status,shared_trip_id ON public.bookings
FOR EACH ROW EXECUTE FUNCTION app.smartdrive_guard_shared_completion();
NOTIFY pgrst, 'reload schema';
COMMIT;
