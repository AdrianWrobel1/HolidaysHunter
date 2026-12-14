import {
  CalendarDays,
  CalendarHeart,
  Compass,
  Flame,
  Gauge,
  GitCompareArrows,
  Heart,
  Hotel,
  LayoutGrid,
  Luggage,
  Map as MapIcon,
  Plane,
  Search,
  SlidersHorizontal,
  Sun,
  Layers,
  Users,
  UserRound,
  type LucideIcon,
} from 'lucide-react';

export interface NavItem {
  href: string;
  label: string;
  /** Krótsza nazwa do dolnego paska na telefonie. */
  short?: string;
  /** Jedno zdanie do menu „Więcej” na telefonie. */
  hint: string;
  icon: LucideIcon;
  match: (pathname: string) => boolean;
}

export interface NavGroup {
  id: string;
  /** Nagłówek grupy; brak = grupa główna bez nagłówka. */
  title?: string;
  items: NavItem[];
}

const item = (i: NavItem) => i;

export const TODAY = item({
  href: '/dzis',
  label: 'Dziś',
  hint: 'Co się zmieniło od ostatniej wizyty',
  icon: Sun,
  match: (p) => p.startsWith('/dzis'),
});
export const SEARCH = item({
  href: '/',
  label: 'Szukaj wycieczek',
  short: 'Szukaj',
  hint: 'Wszystkie oferty z filtrami',
  icon: Search,
  match: (p) => p === '/' || p.startsWith('/oferta'),
});
export const DEALS = item({
  href: '/okazje',
  label: 'Okazje',
  hint: 'Tańsze niż zwykle, dla Ciebie i last minute',
  icon: Flame,
  match: (p) => p.startsWith('/okazje'),
});
export const HOTELS = item({
  href: '/hotele',
  label: 'Hotele',
  hint: 'Ranking hoteli: opinie, cena do standardu, plaża',
  icon: Hotel,
  match: (p) => p.startsWith('/hotel'),
});
export const ANYWHERE = item({
  href: '/gdziekolwiek',
  label: 'Jadę gdziekolwiek',
  short: 'Gdziekolwiek',
  hint: 'Budżet i termin → 3 najlepsze wyjazdy',
  icon: Compass,
  match: (p) => p.startsWith('/gdziekolwiek'),
});
export const MAP = item({
  href: '/mapa',
  label: 'Mapa okazji',
  short: 'Mapa',
  hint: 'Kierunki na mapie świata: cena i okazja',
  icon: MapIcon,
  match: (p) => p.startsWith('/mapa'),
});
export const DISCOVER = item({
  href: '/odkrywaj',
  label: 'Odkrywaj',
  hint: 'Przesuwaj karty, aplikacja uczy się gustu',
  icon: Layers,
  match: (p) => p.startsWith('/odkrywaj'),
});
export const TOGETHER = item({
  href: '/wspolnie',
  label: 'Wybierzmy razem',
  short: 'Razem',
  hint: 'Link dla bliskich, głosy i wspólny faworyt',
  icon: Users,
  match: (p) => p.startsWith('/wspolnie'),
});
export const FLIGHTS = item({
  href: '/loty',
  label: 'Loty',
  hint: 'Tanie loty, kalendarz cen i alerty',
  icon: Plane,
  match: (p) => p.startsWith('/loty'),
});
export const CALENDAR = item({
  href: '/kalendarz',
  label: 'Kalendarz cen',
  short: 'Kalendarz',
  hint: 'Ceny wycieczek: data × lotnisko',
  icon: CalendarDays,
  match: (p) => p.startsWith('/kalendarz'),
});
export const VACATION = item({
  href: '/urlop',
  label: 'Planer urlopu',
  short: 'Urlop',
  hint: 'Najwięcej wolnego za najmniej dni urlopu',
  icon: CalendarHeart,
  match: (p) => p.startsWith('/urlop'),
});
export const WATCHED = item({
  href: '/obserwowane',
  label: 'Obserwowane',
  hint: 'Zapisane oferty, hotele, linki i zakupy',
  icon: Heart,
  match: (p) => p.startsWith('/obserwowane'),
});
export const MY_TRIPS = item({
  href: '/wyjazdy',
  label: 'Moje wyjazdy',
  short: 'Wyjazdy',
  hint: 'Odliczanie i lista przed wyjazdem',
  icon: Luggage,
  match: (p) => p.startsWith('/wyjazdy'),
});
export const COMPARE = item({
  href: '/porownaj',
  label: 'Porównaj',
  hint: 'Do 4 ofert obok siebie',
  icon: GitCompareArrows,
  match: (p) => p.startsWith('/porownaj'),
});
export const PROFILE = item({
  href: '/profil',
  label: 'Profil',
  hint: 'Z kim jedziesz, pogoda, loty, czarna lista',
  icon: UserRound,
  match: (p) => p.startsWith('/profil') || p.startsWith('/start'),
});
export const SETTINGS = item({
  href: '/ustawienia',
  label: 'Ustawienia',
  hint: 'Import, alerty, Telegram, wygląd',
  icon: SlidersHorizontal,
  match: (p) => p.startsWith('/ustawienia'),
});

export const ADMIN = item({
  href: '/admin',
  label: 'Panel',
  hint: 'Importy, zadania w tle, błędy, baza',
  icon: Gauge,
  match: (p) => p.startsWith('/admin'),
});

/**
 * Menu boczne na komputerze. Kolejność = ważność: najpierw „Dziś” i szukanie ofert,
 * potem planowanie terminu, potem to, co zapisane. Profil i Ustawienia są na dole.
 */
export const NAV_GROUPS: NavGroup[] = [
  { id: 'find', items: [TODAY, SEARCH, DEALS, HOTELS, MAP, DISCOVER, ANYWHERE] },
  { id: 'plan', title: 'Planuj', items: [FLIGHTS, CALENDAR, VACATION] },
  { id: 'mine', title: 'Zapisane', items: [WATCHED, TOGETHER, MY_TRIPS, COMPARE] },
];
export const NAV_FOOTER: NavItem[] = [PROFILE, SETTINGS, ADMIN];

/** Dolny pasek na telefonie: 4 zakładki + „Więcej”. „Dziś” jest pierwsza. */
export const MOBILE_TABS: NavItem[] = [TODAY, SEARCH, DEALS, WATCHED];

/** Zawartość „Więcej” na telefonie, w tych samych grupach co na komputerze. */
export const MORE_GROUPS: NavGroup[] = [
  { id: 'find', title: 'Szukaj', items: [HOTELS, MAP, DISCOVER, ANYWHERE] },
  { id: 'plan', title: 'Planuj', items: [FLIGHTS, CALENDAR, VACATION] },
  { id: 'mine', title: 'Zapisane', items: [TOGETHER, MY_TRIPS, COMPARE] },
  { id: 'me', title: 'Ty', items: [PROFILE, SETTINGS, ADMIN] },
];

export const MORE_TAB = { label: 'Więcej', icon: LayoutGrid } as const;

export const isMoreActive = (pathname: string) => MORE_GROUPS.some((g) => g.items.some((i) => i.match(pathname)));
