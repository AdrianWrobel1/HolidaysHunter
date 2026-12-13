import { CalendarDays, CalendarHeart, Compass, Flame, GitCompareArrows, Heart, Plane, Search, SlidersHorizontal, UserRound, type LucideIcon } from 'lucide-react';

export interface NavItem {
  href: string;
  label: string;
  icon: LucideIcon;
  match: (pathname: string) => boolean;
  /** Pokazywać w dolnym pasku na telefonie (mieści się 5 pozycji; Ustawienia są w Profilu). */
  mobile: boolean;
}

export const NAV_ITEMS: NavItem[] = [
  { href: '/', label: 'Szukaj', icon: Search, match: (p) => p === '/' || p.startsWith('/oferta') || p.startsWith('/hotel'), mobile: true },
  { href: '/okazje', label: 'Okazje', icon: Flame, match: (p) => p.startsWith('/okazje'), mobile: true },
  { href: '/gdziekolwiek', label: 'Gdziekolwiek', icon: Compass, match: (p) => p.startsWith('/gdziekolwiek'), mobile: false },
  { href: '/loty', label: 'Loty', icon: Plane, match: (p) => p.startsWith('/loty'), mobile: true },
  { href: '/kalendarz', label: 'Kalendarz', icon: CalendarDays, match: (p) => p.startsWith('/kalendarz'), mobile: false },
  { href: '/urlop', label: 'Urlop', icon: CalendarHeart, match: (p) => p.startsWith('/urlop'), mobile: false },
  { href: '/obserwowane', label: 'Obserwowane', icon: Heart, match: (p) => p.startsWith('/obserwowane'), mobile: true },
  { href: '/porownaj', label: 'Porównaj', icon: GitCompareArrows, match: (p) => p.startsWith('/porownaj'), mobile: false },
  { href: '/profil', label: 'Profil', icon: UserRound, match: (p) => p.startsWith('/profil') || p.startsWith('/start'), mobile: true },
  { href: '/ustawienia', label: 'Ustawienia', icon: SlidersHorizontal, match: (p) => p.startsWith('/ustawienia'), mobile: false },
];
