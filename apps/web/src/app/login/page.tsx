'use client';

import React, { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { fetchApi } from '@/lib/api';
import { homeForRole, useAuth, type UserSession } from '@/lib/auth-context';
import { ClientBrand, PartnerBrand } from '@/components/Branding';
import { ArrowRight, CarFront, CalendarCheck2, Route, ShieldCheck, Mail, LockKeyhole, Eye, EyeOff, HelpCircle, X, KeyRound, ChevronRight, Copy, Check } from 'lucide-react';

// These are test-only accounts. They must be provisioned in a sandbox Supabase
// project; selecting a preset never bypasses password verification.
const SHOW_DEMO = process.env.NEXT_PUBLIC_SHOW_DEMO_CREDENTIALS === 'true' ||
  (process.env.NODE_ENV === 'development' && process.env.NEXT_PUBLIC_SHOW_DEMO_CREDENTIALS !== 'false');

const DEMO_CREDENTIALS = [
  { title: 'Plant Employee', email: 'employee@grasim.local', pass: 'Emp@2026', description: 'Vehicle request & personal booking status' },
  { title: 'Super Admin', email: 'superadmin@smartdrive.local', pass: 'Admin@2026', description: 'Plant and platform settings' },
  { title: 'Ride Controller (Dahej)', email: 'fleet.dahej@smartdrive.local', pass: 'Fleet@2026', description: 'Dispatch and fleet operations' },
  { title: 'Functional Head', email: 'fh@smartdrive.local', pass: 'Approver@2026', description: 'Outstation FH approval' },
  { title: 'Unit Head', email: 'uh@smartdrive.local', pass: 'Approver@2026', description: 'Outstation UH approval' },
  { title: 'FH-HR / Admin', email: 'hr@smartdrive.local', pass: 'Approver@2026', description: 'Final sign-off and allotment' },
];

export default function LoginPage() {
  const router = useRouter();
  const { login } = useAuth();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [showDemo, setShowDemo] = useState(false);
  const [copied, setCopied] = useState('');

  useEffect(() => {
    const close = (e: KeyboardEvent) => { if (e.key === 'Escape') setShowDemo(false); };
    window.addEventListener('keydown', close);
    return () => window.removeEventListener('keydown', close);
  }, []);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError('');
    try {
      const res = await fetchApi<{ token: string; user: UserSession }>('/api/auth/login', {
        method: 'POST',
        body: JSON.stringify({ email: email.trim().toLowerCase(), password })
      });
      if (!res?.token || !res.user?.userId || !res.user?.expiresAt) {
        throw new Error('The authentication service did not return a valid session.');
      }
      login(res.user, res.token);
      router.replace(homeForRole(res.user.role));
    } catch (err: any) {
      setError(err?.message || 'Unable to sign in. Try again.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <main className="login-page">
      <section className="login-shell">
        <div className="login-visual">
          <div className="login-visual-overlay" />
          <div className="login-visual-content">
            <div className="visual-brand"><span><CarFront size={25} /></span> SmartDrive</div>
            <div className="visual-copy">
              <p className="visual-kicker">GRASIM CELLULOSIC DIVISION</p>
              <h1>Every journey.<br />Better connected.</h1>
              <p>One place to request your plant transport, track approvals and get moving.</p>
            </div>
            <div className="visual-features">
              <div><CalendarCheck2 /><span>Easy booking</span></div>
              <div><ShieldCheck /><span>Approval tracking</span></div>
              <div><Route /><span>Fleet coordination</span></div>
            </div>
          </div>
        </div>
        <div className="login-panel">
          <div className="login-brand-row"><ClientBrand /><PartnerBrand /></div>
          <div className="login-welcome">
            <h2>Welcome to SmartDrive</h2>
            <p>Sign in with your corporate account to continue.</p>
          </div>
          {error && <div role="alert" className="login-error">{error}</div>}
          <form onSubmit={handleSubmit} className="login-form">
            <label htmlFor="email">Corporate email</label>
            <div className="login-input"><Mail size={19} /><input id="email" type="email" required autoComplete="username" placeholder="name@company.com" value={email} onChange={e => setEmail(e.target.value)} /></div>
            <label htmlFor="password">Password</label>
            <div className="login-input"><LockKeyhole size={19} /><input id="password" type={showPassword ? 'text' : 'password'} required autoComplete="current-password" placeholder="Enter your password" value={password} onChange={e => setPassword(e.target.value)} /><button className="password-toggle" type="button" onClick={() => setShowPassword(!showPassword)} aria-label={showPassword ? 'Hide password' : 'Show password'}>{showPassword ? <EyeOff size={18} /> : <Eye size={18} />}</button></div>
            <button type="submit" disabled={loading} className="login-submit">{loading ? 'Signing in…' : 'Sign in to portal'} <ArrowRight size={19} /></button>
          </form>
          <div className="login-secondary">
            {SHOW_DEMO && (
              <button type="button" onClick={() => setShowDemo(true)} className="demo-trigger"><KeyRound size={18} /><span><strong>Demo Access Credentials</strong><small>Choose an employee or staff account</small></span><ChevronRight size={18} /></button>
            )}
            <a href="/driver" className="driver-link"><CarFront size={17} /> Driver sign in <ArrowRight size={15} /></a>
          </div>
          <div className="login-footer"><ShieldCheck size={15} /> Corporate mobility portal</div>
        </div>
      </section>
      {showDemo && (
        <div className="dialog-backdrop" onClick={() => setShowDemo(false)}>
          <section className="demo-dialog" role="dialog" aria-modal="true" aria-labelledby="demo-heading" onClick={e => e.stopPropagation()}>
            <div className="flex items-start justify-between gap-4">
              <div><h2 id="demo-heading" className="text-xl font-extrabold text-slate-900">Demo Access Credentials</h2><p className="text-sm text-slate-500 mt-1">Choose an account to fill the sign-in form. Sandbox access only.</p></div>
              <button type="button" aria-label="Close demo credentials" onClick={() => setShowDemo(false)} className="p-2 rounded-lg hover:bg-slate-100"><X size={20} /></button>
            </div>
            <div className="demo-list">
              {DEMO_CREDENTIALS.map((cred, i) => (
                <div key={cred.email} className={`demo-entry ${i === 0 ? 'demo-featured' : ''}`}>
                  <button type="button" className="demo-select" onClick={() => { setEmail(cred.email); setPassword(cred.pass); setError(''); setShowDemo(false); }}>
                    <strong>{cred.title}</strong><small>{cred.description}</small>
                    <span className="demo-credential">{cred.email} <span> / </span> {cred.pass}</span>
                  </button>
                  <button type="button" title="Copy credentials" aria-label={'Copy ' + cred.title + ' credentials'} className="demo-copy" onClick={async () => {
                    try { await navigator.clipboard.writeText(cred.email + '\n' + cred.pass); setCopied(cred.email); setTimeout(() => setCopied(''), 1500); } catch { setCopied(''); }
                  }}>{copied === cred.email ? <Check size={17} /> : <Copy size={17} />}</button>
                </div>
              ))}
            </div>
          </section>
        </div>
      )}
    </main>
  );
}
