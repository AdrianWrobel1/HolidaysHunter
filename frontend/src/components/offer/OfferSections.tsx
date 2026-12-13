'use client';

import { useQuery } from '@tanstack/react-query';
import { CloudRain, Droplets, Sun, ThermometerSun, Waves } from 'lucide-react';

import { Card } from '@/components/ui/card';
import { fetchBestTime, fetchDealDetail, fetchOfferReviews, fetchOfferTripCost, fetchOfferWeather } from '@/lib/api';
import { formatPrice } from '@/lib/format';
import { weatherFit } from '@/lib/personal';
import { cn } from '@/lib/utils';
import { useUserPreferences } from '@/lib/value';
import type { OfferDetailResponse } from '@/types/api';

export function SectionCard({ title, aside, children, className }: { title: string; aside?: React.ReactNode; children: React.ReactNode; className?: string }) {
  return (
    <Card className={cn('flex flex-col gap-3 p-4 lg:p-5', className)}>
      <div className="flex items-baseline justify-between gap-3">
        <h2 className="text-[15px] font-semibold lg:text-base">{title}</h2>
        {aside && <span className="text-xs text-muted-foreground">{aside}</span>}
      </div>
      {children}
    </Card>
  );
}

function Loading() {
  return <div className="h-16 animate-pulse rounded-xl bg-secondary" aria-label="Ładowanie" />;
}

function Unavailable({ children }: { children: React.ReactNode }) {
  return <p className="text-sm text-muted-foreground">{children}</p>;
}

const fmt1 = (n: number | null | undefined, unit = '') =>
  n === null || n === undefined ? '–' : `${n.toLocaleString('pl-PL', { maximumFractionDigits: 1 })}${unit}`;

/** Ocena okazji z silnika backendu: wynik 0–100, mediana rynku, powody. */
export function DealScoreCard({ offer }: { offer: OfferDetailResponse }) {
  const q = useQuery({ queryKey: ['deal', offer.id], queryFn: () => fetchDealDetail(offer.id), staleTime: 5 * 60_000 });
  const d = q.data;
  const score = d?.score ?? null;
  const pct = score === null ? 0 : Math.max(0, Math.min(100, score));
  const tone = score === null ? 'bg-muted-foreground' : score >= 80 ? 'bg-primary' : score >= 62 ? 'bg-primary/70' : score >= 40 ? 'bg-muted-foreground' : 'bg-notice';

  return (
    <SectionCard title="Ocena okazji" aside={d ? `${d.comparables} podobnych ofert` : undefined}>
      {q.isPending ? (
        <Loading />
      ) : q.isError || !d ? (
        <Unavailable>Nie udało się policzyć oceny okazji.</Unavailable>
      ) : (
        <>
          <div className="flex items-center gap-4">
            <div className="tabular text-4xl font-bold tracking-tight">{score ?? '–'}</div>
            <div className="flex min-w-0 flex-1 flex-col gap-1.5">
              <div className="flex justify-between text-sm">
                <span className="font-semibold">{d.label}</span>
                <span className="text-xs text-muted-foreground">pewność: {({ high: 'wysoka', medium: 'średnia', low: 'niska', none: 'brak' } as Record<string, string>)[d.confidence] ?? d.confidence}</span>
              </div>
              <div className="relative h-2 overflow-hidden rounded-full bg-secondary" aria-hidden="true">
                <div className={cn('h-full rounded-full', tone)} style={{ width: `${pct}%` }} />
                <div className="absolute inset-y-0 left-1/2 w-px bg-foreground/30" title="50 = cena typowa" />
              </div>
              <div className="flex justify-between text-[11px] text-muted-foreground">
                <span>drogo</span>
                <span>typowo (50)</span>
                <span>super okazja</span>
              </div>
            </div>
          </div>
          {d.market_ppn !== null && (
            <div className="grid grid-cols-2 gap-2 text-sm sm:grid-cols-3">
              <div className="rounded-xl bg-secondary px-3 py-2">
                <div className="text-xs text-muted-foreground">Ta oferta</div>
                <div className="tabular font-semibold">{formatPrice(d.offer_ppn)}/os./noc</div>
              </div>
              <div className="rounded-xl bg-secondary px-3 py-2">
                <div className="text-xs text-muted-foreground">Mediana podobnych</div>
                <div className="tabular font-semibold">{formatPrice(d.market_ppn)}/os./noc</div>
              </div>
              {d.discount_pct !== null && (
                <div className="rounded-xl bg-secondary px-3 py-2">
                  <div className="text-xs text-muted-foreground">Różnica</div>
                  <div className={cn('tabular font-semibold', d.discount_pct > 0 ? 'text-deal-foreground' : d.discount_pct < 0 && 'text-notice')}>
                    {d.discount_pct > 0 ? `${fmt1(d.discount_pct)}% taniej` : d.discount_pct < 0 ? `${fmt1(-d.discount_pct)}% drożej` : 'tak samo'}
                  </div>
                </div>
              )}
            </div>
          )}
          {d.reasons.length > 0 && (
            <ul className="flex list-disc flex-col gap-1 pl-5 text-sm text-foreground/80">
              {d.reasons.map((r) => (
                <li key={r}>{r}</li>
              ))}
            </ul>
          )}
          {d.market_scope && d.comparables > 0 && (
            <p className="text-xs text-muted-foreground">
              Porównanie z ofertami z {d.market_scope === 'region' ? `regionu ${offer.region ?? ''}` : `całego kraju (${offer.country})`}: to samo wyżywienie, skład, podobny standard, długość i termin.
            </p>
          )}
          {!d.valid_for_alerts && d.validation_problems.length > 0 && (
            <p className="rounded-xl bg-notice/10 px-3 py-2 text-xs text-notice">
              Ta oferta nie trafi do powiadomień: {d.validation_problems.join('; ')}
            </p>
          )}
        </>
      )}
    </SectionCard>
  );
}

