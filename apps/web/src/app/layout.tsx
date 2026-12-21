import type { Metadata } from 'next';
import './globals.css';
import { AuthProvider } from '@/lib/auth-context';
import SessionGate from '@/components/SessionGate';

export const metadata: Metadata = {
  manifest: '/manifest.json',
  title: 'SmartDrive | Grasim Plant Mobility',
  description: 'Employee vehicle requisition and industrial fleet management.',
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-screen antialiased">
        <AuthProvider><SessionGate>{children}</SessionGate></AuthProvider>
      </body>
    </html>
  );
}
