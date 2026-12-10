import type { Metadata, Viewport } from 'next';
import { Inter } from 'next/font/google';

import { BottomNav } from '@/components/app/BottomNav';
import { Providers } from './providers';
import './globals.css';

const inter = Inter({
  subsets: ['latin', 'latin-ext'],
  variable: '--font-inter',
});

export const metadata: Metadata = {
  title: { default: 'HolidaysHunter', template: '%s · HolidaysHunter' },
  description: 'Okazje na wakacje z Itaki, TUI, Rainbow i Wakacje.pl w jednym miejscu',
  manifest: '/manifest.json',
  icons: { icon: '/icon.svg', apple: '/icon.svg' },
  appleWebApp: { capable: true, title: 'HolidaysHunter', statusBarStyle: 'default' },
};

export const viewport: Viewport = {
  themeColor: '#fafaf9',
  width: 'device-width',
  initialScale: 1,
  viewportFit: 'cover',
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="pl" className={`${inter.variable} h-full antialiased`}>
      <body className="min-h-full font-sans">
        <Providers>
          {children}
          <BottomNav />
        </Providers>
      </body>
    </html>
  );
}