export function WeatherCard({ offer }: { offer: OfferDetailResponse }) {
  const q = useQuery({ queryKey: ['weather', offer.id], queryFn: () => fetchOfferWeather(offer.id), staleTime: 60 * 60_000, retry: 0 });
  const w = q.data;
  const { prefs } = useUserPreferences();
  const fit = weatherFit(w, prefs.weather);
  const source = w?.source === 'forecast' ? 'prognoza' : w?.source === 'mixed' ? 'prognoza + średnie z lat' : 'średnie z ostatnich lat';

  return (
    <SectionCard title="Pogoda w terminie wyjazdu" aside={w?.available ? source : undefined}>
      {q.isPending ? (
        <Loading />
      ) : q.isError || !w ? (
        <Unavailable>Nie udało się pobrać pogody.</Unavailable>
      ) : !w.available ? (
        <Unavailable>{w.reason ?? 'Brak danych pogodowych dla tego miejsca.'}</Unavailable>
      ) : (
        <>
          {w.summary && <p className="text-sm font-medium">{w.summary}</p>}
          {fit && <WeatherFitLine fit={fit} />}
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            {[
              { icon: ThermometerSun, label: 'Powietrze (dzień)', value: fmt1(w.air_temp_max, '°C'), sub: w.air_temp_min !== null && w.air_temp_min !== undefined ? `noc ${fmt1(w.air_temp_min, '°C')}` : undefined },
              { icon: Waves, label: 'Morze', value: fmt1(w.sea_temp, '°C') },
              { icon: Sun, label: 'Słońce', value: fmt1(w.sunshine_hours, ' h/dzień') },
              {
                icon: CloudRain,
                label: 'Dni z deszczem',
                value: w.rainy_days === null || w.rainy_days === undefined ? '–' : `${fmt1(w.rainy_days)} z ${w.trip_days}`,
                sub: w.precipitation_mm ? `${fmt1(w.precipitation_mm, ' mm')}` : undefined,
              },
            ].map(({ icon: Icon, label, value, sub }) => (
              <div key={label} className="rounded-xl bg-secondary px-3 py-2.5">
                <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
                  <Icon className="size-3.5" aria-hidden="true" />
                  {label}
                </div>
                <div className="tabular text-[15px] font-semibold">{value}</div>
                {sub && <div className="text-[11px] text-muted-foreground">{sub}</div>}
              </div>
            ))}
          </div>
          {w.partial && <p className="text-xs text-muted-foreground">Dane tylko dla części dni wyjazdu.</p>}
        </>
      )}
    </SectionCard>
  );
}

