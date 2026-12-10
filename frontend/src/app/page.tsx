import { PageShell, UnderConstruction } from '@/components/app/PageShell';

export default function SearchPage() {
  return (
    <PageShell>
      <div className="mb-5 flex items-center gap-2">
        <span className="flex size-7 items-center justify-center rounded-lg bg-primary text-primary-foreground" aria-hidden="true">
          <svg width="18" height="18" viewBox="0 0 28 28" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round">
            <circle cx="14" cy="11" r="5" />
            <path d="M5 20c3-2 6-2 9 0s6 2 9 0" />
          </svg>
        </span>
        <h1 className="text-lg font-bold tracking-tight">HolidaysHunter</h1>
      </div>
      <UnderConstruction what="Wyszukiwarka ofert" />
    </PageShell>
  );
}
