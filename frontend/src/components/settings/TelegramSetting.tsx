'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { Switch } from '@/components/ui/switch';
import { fetchTelegramStatus, toggleTelegramNotifications } from '@/lib/api';

export function TelegramSetting() {
  const qc = useQueryClient();
  const status = useQuery({ queryKey: ['telegram'], queryFn: fetchTelegramStatus });
  const toggle = useMutation({
    mutationFn: (enabled: boolean) => toggleTelegramNotifications(enabled),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['telegram'] }),
  });
  const configured = status.data?.configured ?? false;

  return (
    <div className="flex min-h-[60px] items-center justify-between gap-3 px-3.5 py-2">
      <label htmlFor="telegram" className="flex flex-col gap-0.5">
        <span className="text-sm">Telegram</span>
        <span className="text-xs text-muted-foreground">
          {status.isPending
            ? 'Sprawdzam…'
            : configured
              ? 'Spadki cen i nowe okazje z zapisanych wyszukiwań'
              : 'Bot nie jest skonfigurowany na serwerze (TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID)'}
        </span>
      </label>
      <Switch
        id="telegram"
        checked={configured && (status.data?.enabled ?? false)}
        disabled={!configured || toggle.isPending}
        onCheckedChange={(v) => toggle.mutate(v)}
      />
    </div>
  );
}
