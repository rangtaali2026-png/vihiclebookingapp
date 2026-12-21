-- SmartDrive: demo/staging migration. Run in Supabase SQL Editor before deploying the Worker.
BEGIN;

CREATE TABLE IF NOT EXISTS public.smartdrive_local_areas (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    site_id uuid NOT NULL REFERENCES public.sites(id) ON DELETE CASCADE,
    area_name text NOT NULL CHECK (btrim(area_name) <> ''),
    kind text NOT NULL CHECK (kind IN ('PLANT','LOCAL')),
    corridor text NOT NULL CHECK (btrim(corridor) <> ''),
    is_active boolean NOT NULL DEFAULT true,
    UNIQUE (site_id, area_name)
);
ALTER TABLE public.smartdrive_local_areas ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.smartdrive_local_areas FROM anon, authenticated;
GRANT SELECT, INSERT, UPDATE ON public.smartdrive_local_areas TO service_role;

-- Initial names confirmed in the demo discussion. Admin must verify corridor suitability.
INSERT INTO public.smartdrive_local_areas(site_id,area_name,kind,corridor)
SELECT '11111111-1111-1111-1111-111111111111'::uuid, x.area_name,x.kind,x.corridor
FROM (VALUES
 ('Bharuch Plant Gate 1','PLANT','PLANT_GATE_1'),
 ('Zadeshwar','LOCAL','BHARUCH_CITY'),
 ('Shravan Chowkdi','LOCAL','BHARUCH_CITY'),
 ('Bharuch Railway Station','LOCAL','BHARUCH_CITY')
) AS x(area_name,kind,corridor)
WHERE EXISTS (SELECT 1 FROM public.sites WHERE id='11111111-1111-1111-1111-111111111111')
ON CONFLICT (site_id,area_name) DO NOTHING;

CREATE TABLE IF NOT EXISTS public.smartdrive_shared_trips (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    site_id uuid NOT NULL REFERENCES public.sites(id),
    vehicle_id uuid NOT NULL REFERENCES public.vehicles(id),
    driver_id uuid NOT NULL REFERENCES public.drivers(id),
    confirmed_by uuid NOT NULL REFERENCES auth.users(id),
    scheduled_start_time timestamptz NOT NULL,
    scheduled_end_time timestamptz NOT NULL,
    passenger_count integer NOT NULL CHECK (passenger_count>0),
    booking_count integer NOT NULL CHECK (booking_count>0),
    route_notes text,
    state text NOT NULL DEFAULT 'DISPATCHED' CHECK(state IN ('DISPATCHED','COMPLETED')),
    created_at timestamptz NOT NULL DEFAULT now(),
    completed_at timestamptz,
    CHECK(scheduled_end_time >= scheduled_start_time)
);
ALTER TABLE public.smartdrive_shared_trips ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.smartdrive_shared_trips FROM anon, authenticated;
GRANT SELECT, INSERT, UPDATE ON public.smartdrive_shared_trips TO service_role;

ALTER TABLE public.bookings
    ADD COLUMN IF NOT EXISTS pickup_area_id uuid REFERENCES public.smartdrive_local_areas(id),
    ADD COLUMN IF NOT EXISTS drop_area_id uuid REFERENCES public.smartdrive_local_areas(id),
    ADD COLUMN IF NOT EXISTS pool_route_key text,
    ADD COLUMN IF NOT EXISTS shared_trip_id uuid REFERENCES public.smartdrive_shared_trips(id);
CREATE INDEX IF NOT EXISTS smartdrive_bookings_pool_idx ON public.bookings(site_id,pool_route_key,scheduled_start_time);
CREATE INDEX IF NOT EXISTS smartdrive_bookings_shared_trip_idx ON public.bookings(shared_trip_id);

-- Authoritative classification on employee inserts, even for direct database API calls.
-- A free-text address is NOT evidence of geography: approved area IDs and HR review are required.
CREATE OR REPLACE FUNCTION app.smartdrive_classify_booking()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
DECLARE
    a public.smartdrive_local_areas%ROWTYPE;
    z public.smartdrive_local_areas%ROWTYPE;
    r text := upper(coalesce(auth.jwt()->'app_metadata'->>'role',''));
