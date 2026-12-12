import { Flame, GitCompareArrows, Heart, Search, SlidersHorizontal, type LucideIcon } from 'lucide-react';

export interface NavItem {
  href: string;
  label: string;
  icon: LucideIcon;
  match: (pathname: string) => boolean;
  /** Pokazywać w dolnym pasku na telefonie (tam mieszczą się 4 pozycje). */
  mobile: boolean;
}

export const NAV_ITEMS: NavItem[] = [
  { href: '/', label: 'Szukaj', icon: Search, match: (p) => p === '/' || p.startsWith('/oferta'), mobile: true },
  { href: '/okazje', label: 'Okazje', icon: Flame, match: (p) => p.startsWith('/okazje'), mobile: true },
  { href: '/obserwowane', label: 'Obserwowane', icon: Heart, match: (p) => p.startsWith('/obserwowane'), mobile: true },
  { href: '/porownaj', label: 'Porównaj', icon: GitCompareArrows, match: (p) => p.startsWith('/porownaj'), mobile: false },
  { href: '/ustawienia', label: 'Ustawienia', icon: SlidersHorizontal, match: (p) => p.startsWith('/ustawienia'), mobile: true },
];