export function TripCostCard({ offer }: { offer: OfferDetailResponse }) {
  const q = useQuery({ queryKey: ['trip-cost', offer.id], queryFn: () => fetchOfferTripCost(offer.id), staleTime: 10 * 60_000 });
  const c = q.data;
  const people = Math.max(offer.adults + offer.children, 1);

  return (
    <SectionCard title="Prawdziwy koszt wyjazdu" aside="ustawisz w Ustawieniach">
      {q.isPending ? (
        <Loading />
      ) : q.isError || !c ? (
        <Unavailable>Nie udało się policzyć kosztu wyjazdu.</Unavailable>
      ) : (
        <>
          <div className="flex flex-wrap items-end justify-between gap-2">
            <div className="tabular">
              <div className="text-2xl font-bold">{formatPrice(c.total)}</div>
              <div className="text-xs text-muted-foreground">
                razem za {people} os. · {formatPrice(c.total_per_person)}/os.
              </div>
            </div>
            {c.extras_pct !== null && (
              <span className="rounded-md bg-secondary px-2 py-1 text-xs font-semibold">+{fmt1(c.extras_pct)}% do ceny pakietu</span>
            )}
          </div>
          <ul className="divide-y divide-border rounded-xl border border-border text-sm">
            <li className="flex justify-between gap-3 px-3 py-2">
              <span>Pakiet w biurze</span>
              <span className="tabular font-semibold">{formatPrice(c.package_price)}</span>
            </li>
            {c.items.map((i) => (
              <li key={i.key + i.label} className="flex justify-between gap-3 px-3 py-2">
                <span className="min-w-0">
                  {i.label}
                  {i.kind === 'assumption' && <span className="ml-1.5 text-[11px] text-muted-foreground">(Twoje założenie)</span>}
                  {i.note && <span className="block text-[11px] text-muted-foreground">{i.note}</span>}
                </span>
                <span className="tabular flex-none font-semibold">{formatPrice(i.amount_pln)}</span>
              </li>
            ))}
          </ul>
          {c.warnings.map((w) => (
            <p key={w} className="flex gap-1.5 text-xs text-notice">
              <Droplets className="mt-0.5 size-3 flex-none" aria-hidden="true" />
              {w.replace(' w /api/trip-cost/settings', ' w Ustawieniach').replace('/api/trip-cost/settings', 'Ustawieniach')}
            </p>
          ))}
        </>
      )}
    </SectionCard>
  );
}

