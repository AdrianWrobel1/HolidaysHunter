'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import {
  activateSearchProfile,
  createSearchProfile,
  deleteSearchProfile,
  fetchSearchProfiles,
  updateSearchProfile,
} from '@/lib/api';
import type { SearchProfileInfo, SearchProfilesResponse } from '@/types/api';

/**
 * Profile wyszukiwania ("dla kogo szukam"). Aktywny profil trzyma ciasteczko hh_profile,
 * które ustawia serwer; po zmianie profilu wszystkie dane (Okazje, Obserwowane, Profil)
 * należą już do innej osoby, więc czyścimy pamięć podręczną zapytań.
 */
export function useSearchProfiles() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ['search-profiles'], queryFn: fetchSearchProfiles, staleTime: 5 * 60_000 });

  const switched = (data: SearchProfilesResponse) => {
    const before = q.data?.current;
    qc.setQueryData(['search-profiles'], data);
    if (before !== data.current) {
      // dane innej osoby: odśwież wszystko poza samą listą profili
      qc.removeQueries({ predicate: (query) => query.queryKey[0] !== 'search-profiles' });
      qc.invalidateQueries();
    }
  };

  const activate = useMutation({ mutationFn: activateSearchProfile, onSuccess: switched });
  const create = useMutation({ mutationFn: createSearchProfile, onSuccess: switched });
  const update = useMutation({
    mutationFn: ({ id, ...body }: { id: string; name?: string; emoji?: string | null; telegram_chat_id?: string | null }) =>
      updateSearchProfile(id, body),
    onSuccess: (data) => qc.setQueryData(['search-profiles'], data),
  });
  const remove = useMutation({ mutationFn: deleteSearchProfile, onSuccess: switched });

  const profiles = q.data?.profiles ?? [];
  const current: SearchProfileInfo | undefined = profiles.find((p) => p.is_current) ?? profiles[0];
  return { profiles, current, loaded: q.isSuccess, activate, create, update, remove };
}

export function profileLabel(p: Pick<SearchProfileInfo, 'name' | 'emoji'>): string {
  return `${p.emoji ? `${p.emoji} ` : ''}${p.name}`;
}
