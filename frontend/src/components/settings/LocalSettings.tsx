'use client';

import Link from 'next/link';
import { useSyncExternalStore } from 'react';

import { LAST_SEARCH_KEY } from '@/components/search/lastSearch';
import { Button } from '@/components/ui/button';
import { usePrefs } from '@/lib/prefs';
import { parseFilters, summarize } from '@/lib/searchParams';
import { Row, Segmented, SettingsCard, SwitchRow } from './parts';

const subscribe = () => () => {};

/** Wygląd wyników (zapamiętany w tej przeglądarce). */
export function DisplaySettings() {
  const [prefs, setPrefs] = usePrefs();
  return (
    <SettingsCard>
      <Row label="Główna cena na kartach">
        <Segmented
          label="Główna cena"
          value={prefs.priceMode}
          onChange={(priceMode) => setPrefs({ priceMode })}
          options={[
            { value: 'per_person', label: 'za osobę' },
            { value: 'total', label: 'łącznie' },
          ]}
        />
      </Row>
      <Row label="Widok wyników na komputerze">
        <Segmented
          label="Widok wyników"
          value={prefs.resultsView}
          onChange={(resultsView) => setPrefs({ resultsView })}
          options={[
            { value: 'grid', label: 'siatka' },
            { value: 'list', label: 'lista' },
          ]}
        />
      </Row>
      <Row label="Ofert na stronę">
        <Segmented
          label="Ofert na stronę"
          value={prefs.pageSize}
          onChange={(pageSize) => setPrefs({ pageSize })}
          options={[12, 24, 48, 96].map((n) => ({ value: n, label: String(n) }))}
        />
      </Row>
      <SwitchRow
        id="deal-badges"
        label="Plakietki okazji na kartach"
        hint="„Super okazja”, „Dobra cena”, „Drożej niż zwykle”"
        checked={prefs.showDealBadges}
        onChange={(showDealBadges) => setPrefs({ showDealBadges })}
      />
      <SwitchRow
        id="filters-open"
        label="Filtry obok wyników na komputerze"
        checked={prefs.desktopFiltersOpen}
        onChange={(desktopFiltersOpen) => setPrefs({ desktopFiltersOpen })}
      />
    </SettingsCard>
  );
}

/** Domyślne wyszukiwanie: filtry ustawiane przy otwarciu aplikacji. */
export function SearchDefaults() {
  const [prefs, setPrefs] = usePrefs();
  const last = useSyncExternalStore(
    subscribe,
    () => (sessionStorage.getItem(LAST_SEARCH_KEY) ?? '/').replace(/^\/\??/, ''),
    () => '',
  );
  const describe = (qs: string) => {
    const s = summarize(parseFilters(new URLSearchParams(qs)));
    return [s.where, s.details].filter(Boolean).join(' · ');
  };

  return (
    <SettingsCard>
      <div className="flex flex-col gap-2 px-3.5 py-3">
        <span className="text-sm">Domyślne filtry wyszukiwarki</span>
        <span className="text-xs text-muted-foreground">
          {prefs.defaultSearch ? describe(prefs.defaultSearch) : 'Brak: wyszukiwarka startuje bez filtrów.'}
        </span>
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" size="sm" disabled={!last || last === prefs.defaultSearch} onClick={() => setPrefs({ defaultSearch: last })}>
            Ustaw ostatnie wyszukiwanie
          </Button>
          {prefs.defaultSearch && (
            <>
              <Button asChild variant="ghost" size="sm">
                <Link href={`/?${prefs.defaultSearch}`}>Otwórz</Link>
              </Button>
              <Button variant="ghost" size="sm" onClick={() => setPrefs({ defaultSearch: '' })}>
                Usuń
              </Button>
            </>
          )}
        </div>
        {last && last !== prefs.defaultSearch && <span className="text-xs text-muted-foreground">Ostatnie: {describe(last)}</span>}
      </div>
    </SettingsCard>
  );
}