BEGIN
    IF r NOT IN ('EMPLOYEE_RIDER','EMPLOYEE','REQUESTER') THEN RETURN NEW; END IF;
    IF NEW.requester_id IS DISTINCT FROM auth.uid()
       OR NEW.site_id::text IS DISTINCT FROM (auth.jwt()->'app_metadata'->>'site_id')
       OR NEW.status::text IS DISTINCT FROM 'PENDING' THEN
       RAISE EXCEPTION 'Invalid employee booking ownership' USING ERRCODE='42501';
    END IF;
    IF NEW.shared_trip_id IS NOT NULL OR NEW.allotted_vehicle_id IS NOT NULL OR NEW.allotted_driver_id IS NOT NULL THEN
       RAISE EXCEPTION 'Only a controller can assign a trip' USING ERRCODE='42501';
    END IF;
    IF NEW.pickup_area_id IS NOT NULL THEN
      SELECT * INTO a FROM public.smartdrive_local_areas WHERE id=NEW.pickup_area_id AND site_id=NEW.site_id AND is_active;
      IF NOT FOUND THEN RAISE EXCEPTION 'Invalid pickup locality'; END IF;
    END IF;
    IF NEW.drop_area_id IS NOT NULL THEN
      SELECT * INTO z FROM public.smartdrive_local_areas WHERE id=NEW.drop_area_id AND site_id=NEW.site_id AND is_active;
      IF NOT FOUND THEN RAISE EXCEPTION 'Invalid drop locality'; END IF;
    END IF;
    NEW.is_outstation := a.id IS NULL OR z.id IS NULL;
    NEW.dh_approval_status := 'NOT_REQUIRED';
    NEW.admin_hr_approval_status := 'PENDING';
    NEW.pool_route_key := NULL;
    IF NEW.is_outstation THEN
      NEW.fh_approval_status := 'PENDING';
      NEW.uh_approval_status := 'PENDING';
      IF nullif(btrim(NEW.assigned_fh_approver_email),'') IS NULL OR nullif(btrim(NEW.assigned_uh_approver_email),'') IS NULL THEN
        RAISE EXCEPTION 'Select FH and UH approvers for outstation travel';
      END IF;
    ELSE
      NEW.fh_approval_status := 'NOT_REQUIRED';
      NEW.uh_approval_status := 'NOT_REQUIRED';
      NEW.assigned_fh_approver_id := NULL;
      NEW.assigned_uh_approver_id := NULL;
      NEW.assigned_fh_approver_email := NULL;
      NEW.assigned_uh_approver_email := NULL;
      NEW.assigned_fh_approver_name := NULL;
      NEW.assigned_uh_approver_name := NULL;
    END IF;
    IF NEW.booking_type::text='SHARED' AND NEW.trip_type::text='One Way Trip' THEN
      IF NEW.is_outstation THEN
        NEW.pool_route_key := 'EXACT:' || jsonb_build_array(lower(btrim(NEW.origin_location)),lower(btrim(NEW.destination_location)))::text;
      ELSIF a.kind='PLANT' AND z.kind='LOCAL' THEN
        NEW.pool_route_key := 'OUT:' || a.id::text || ':' || z.corridor;
      ELSIF a.kind='LOCAL' AND z.kind='PLANT' THEN
        NEW.pool_route_key := 'IN:' || z.id::text || ':' || a.corridor;
      ELSE
        NEW.pool_route_key := 'PAIR:' || a.id::text || ':' || z.id::text;
      END IF;
    END IF;
    RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION app.smartdrive_classify_booking() FROM PUBLIC,anon,authenticated;
DROP TRIGGER IF EXISTS smartdrive_classify_booking ON public.bookings;
CREATE TRIGGER smartdrive_classify_booking BEFORE INSERT ON public.bookings
FOR EACH ROW EXECUTE FUNCTION app.smartdrive_classify_booking();

