#!/usr/bin/env python3
"""Demo-only PIN compatibility for the unified SmartDrive driver portal."""
import argparse
from pathlib import Path
from datetime import datetime
import shutil

parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--apply',action='store_true')
args=parser.parse_args()
root=Path.cwd()
worker=root/'workers/api/src/index.ts'
provisioner=root/'workers/api/scripts/provision-demo-driver-pin.mjs'
if not worker.is_file(): raise SystemExit('Run from the project root.')
s=worker.read_text()
if 'smartdrive_driver_action' not in s or 'Driver mobile login backed by a dedicated Supabase Auth account.' not in s:
    raise SystemExit('Apply the unified trip odometer patch first.')
a="        const {data,error:loginError}=await auth.auth.signInWithPassword({email:'driver-'+d.id+'@smartdrive.local',password:pass});"
if s.count(a)!=1 or provisioner.exists(): raise SystemExit('Already patched or source mismatch. No files changed.')
s=s.replace(a,"""        // Demo-only compatibility PIN: retain real, distinct Auth identities and
        // never lower the project's password policy. A secret is required to enable it.
        const demoKey=(env as any).DEMO_DRIVER_PIN_KEY;
        const demoPin=pass==='12345';
        let authPassword=pass;
        if(demoPin){
          if(env.SUPABASE_URL.replace(/\\/+$/,'')!=='https://uylsnmghommcvsxejyru.supabase.co' ||
             d.site_id!=='11111111-1111-1111-1111-111111111111' || typeof demoKey!=='string' || !/^[a-f0-9]{64}$/.test(demoKey))
            return jsonResponse({error:'Invalid driver mobile or password.'},401,corsHeaders);
          const enc=new TextEncoder();
          const key=await crypto.subtle.importKey('raw',enc.encode(demoKey),{name:'HMAC',hash:'SHA-256'},false,['sign']);
          const mac=await crypto.subtle.sign('HMAC',key,enc.encode('smartdrive-demo-driver-v1:'+d.site_id+':'+d.id));
          authPassword='Sd1!'+Array.from(new Uint8Array(mac),x=>x.toString(16).padStart(2,'0')).join('');
        }
        const {data,error:loginError}=await auth.auth.signInWithPassword({email:'driver-'+d.id+'@smartdrive.local',password:authPassword});""")
a="if(loginError || !data.user || !data.session || corporateRole(data.user)!=='DRIVER'"
if s.count(a)!=1: raise SystemExit('Login guard mismatch. No files changed.')
s=s.replace(a,"if(loginError || !data.user || !data.session || (demoPin && data.user.app_metadata?.demo_pin_enabled!==true) || corporateRole(data.user)!=='DRIVER'")
script=r'''// Provision ONLY active drivers in the explicitly confirmed Grasim DEMO project.
// Existing matching DRIVER accounts are intentionally rotated; no other Auth user is changed.
import {createClient} from '@supabase/supabase-js';
import {createHmac} from 'node:crypto';
const {SUPABASE_URL,SUPABASE_SERVICE_ROLE_KEY,DEMO_DRIVER_PIN_KEY,CONFIRM_DEMO_DRIVER_PIN}=process.env;
const site='11111111-1111-1111-1111-111111111111';
if(CONFIRM_DEMO_DRIVER_PIN!=='DEMO-ONLY' || SUPABASE_URL!=='https://uylsnmghommcvsxejyru.supabase.co' || !SUPABASE_SERVICE_ROLE_KEY || !/^[a-f0-9]{64}$/.test(DEMO_DRIVER_PIN_KEY||''))
  throw new Error('Requires the confirmed demo project, service-role key and 64-character random demo PIN key.');
const admin=createClient(SUPABASE_URL,SUPABASE_SERVICE_ROLE_KEY,{auth:{persistSession:false,autoRefreshToken:false}});
const {data:drivers,error,count}=await admin.from('drivers').select('id,name,site_id',{count:'exact'}).eq('site_id',site).eq('is_active',true).order('id').limit(1000);
if(error) throw error;
if(!drivers?.length || count!==drivers.length) throw new Error('Driver inventory is empty or incomplete.');
const users=[];
for(let page=1;page<=100;page++){
  const {data,error:err}=await admin.auth.admin.listUsers({page,perPage:1000});
  if(err) throw err;
  users.push(...data.users);
  if(data.users.length<1000) break;
  if(page===100) throw new Error('Account list exceeds supported scan limit.');
}
// Validate all existing account matches before doing any writes.
const targets=drivers.map(d=>{
  const email='driver-'+d.id+'@smartdrive.local';
  const existing=users.find(u=>u.email?.toLowerCase()===email);
  if(existing && (existing.app_metadata?.role!=='DRIVER'||existing.app_metadata?.site_id!==site||existing.app_metadata?.driver_id!==d.id))
    throw new Error('Refusing to modify non-matching Auth account '+email);
  return {d,email,existing};
});
for(const {d,email,existing} of targets){
  const password='Sd1!'+createHmac('sha256',DEMO_DRIVER_PIN_KEY).update('smartdrive-demo-driver-v1:'+site+':'+d.id).digest('hex');
  const app_metadata={...(existing?.app_metadata||{}),role:'DRIVER',site_id:site,driver_id:d.id,demo_pin_enabled:true};
  const result=existing
    ? await admin.auth.admin.updateUserById(existing.id,{password,app_metadata})
    : await admin.auth.admin.createUser({email,password,email_confirm:true,app_metadata,user_metadata:{full_name:d.name}});
  if(result.error) throw new Error('Driver provision failed for '+d.name+': '+result.error.message);
  console.log((existing?'Updated ':'Created ')+d.name+' (DEMO DRIVER)');
}
console.log('Demo PIN provisioned for '+targets.length+' active drivers. Do not use with actual plant data.');
'''
print('Will update',worker.relative_to(root))
print('Will create',provisioner.relative_to(root))
if args.apply:
    backup=Path.home()/('smartdrive-demo-pin-backup-'+datetime.now().strftime('%Y%m%d-%H%M%S-%f'))/worker.relative_to(root)
    backup.parent.mkdir(parents=True,exist_ok=True)
    shutil.copy2(worker,backup)
    worker.write_text(s)
    provisioner.write_text(script)
    print('Applied; original Worker backed up:',backup)
else:
    print('Dry run passed. Use --apply for the demo project only.')
