from playwright.sync_api import sync_playwright, expect
from datetime import datetime, timedelta
from pathlib import Path
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
import os
import json, time
from urllib.parse import urlparse
# Build apps/web with NEXT_PUBLIC_API_BASE_URL=http://localhost:8081 and
# NEXT_PUBLIC_SHOW_DEMO_CREDENTIALS=true before running this test.
root = Path(__file__).resolve().parents[1]
out = root / 'apps/web/out'
assert out.is_dir(), 'Build the static app first.'
preview_dir = Path(os.environ.get('SMARTDRIVE_PREVIEW_DIR', str(root / 'docs/previews')))
preview_dir.mkdir(parents=True, exist_ok=True)
os.chdir(out)
class StaticHandler(SimpleHTTPRequestHandler):
  def do_GET(self):
    path = urlparse(self.path).path
    if path != '/' and not Path('.'+path).is_file() and Path('.'+path.rstrip('/')+'.html').is_file():
      self.path=path.rstrip('/')+'.html'
    super().do_GET()
  def log_message(self, *_): pass
server=ThreadingHTTPServer(('127.0.0.1',8765), StaticHandler)
Thread(target=server.serve_forever, daemon=True).start()
submitted=[]
errors=[]
with sync_playwright() as p:
  browser=p.chromium.launch(executable_path=os.environ.get('CHROMIUM_EXECUTABLE') or None,args=['--no-sandbox','--disable-gpu','--disable-dev-shm-usage'])
  page=browser.new_page(viewport={'width':1440,'height':1000}, device_scale_factor=1)
  page.on('pageerror', lambda err: errors.append(str(err)))
  def mock(route):
    req=route.request
    path=urlparse(req.url).path
    headers={'access-control-allow-origin':'*','access-control-allow-headers':'authorization,content-type','access-control-allow-methods':'GET,POST,OPTIONS'}
    def respond(body, status=200): route.fulfill(status=status,headers=headers,json=body)
    if req.method=='OPTIONS': route.fulfill(status=204,headers=headers);return
    if path=='/api/auth/login':
      data=req.post_data_json
      if data['email']!='employee@grasim.local' or data['password']!='Emp@2026': respond({'error':'Invalid email or password.'},401); return
      respond({'token':'mock-test-token','user':{'userId':'92b2d46a-6896-432a-9d33-717e4e716cf1','fullName':'Demo Employee','email':data['email'],'role':'EMPLOYEE_RIDER','siteId':'22222222-2222-2222-2222-222222222222','siteName':'Grasim GCD','employeeId':'DEMO-001','department':'Plant Operations','mobile':'9000000000','expiresAt':int(time.time())+3600}})
    elif path=='/api/config/booking-fields': respond({'fields':[]})
    elif path=='/api/users/approvers': respond({'fh_approvers':[{'id':'fh-default-test','email':'fh@smartdrive.local','full_name':'Demo FH'}],'uh_approvers':[{'id':'uh-default-test','email':'uh@smartdrive.local','full_name':'Demo UH'}]})
    elif path=='/api/bookings' and req.method=='POST':
      assert req.headers.get('authorization')=='Bearer mock-test-token'
      body=req.post_data_json
      submitted.append(body)
      respond({'booking_reference':'BK-TEST-0001','booking':{'booking_reference':'BK-TEST-0001'}} ,201)
    elif path=='/api/bookings/track':
      assert req.headers.get('authorization')=='Bearer mock-test-token'
      respond({'bookings':[{'id':'req1','booking_reference':'BK-TEST-0001','origin_location':'Bharuch Plant Gate 1','destination_location':'Bharuch Local','status':'PENDING','fh_approval_status':'NOT_REQUIRED','uh_approval_status':'NOT_REQUIRED','admin_hr_approval_status':'PENDING'}] if submitted else []})
    else: respond({'error':'unexpected endpoint '+path},404)
  page.route('http://localhost:8081/**',mock)
  page.goto('http://127.0.0.1:8765/book')
  expect(page).to_have_url('http://127.0.0.1:8765/login', timeout=15000)
  expect(page.get_by_role('heading',name='Welcome to SmartDrive')).to_be_visible()
  page.screenshot(path=str(preview_dir / 'login-desktop.png'),full_page=True)
  page.get_by_role('button',name='Demo Access Credentials').click()
  expect(page.get_by_role('heading',name='Demo Access Credentials')).to_be_visible()
  page.screenshot(path=str(preview_dir / 'demo-dialog.png'))
  page.get_by_role('button',name='Plant Employee Vehicle request').click()
  expect(page.locator('#email')).to_have_value('employee@grasim.local')
  expect(page.locator('#password')).to_have_value('Emp@2026')
  page.locator('#password').fill('incorrect')
  page.get_by_role('button',name='Sign in to portal').click()
  expect(page.locator('.login-error')).to_contain_text('Invalid email or password')
  expect(page).to_have_url('http://127.0.0.1:8765/login')
  page.locator('#password').fill('Emp@2026')
  page.get_by_role('button',name='Sign in to portal').click()
  expect(page).to_have_url('http://127.0.0.1:8765/book',timeout=15000)
  expect(page.get_by_role('heading',name='Vehicle Request Form')).to_be_visible()
  expect(page.get_by_placeholder('Full Name')).to_have_value('Demo Employee')
  expect(page.get_by_placeholder('e.g. EMP-1042')).to_have_value('DEMO-001')
  page.screenshot(path=str(preview_dir / 'request-desktop.png'),full_page=True)
  page.get_by_role('button',name='Bharuch Local',exact=True).click()
  page.locator('input[type=date]').first.fill((datetime.now()+timedelta(days=3)).strftime('%Y-%m-%d'))
  page.locator('textarea').fill('Sandbox test - official plant visit')
  page.get_by_role('button',name='Submit Vehicle Request',exact=True).click()
  expect(page.get_by_text('Vehicle Request Submitted (BK-TEST-0001)')).to_be_visible(timeout=10000)
  assert submitted[0]['employee_email']=='employee@grasim.local'
  page.get_by_role('button',name='My requests & status').click()
  expect(page.get_by_text('BK-TEST-0001',exact=True)).to_be_visible()
  page.get_by_role('button',name='Refresh',exact=True).click()
  page.keyboard.press('Escape')
  expect(page.get_by_role('heading',name='My requests & status')).not_to_be_visible()
  page.goto('http://127.0.0.1:8765/super-admin/sites')
  expect(page).to_have_url('http://127.0.0.1:8765/book',timeout=15000)
  page.reload()
  expect(page.get_by_role('heading',name='Vehicle Request Form')).to_be_visible()
  page.set_viewport_size({'width':390,'height':844})
  page.screenshot(path=str(preview_dir / 'request-mobile.png'),full_page=True)
  assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'), 'Mobile request overflow'
  page.get_by_role('button',name='Sign out').click()
  expect(page).to_have_url('http://127.0.0.1:8765/login',timeout=15000)
  page.screenshot(path=str(preview_dir / 'login-mobile.png'),full_page=True)
  assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'), 'Mobile login overflow'
  page.goto('http://127.0.0.1:8765/book')
  expect(page).to_have_url('http://127.0.0.1:8765/login',timeout=15000)
  assert not errors, errors
  print('PASS: direct-route guard, demo modal autofill, invalid password, employee redirect, prefill, authenticated submit, tracking, role guard, refresh, mobile width, logout. Mock API only.')
  browser.close()
server.shutdown()
