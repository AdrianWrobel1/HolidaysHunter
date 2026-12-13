'use client';

import { useMutation } from '@tanstack/react-query';
import { useState } from 'react';

import { useServerSettings } from '@/components/settings/useServerSettings';

import { NumberRow, Row, SaveBar, SettingsCard, SwitchRow } from '@/components/settings/parts';
import { Button } from '@/components/ui/button';
import {
  fetchDiySettings,
  fetchWeeklySettings,
  previewWeekly,
  saveDiySettings,
  saveWeeklySettings,
  sendWeekly,
} from '@/lib/trips';

const DAYS = ['poniedziałek', 'wtorek', 'środa', 'czwartek', 'piątek', 'sobota', 'niedziela'];

/** Raport tygodniowy na Telegramie: kiedy, ile pozycji, podgląd i wysyłka teraz. */
export function WeeklyReportSetting() {
  const st = useServerSettings('weekly-report', fetchWeeklySettings, saveWeeklySettings);
  const [preview, setPreview] = useState<string | null>(null);
  const send = useMutation({ mutationFn: sendWeekly });
  const show = useMutation({ mutationFn: previewWeekly, onSuccess: (r) => setPreview(r.text) });
  const v = st.value;
  if (!v) return <div className="h-24 animate-pulse rounded-2xl bg-secondary" />;
  return (
    <div className="flex flex-col gap-2">
      <SettingsCard>
        <SwitchRow
          id="weekly-on"
          label="Raport tygodniowy"
          hint="Co potaniało, co zniknęło, co warto kupić i Twoje zakupy"
          checked={v.enabled}
          onChange={(enabled) => st.set({ enabled })}
        />
        <Row label="Kiedy" htmlFor="weekly-day">
          <select
            id="weekly-day"
            value={v.weekday}
            onChange={(e) => st.set({ weekday: Number(e.target.value) })}
            className="h-9 rounded-lg border border-input bg-card px-2 text-sm"
          >
            {DAYS.map((d, i) => (
              <option key={d} value={i}>
                {d}
              </option>
            ))}
          </select>
          <select
            aria-label="Godzina"
            value={v.hour}
            onChange={(e) => st.set({ hour: Number(e.target.value) })}
            className="h-9 rounded-lg border border-input bg-card px-2 text-sm"
          >
            {Array.from({ length: 24 }, (_, h) => (
              <option key={h} value={h}>
                {String(h).padStart(2, '0')}:00
              </option>
            ))}
          </select>
        </Row>
        <NumberRow id="weekly-max" label="Pozycji w sekcji" value={v.max_items} min={1} max={15} onChange={(n) => st.set({ max_items: Math.max(1, Math.min(15, n)) })} />
        <Row label="Ostatnio wysłany" hint={v.last_sent_at ? new Date(v.last_sent_at).toLocaleString('pl-PL') : 'jeszcze nie'}>
          <Button size="sm" variant="outline" onClick={() => show.mutate()} disabled={show.isPending}>
            Podgląd
          </Button>
          <Button size="sm" variant="outline" onClick={() => send.mutate()} disabled={send.isPending}>
            {send.isSuccess ? (send.data.sent ? 'Wysłano' : 'Telegram wyłączony') : 'Wyślij teraz'}
          </Button>
        </Row>
      </SettingsCard>
      <SaveBar dirty={st.dirty} saving={st.saving} error={st.error} savedAt={st.savedAt} onSave={st.save} onReset={st.reset} />
      {preview && (
        <pre
          className="max-h-96 overflow-auto whitespace-pre-wrap rounded-2xl border border-border bg-card p-3 text-xs"
          // Telegram HTML z serwera (tekst jest tam escapowany); linki pokazujemy jako tekst
          dangerouslySetInnerHTML={{ __html: preview.replace(/<a [^>]*>(.*?)<\/a>/g, '$1') }}
        />
      )}
    </div>
  );
}

/** Założenia do „lot + hotel kontra pakiet”. */
export function DiySettingsForm() {
  const st = useServerSettings('diy', fetchDiySettings, saveDiySettings, [['diy']]);
  const v = st.value;
  if (!v) return <div className="h-24 animate-pulse rounded-2xl bg-secondary" />;
  return (
    <div className="flex flex-col gap-2">
      <SettingsCard>
        <NumberRow id="diy-transfer" label="Transfer lotnisko–hotel" hint="tam i z powrotem" suffix="zł/os." value={v.transfer_pp} onChange={(n) => st.set({ transfer_pp: n })} />
        <NumberRow id="diy-luggage" label="Bagaż rejestrowany" hint="w pakiecie jest w cenie" suffix="zł/os." value={v.luggage_pp} onChange={(n) => st.set({ luggage_pp: n })} />
        <NumberRow id="diy-meals" label="Jedzenie poza hotelem" hint="0 = porównuj sam nocleg" suffix="zł/os./d" value={v.meals_pp_day} onChange={(n) => st.set({ meals_pp_day: n })} />
        <NumberRow id="diy-age" label="Najstarsza cena lotu" suffix="dni" min={1} max={30} value={v.fare_max_age_days} onChange={(n) => st.set({ fare_max_age_days: Math.max(1, Math.min(30, n)) })} />
      </SettingsCard>
      <SaveBar dirty={st.dirty} saving={st.saving} error={st.error} savedAt={st.savedAt} onSave={st.save} onReset={st.reset} />
    </div>
  );
}
