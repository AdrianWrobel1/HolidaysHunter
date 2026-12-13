'use client';

import { useState } from 'react';
import { Check, Pencil, Plus, Trash2, X } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { profileLabel, useSearchProfiles } from '@/lib/searchProfiles';
import type { SearchProfileInfo } from '@/types/api';

const EMOJIS = ['🙂', '👨‍👩‍👧', '👵', '👫', '🧒', '🏖️', '✈️', '❤️'];

/**
 * "Dla kogo szukam": lista profili. Każdy ma własny skład (ceny pod wiek dzieci), lotniska,
 * budżet, pogodę, czarną listę, obserwowane hotele, zapisane wyszukiwania i alerty.
 */
export function SearchProfilesManager() {
  const { profiles, loaded, activate, create, update, remove } = useSearchProfiles();
  const [adding, setAdding] = useState(false);
  const [name, setName] = useState('');
  const [emoji, setEmoji] = useState<string | null>(null);
  const [chat, setChat] = useState('');

  if (!loaded) return <div className="h-24 animate-pulse rounded-2xl border border-border bg-card" aria-label="Ładowanie" />;

  const submit = () => {
    if (!name.trim()) return;
    create.mutate(
      { name: name.trim(), emoji, telegram_chat_id: chat.trim() || null },
      {
        onSuccess: () => {
          setAdding(false);
          setName('');
          setEmoji(null);
          setChat('');
        },
      },
    );
  };

  return (
    <div className="flex flex-col gap-3 rounded-2xl border border-border bg-card p-4">
      <ul className="flex flex-col divide-y divide-border">
        {profiles.map((p) => (
          <ProfileRow
            key={p.id}
            p={p}
            busy={activate.isPending || update.isPending || remove.isPending}
            onActivate={() => activate.mutate(p.id)}
            onSave={(patch) => update.mutate({ id: p.id, ...patch })}
            onDelete={() => remove.mutate(p.id)}
          />
        ))}
      </ul>
      {(update.error || remove.error || activate.error) && (
        <p className="text-xs text-destructive">{(update.error || remove.error || activate.error)?.message}</p>
      )}

      {adding ? (
        <div className="flex flex-col gap-3 rounded-xl border border-dashed border-border p-3">
          <label className="flex flex-col gap-1 text-xs text-muted-foreground">
            Dla kogo szukasz
            <Input autoFocus value={name} maxLength={60} placeholder="np. Rodzice, Kasia z dziećmi" onChange={(e) => setName(e.target.value)} />
          </label>
          <div className="flex flex-wrap gap-1.5" aria-label="Ikona">
            {EMOJIS.map((e) => (
              <button
                key={e}
                type="button"
                onClick={() => setEmoji(emoji === e ? null : e)}
                aria-pressed={emoji === e}
                className={`size-9 rounded-lg border text-lg ${emoji === e ? 'border-primary bg-accent' : 'border-border'}`}
              >
                {e}
              </button>
            ))}
          </div>
          <label className="flex flex-col gap-1 text-xs text-muted-foreground">
            Telegram tej osoby (opcjonalnie)
            <Input value={chat} placeholder="Chat ID, np. 123456789; puste = Twój Telegram" onChange={(e) => setChat(e.target.value)} />
          </label>
          <p className="text-xs text-muted-foreground">
            Nowy profil startuje z kopią Twoich ustawień. Po dodaniu przełączysz się na niego: ustaw skład (wiek dzieci), lotniska i budżet w sekcjach poniżej.
          </p>
          {create.error && <p className="text-xs text-destructive">{create.error.message}</p>}
          <div className="flex gap-2">
            <Button onClick={submit} disabled={!name.trim() || create.isPending}>
              {create.isPending ? 'Dodaję…' : 'Dodaj i przełącz'}
            </Button>
            <Button variant="ghost" onClick={() => setAdding(false)}>
              Anuluj
            </Button>
          </div>
        </div>
      ) : (
        <Button variant="outline" className="self-start" onClick={() => setAdding(true)}>
          <Plus aria-hidden="true" /> Dodaj profil dla kogoś
        </Button>
      )}
    </div>
  );
}

function ProfileRow({
  p,
  busy,
  onActivate,
  onSave,
  onDelete,
}: {
  p: SearchProfileInfo;
  busy: boolean;
  onActivate: () => void;
  onSave: (patch: { name?: string; telegram_chat_id?: string | null }) => void;
  onDelete: () => void;
}) {
  const [editing, setEditing] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const [name, setName] = useState(p.name);
  const [chat, setChat] = useState(p.telegram_chat_id ?? '');

  if (editing) {
    return (
      <li className="flex flex-col gap-2 py-3">
        <Input value={name} maxLength={60} onChange={(e) => setName(e.target.value)} aria-label="Nazwa profilu" />
        <Input value={chat} placeholder="Chat ID Telegrama (puste = Twój)" onChange={(e) => setChat(e.target.value)} aria-label="Chat ID Telegrama" />
        <div className="flex gap-2">
          <Button
            size="sm"
            disabled={busy || !name.trim()}
            onClick={() => {
              onSave({ name: name.trim(), telegram_chat_id: chat.trim() || null });
              setEditing(false);
            }}
          >
            <Check aria-hidden="true" /> Zapisz
          </Button>
          <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>
            <X aria-hidden="true" /> Anuluj
          </Button>
        </div>
      </li>
    );
  }

  return (
    <li className="flex flex-wrap items-center gap-3 py-3">
      <div className="flex min-w-0 flex-1 flex-col">
        <span className="flex items-center gap-2 font-semibold">
          {profileLabel(p)}
          {p.is_current && <span className="rounded-full bg-accent px-2 py-0.5 text-[11px] font-semibold text-accent-foreground">aktywny</span>}
          {p.is_main && <span className="text-[11px] font-normal text-muted-foreground">główny</span>}
        </span>
        <span className="text-xs text-muted-foreground">
          {p.party_label}
          {p.family_pricing ? ' · ceny pod wiek dzieci' : ''}
          {p.home_airports.length ? ` · ${p.home_airports.join(', ')}` : ''}
          {` · zapisanych wyszukiwań: ${p.saved_searches}`}
          {` · Telegram: ${p.telegram_chat_id ? `czat ${p.telegram_chat_id}` : 'Twój'}`}
        </span>
      </div>
      <div className="flex items-center gap-1">
        {!p.is_current && (
          <Button size="sm" variant="outline" disabled={busy} onClick={onActivate}>
            Przełącz
          </Button>
        )}
        <Button size="sm" variant="ghost" aria-label={`Edytuj ${p.name}`} onClick={() => setEditing(true)}>
          <Pencil aria-hidden="true" />
        </Button>
        {!p.is_main &&
          (confirm ? (
            <>
              <Button size="sm" variant="destructive" disabled={busy} onClick={onDelete}>
                Usuń profil i jego wyszukiwania
              </Button>
              <Button size="sm" variant="ghost" onClick={() => setConfirm(false)}>
                Nie
              </Button>
            </>
          ) : (
            <Button size="sm" variant="ghost" aria-label={`Usuń ${p.name}`} onClick={() => setConfirm(true)}>
              <Trash2 aria-hidden="true" />
            </Button>
          ))}
      </div>
    </li>
  );
}