-- Service-only transaction. Caller identity comes from the Worker's verified Supabase account.
CREATE OR REPLACE FUNCTION public.smartdrive_confirm_dispatch(
  p_site_id uuid,p_actor_id uuid,p_booking_ids uuid[],p_vehicle_id uuid,p_driver_id uuid,
  p_route_reviewed boolean,p_route_notes text DEFAULT NULL
) RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
DECLARE
  n integer; pax integer; first_start timestamptz; last_start timestamptz; last_end timestamptz;
  new_trip uuid; v public.vehicles%ROWTYPE; d public.drivers%ROWTYPE;
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM auth.users u WHERE u.id=p_actor_id
      AND u.raw_app_meta_data->>'site_id'=p_site_id::text
      AND upper(u.raw_app_meta_data->>'role') IN ('DISPATCHER','FH_HR_ADMIN','FLEET_ADMIN','PLANT_ADMIN')
  ) OR EXISTS (SELECT 1 FROM public.site_users s WHERE s.user_id=p_actor_id AND s.site_id=p_site_id AND NOT s.is_active) THEN
    RAISE EXCEPTION 'Plant dispatch permission required' USING ERRCODE='42501';
  END IF;
  IF p_booking_ids IS NULL OR cardinality(p_booking_ids)<1 OR cardinality(p_booking_ids)>52
     OR cardinality(p_booking_ids)<>(SELECT count(DISTINCT x) FROM unnest(p_booking_ids) x) THEN
    RAISE EXCEPTION 'Invalid booking selection';
  END IF;
  -- All confirm calls for a plant serialize; lock the actual assets and selected bookings too.
  PERFORM pg_advisory_xact_lock(hashtextextended(p_site_id::text,0));
  PERFORM 1 FROM public.bookings b WHERE b.site_id=p_site_id AND b.id=ANY(p_booking_ids) ORDER BY b.id FOR UPDATE;
  SELECT count(*),sum(b.passenger_count),min(b.scheduled_start_time),max(b.scheduled_start_time),max(b.scheduled_end_time)
    INTO n,pax,first_start,last_start,last_end
    FROM public.bookings b WHERE b.site_id=p_site_id AND b.id=ANY(p_booking_ids);
  IF n<>cardinality(p_booking_ids) OR pax IS NULL OR pax<1 OR first_start IS NULL OR last_end IS NULL OR last_end<=first_start THEN
    RAISE EXCEPTION 'Invalid or missing booking schedules';
  END IF;
  IF EXISTS (
    SELECT 1 FROM public.bookings b WHERE b.id=ANY(p_booking_ids) AND (
      b.status::text IS DISTINCT FROM 'APPROVED' OR b.admin_hr_approval_status::text IS DISTINCT FROM 'APPROVED'
      OR b.shared_trip_id IS NOT NULL OR b.allotted_driver_id IS NOT NULL OR b.allotted_vehicle_id IS NOT NULL
      OR b.scheduled_end_time IS NULL OR b.scheduled_end_time<=b.scheduled_start_time
      OR (coalesce(b.is_outstation,true) AND (b.fh_approval_status::text IS DISTINCT FROM 'APPROVED' OR b.uh_approval_status::text IS DISTINCT FROM 'APPROVED'))
      OR (SELECT count(*) FROM public.booking_passengers bp WHERE bp.booking_id=b.id)<>b.passenger_count
    )
  ) THEN RAISE EXCEPTION 'All requests must be approved, unassigned and have complete passenger manifests'; END IF;
  IF n>1 THEN
    IF NOT coalesce(p_route_reviewed,false) OR nullif(btrim(p_route_notes),'') IS NULL THEN
      RAISE EXCEPTION 'Review route and enter stop sequence or route notes';
    END IF;
    IF EXISTS (SELECT 1 FROM public.bookings b WHERE b.id=ANY(p_booking_ids) AND b.is_outstation=false AND (
      NOT EXISTS(SELECT 1 FROM public.smartdrive_local_areas a WHERE a.id=b.pickup_area_id AND a.site_id=p_site_id AND a.is_active)
      OR NOT EXISTS(SELECT 1 FROM public.smartdrive_local_areas a WHERE a.id=b.drop_area_id AND a.site_id=p_site_id AND a.is_active)
    )) THEN RAISE EXCEPTION 'A local area is no longer active; review booking before pooling'; END IF;
    IF last_start-first_start>interval '60 minutes'
      OR (first_start AT TIME ZONE 'Asia/Kolkata')::date<>(last_start AT TIME ZONE 'Asia/Kolkata')::date
      OR EXISTS (SELECT 1 FROM public.bookings b WHERE b.id=ANY(p_booking_ids) AND
        (b.booking_type::text IS DISTINCT FROM 'SHARED' OR b.trip_type::text IS DISTINCT FROM 'One Way Trip' OR b.pool_route_key IS NULL))
      OR (SELECT count(DISTINCT b.pool_route_key) FROM public.bookings b WHERE b.id=ANY(p_booking_ids))<>1 THEN
      RAISE EXCEPTION 'Pool requires same-direction shared one-way requests, same IST date and a maximum 60 minute window';
    END IF;
  END IF;
  SELECT * INTO v FROM public.vehicles WHERE id=p_vehicle_id AND site_id=p_site_id FOR UPDATE;
  IF NOT FOUND OR v.status::text NOT IN ('ACTIVE','AVAILABLE') OR v.seat_capacity IS NULL OR v.seat_capacity-1<pax THEN
    RAISE EXCEPTION 'Vehicle unavailable or passenger capacity exceeded';
  END IF;
  SELECT * INTO d FROM public.drivers WHERE id=p_driver_id AND site_id=p_site_id FOR UPDATE;
  IF NOT FOUND OR d.is_active IS DISTINCT FROM true OR d.duty_status::text IS DISTINCT FROM 'AVAILABLE' THEN
    RAISE EXCEPTION 'Driver is not available at this plant';
  END IF;
  IF EXISTS (SELECT 1 FROM public.bookings b
    WHERE b.site_id=p_site_id AND NOT(b.id=ANY(p_booking_ids))
    AND (b.allotted_vehicle_id=p_vehicle_id OR b.allotted_driver_id=p_driver_id)
    AND (b.status::text IN ('DISPATCHED','IN_PROGRESS') OR
      (b.status::text='APPROVED' AND b.scheduled_start_time<last_end+interval '30 minutes'
      AND coalesce(b.scheduled_end_time,b.scheduled_start_time+interval '2 hours')>first_start-interval '30 minutes'))
  ) THEN RAISE EXCEPTION 'Vehicle or driver has a conflicting booking'; END IF;
  INSERT INTO public.smartdrive_shared_trips
    (site_id,vehicle_id,driver_id,confirmed_by,scheduled_start_time,scheduled_end_time,passenger_count,booking_count,route_notes)
    VALUES (p_site_id,p_vehicle_id,p_driver_id,p_actor_id,first_start,last_end,pax,n,p_route_notes)
    RETURNING id INTO new_trip;
  UPDATE public.bookings SET shared_trip_id=new_trip,allotted_vehicle_id=p_vehicle_id,
    allotted_driver_id=p_driver_id,status='DISPATCHED',updated_at=now()
    WHERE site_id=p_site_id AND id=ANY(p_booking_ids);
  UPDATE public.drivers SET duty_status='ON_TRIP' WHERE id=p_driver_id AND site_id=p_site_id;
  RETURN new_trip;
