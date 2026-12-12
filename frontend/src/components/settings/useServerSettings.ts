'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';

/** Formularz ustawień trzymanych na serwerze: wersja robocza + zapis. */
export function useServerSettings<T>(key: string, load: () => Promise<T>, save: (v: T) => Promise<T>) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ['settings', key], queryFn: load });
  const [draft, setDraft] = useState<T | null>(null);
  const [savedAt, setSavedAt] = useState<number | null>(null);
  const m = useMutation({
    mutationFn: save,
    onSuccess: (saved) => {
      qc.setQueryData(['settings', key], saved);
      setDraft(null);
      setSavedAt(Date.now());
    },
  });
  const value = draft ?? q.data ?? null;
  return {
    query: q,
    value,
    dirty: draft !== null && JSON.stringify(draft) !== JSON.stringify(q.data),
    set: (patch: Partial<T>) => value && setDraft({ ...value, ...patch }),
    reset: () => setDraft(null),
    save: () => draft && m.mutate(draft),
    saving: m.isPending,
    error: m.error?.message ?? null,
    savedAt,
  };
}
