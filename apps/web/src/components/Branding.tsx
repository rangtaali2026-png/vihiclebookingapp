'use client';
import { useState } from 'react';

export function ClientBrand({ compact = false }: { compact?: boolean }) {
  const [missing, setMissing] = useState(false);
  return (
    <div className={compact ? 'brand-client compact' : 'brand-client'}>
      {!missing ? (
        // The supplied logo is used as-is; the wordmark remains available if not yet installed.
        <img src="/branding/grasim-logo.webp" alt="Aditya Birla Cellulosic Fibres" onError={() => setMissing(true)} />
      ) : (
        <div className="brand-client-fallback"><strong>GRASIM</strong><span>Cellulosic Division</span></div>
      )}
    </div>
  );
}

export function PartnerBrand() {
  return (
    <div className="partner-brand"><span>Technology partner</span><img src="/branding/spandan-logo.webp" alt="Spandan IT Peripherals" /></div>
  );
}