END $$;
REVOKE ALL ON FUNCTION public.smartdrive_confirm_dispatch(uuid,uuid,uuid[],uuid,uuid,boolean,text) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.smartdrive_confirm_dispatch(uuid,uuid,uuid[],uuid,uuid,boolean,text) TO service_role;

-- Keep the shared trip active until every member booking is terminal.
CREATE OR REPLACE FUNCTION app.smartdrive_release_shared_trip()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
BEGIN
  IF NEW.status::text NOT IN ('COMPLETED','CANCELLED','REJECTED') THEN RETURN NEW; END IF;
  IF NEW.shared_trip_id IS NOT NULL THEN
    PERFORM 1 FROM public.smartdrive_shared_trips WHERE id=NEW.shared_trip_id FOR UPDATE;
    IF EXISTS(SELECT 1 FROM public.bookings WHERE shared_trip_id=NEW.shared_trip_id AND status::text NOT IN ('COMPLETED','CANCELLED','REJECTED')) THEN RETURN NEW; END IF;
    UPDATE public.smartdrive_shared_trips SET state='COMPLETED',completed_at=now()
      WHERE id=NEW.shared_trip_id AND state='DISPATCHED';
  END IF;
  UPDATE public.drivers d SET duty_status='AVAILABLE'
    WHERE d.id=NEW.allotted_driver_id AND d.duty_status::text='ON_TRIP'
      AND NOT EXISTS(SELECT 1 FROM public.bookings b WHERE b.allotted_driver_id=d.id AND b.status::text IN ('DISPATCHED','IN_PROGRESS'));
  RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION app.smartdrive_release_shared_trip() FROM PUBLIC,anon,authenticated;
DROP TRIGGER IF EXISTS smartdrive_release_shared_trip ON public.bookings;
CREATE TRIGGER smartdrive_release_shared_trip AFTER UPDATE OF status ON public.bookings
FOR EACH ROW EXECUTE FUNCTION app.smartdrive_release_shared_trip();

-- Protect against legacy completion code releasing a driver while another rider remains active.
CREATE OR REPLACE FUNCTION app.smartdrive_guard_driver_release()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
BEGIN
  IF NEW.duty_status::text='AVAILABLE' AND OLD.duty_status::text='ON_TRIP'
     AND EXISTS(SELECT 1 FROM public.bookings b WHERE b.allotted_driver_id=NEW.id AND b.status::text IN ('DISPATCHED','IN_PROGRESS')) THEN
    NEW.duty_status := OLD.duty_status;
  END IF;
  RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION app.smartdrive_guard_driver_release() FROM PUBLIC,anon,authenticated;
DROP TRIGGER IF EXISTS smartdrive_guard_driver_release ON public.drivers;
CREATE TRIGGER smartdrive_guard_driver_release BEFORE UPDATE OF duty_status ON public.drivers
FOR EACH ROW EXECUTE FUNCTION app.smartdrive_guard_driver_release();

COMMIT;
