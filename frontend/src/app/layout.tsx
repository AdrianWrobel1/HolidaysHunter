import type { Metadata, Viewport } from 'next';
import { Inter } from 'next/font/google';

import { BottomNav } from '@/components/app/BottomNav';
import { Sidebar } from '@/components/app/Sidebar';
import { FirstRunGate } from '@/components/onboarding/Tutorial';
import { Providers } from './providers';
import './globals.css';

const inter = Inter({
  subsets: ['latin', 'latin-ext'],
  variable: '--font-inter',
});

export const metadata: Metadata = {
  title: { default: 'HolidaysHunter', template: '%s · HolidaysHunter' },
  description: 'Okazje na wakacje z Itaki, TUI, Rainbow, Wakacje.pl, Exim, Grecosa i Anex w jednym miejscu',
  icons: { icon: '/icon.svg', apple: '/apple-touch-icon.png' },
  appleWebApp: { capable: true, title: 'HolidaysHunter', statusBarStyle: 'default' },
};

export const viewport: Viewport = {
  themeColor: [
    { media: '(prefers-color-scheme: light)', color: '#fafaf9' },
    { media: '(prefers-color-scheme: dark)', color: '#1c1917' },
  ],
  width: 'device-width',
  initialScale: 1,
  viewportFit: 'cover',
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="pl" suppressHydrationWarning className={`${inter.variable} h-full antialiased`}>
      <body className="min-h-full font-sans">
        <Providers>
          <FirstRunGate />
          <Sidebar />
          <div className="lg:pl-60">{children}</div>
          <BottomNav />
        </Providers>
      </body>
    </html>
  );
}
