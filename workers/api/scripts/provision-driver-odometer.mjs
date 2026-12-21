import {createClient} from '@supabase/supabase-js';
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