export function ReviewsCard({ offer }: { offer: OfferDetailResponse }) {
  const q = useQuery({ queryKey: ['reviews', offer.id], queryFn: () => fetchOfferReviews(offer.id), staleTime: 10 * 60_000 });
  const r = q.data;
  const categories = r?.sources.find((s) => Object.keys(s.categories).length > 0)?.categories ?? {};

  return (
    <SectionCard title="Opinie gości" aside={r?.review_count ? `${r.review_count.toLocaleString('pl-PL')} opinii` : undefined}>
      {q.isPending ? (
        <Loading />
      ) : q.isError || !r ? (
        <Unavailable>Nie udało się pobrać opinii.</Unavailable>
      ) : !r.has_data ? (
        <Unavailable>{r.note ?? 'Brak ocen gości.'}</Unavailable>
      ) : (
        <>
          <div className="flex flex-wrap items-center gap-3">
            <span className="tabular rounded-lg bg-primary px-2.5 py-1 text-lg font-bold text-primary-foreground">{fmt1(r.rating)}</span>
            <div className="flex flex-wrap gap-1.5 text-xs">
              {r.sources.map((s) => (
                <span key={s.source} className="rounded-md bg-secondary px-2 py-1">
                  {s.label}: <b>{fmt1(s.rating)}</b>
                  {s.review_count ? ` (${s.review_count})` : ''}
                  {s.positive_pct !== null ? ` · ${s.positive_pct}% 👍` : ''}
                </span>
              ))}
            </div>
          </div>
          {Object.keys(categories).length > 0 && (
            <div className="grid grid-cols-1 gap-x-6 gap-y-1.5 sm:grid-cols-2">
              {Object.entries(categories).map(([k, c]) => (
                <div key={k} className="flex items-center gap-2 text-sm">
                  <span className="w-28 flex-none truncate text-muted-foreground">{c.label}</span>
                  <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-secondary" aria-hidden="true">
                    <div className="h-full rounded-full bg-primary" style={{ width: `${c.score * 10}%` }} />
                  </div>
                  <span className="tabular w-8 text-right font-semibold">{fmt1(c.score)}</span>
                </div>
              ))}
            </div>
          )}
          {(r.pros.length > 0 || r.cons.length > 0) && (
            <div className="grid gap-3 sm:grid-cols-2">
              {r.pros.length > 0 && (
                <div>
                  <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-deal-foreground">Plusy</h3>
                  <ul className="flex flex-col gap-1 text-sm">
                    {r.pros.map((p) => (
                      <li key={p}>+ {p}</li>
                    ))}
                  </ul>
                </div>
              )}
              {r.cons.length > 0 && (
                <div>
                  <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-notice">Minusy</h3>
                  <ul className="flex flex-col gap-1 text-sm">
                    {r.cons.map((c) => (
                      <li key={c}>− {c}</li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}
          {r.note && <p className="text-xs text-muted-foreground">{r.note}</p>}
        </>
      )}
    </SectionCard>
  );
}

const VERDICT: Record<string, { label: string; cls: string }> = {
  buy_now: { label: 'Kupuj teraz', cls: 'bg-deal text-deal-foreground' },
  wait: { label: 'Warto poczekać', cls: 'bg-notice/15 text-notice' },
  stable: { label: 'Ceny stabilne', cls: 'bg-secondary text-foreground' },
  info: { label: 'Wskazówka', cls: 'bg-secondary text-foreground' },
  insufficient_data: { label: 'Za mało danych', cls: 'bg-secondary text-muted-foreground' },
};

export function BestTimeCard({ offer }: { offer: OfferDetailResponse }) {
  const q = useQuery({
    queryKey: ['best-time', offer.country, offer.adults, offer.meal_type, offer.departure_date],
    queryFn: () =>
      fetchBestTime({
        country: offer.country,
        adults: offer.adults,
        meal_type: offer.meal_type,
        departure_date: offer.departure_date,
        month: Number(offer.departure_date.slice(5, 7)),
      }),
    staleTime: 30 * 60_000,
  });
  const b = q.data;
  const rec = b?.recommendation;
  const v = rec ? (VERDICT[rec.verdict] ?? VERDICT.info) : null;
  const known = b?.curve.filter((c) => c.relative_price_pct !== null) ?? [];
  const maxAbs = Math.max(5, ...known.map((c) => Math.abs(c.relative_price_pct!)));

  return (
    <SectionCard title="Kiedy zwykle tanieje (ten kraj)" aside={b ? `${b.offers_with_history} ofert z historią cen` : undefined}>
      {q.isPending ? (
        <Loading />
      ) : q.isError || !b || !rec || !v ? (
        <Unavailable>Nie udało się sprawdzić, kiedy najlepiej kupić.</Unavailable>
      ) : (
        <>
          <div className="flex flex-wrap items-center gap-2">
            <span className={cn('rounded-md px-2 py-1 text-xs font-bold', v.cls)}>{v.label}</span>
            {b.lead_days !== null && <span className="text-xs text-muted-foreground">do wylotu {b.lead_days} dni</span>}
          </div>
          <p className="text-sm text-foreground/80">{rec.message}</p>
          {known.length >= 2 && (
            <div className="flex flex-col gap-1">
              {b.curve.map((c) => (
                <div key={c.bucket} className={cn('flex items-center gap-2 text-xs', c.bucket === rec.current_bucket && 'font-semibold')}>
                  <span className="w-24 flex-none text-muted-foreground">{c.bucket}</span>
                  <div className="relative h-3 flex-1" aria-hidden="true">
                    <div className="absolute inset-y-0 left-1/2 w-px bg-border" />
                    {c.relative_price_pct !== null && (
                      <div
                        className={cn('absolute inset-y-0 rounded-sm', c.relative_price_pct < 0 ? 'bg-primary' : 'bg-notice/70')}
                        style={
                          c.relative_price_pct < 0
                            ? { right: '50%', width: `${(Math.abs(c.relative_price_pct) / maxAbs) * 50}%` }
                            : { left: '50%', width: `${(c.relative_price_pct / maxAbs) * 50}%` }
                        }
                      />
                    )}
                  </div>
                  <span className="tabular w-14 text-right">
                    {c.relative_price_pct === null ? '–' : `${c.relative_price_pct > 0 ? '+' : ''}${fmt1(c.relative_price_pct)}%`}
                  </span>
                </div>
              ))}
              <p className="mt-1 text-[11px] text-muted-foreground">Cena względem średniej ceny tej samej oferty, zależnie od tego, ile dni zostało do wylotu.</p>
            </div>
          )}
        </>
      )}
    </SectionCard>
  );
}


/** „Pogoda dla Ciebie” wg preferencji z profilu (nie „im cieplej, tym lepiej”). */
export function WeatherFitLine({ fit, compact = false }: { fit: NonNullable<ReturnType<typeof weatherFit>>; compact?: boolean }) {
  return (
    <div
      className={cn(
        'flex flex-col gap-0.5 rounded-xl px-3 py-2 text-sm',
        fit.tone === 'good' ? 'bg-accent text-accent-foreground' : fit.tone === 'bad' ? 'bg-notice/12 text-notice' : 'bg-secondary',
      )}
    >
      <span className="font-semibold">
        {fit.label} · {fit.score}/100
      </span>
      {!compact && <span className="text-xs opacity-80">{fit.reasons.join(' · ')} · preferencje zmienisz w Profilu</span>}
    </div>
  );
}
