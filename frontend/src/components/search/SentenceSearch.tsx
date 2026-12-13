'use client';

import { useMutation } from '@tanstack/react-query';
import { usePathname, useRouter, useSearchParams } from 'next/navigation';
import { useState } from 'react';
import { ArrowRight, Loader2, Sparkles } from 'lucide-react';

import { parseSentence, sentenceToQuery, type NlSearchResult } from '@/lib/hotelInfo';
import { cn } from '@/lib/utils';

const EXAMPLES = [
  'Grecja w lipcu do 8 tys., 2+1, all inclusive, blisko plaży',
  'Turcja z aquaparkiem i brodzikiem, 2+2, krótki transfer',
  'Egipt last minute tydzień do 3 tys., min 4*, przy plaży',
];

/**
 * "Opisz wyjazd zdaniem": zdanie -> filtry wyszukiwarki (Gemini albo reguły w backendzie).
 * Zastępuje bieżące filtry; wszystko, co zrozumiał, widać potem jako zwykłe filtry do edycji.
 */
export function SentenceSearch({ sort, className }: { sort?: string; className?: string }) {
  const router = useRouter();
  const pathname = usePathname();
  const sp = useSearchParams();
  const [text, setText] = useState(sp.get('zdanie') ?? '');
  const [result, setResult] = useState<NlSearchResult | null>(null);
  const [total, setTotal] = useState(false);

  const go = (r: NlSearchResult, budgetTotal: boolean) => {
    const qs = sentenceToQuery(r, { sort: sort && sort !== 'okazja' ? sort : undefined, budgetTotal });
    router.replace(`${pathname}?${qs}`, { scroll: false });
  };
  const parse = useMutation({
    mutationFn: (q: string) => parseSentence(q),
    onSuccess: (r) => {
      setResult(r);
      setTotal(false);
      if (Object.keys(r.filters).length) go(r, false);
    },
  });

  const submit = (q: string) => {
    const v = q.trim();
    if (v.length >= 2) parse.mutate(v);
  };
  const persons = result ? Number(result.filters.dorosli ?? 2) + Number(result.filters.dzieci ?? 0) : 0;
  const canSwitchBudget = result && 'cena_do' in result.filters && persons > 1;

  return (
    <div className={cn('flex flex-col gap-2', className)}>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          submit(text);
        }}
        className="flex items-center gap-2 rounded-2xl border border-input bg-card px-3 py-2 focus-within:ring-[3px] focus-within:ring-ring/40"
      >
        <Sparkles className="size-5 flex-none text-primary" aria-hidden="true" />
        <label htmlFor="sentence" className="sr-only">
          Opisz wyjazd zdaniem
        </label>
        <input
          id="sentence"
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder="Opisz wyjazd, np. Grecja w lipcu do 8 tys., 2+1, all inclusive, blisko plaży"
          className="min-w-0 flex-1 bg-transparent py-1 text-[15px] outline-none placeholder:text-muted-foreground"
          maxLength={400}
          enterKeyHint="search"
        />
        <button
          type="submit"
          disabled={parse.isPending || text.trim().length < 2}
          className="inline-flex h-9 flex-none items-center gap-1 rounded-full bg-primary px-3 text-[13px] font-semibold text-primary-foreground disabled:opacity-50"
        >
          {parse.isPending ? <Loader2 className="size-4 animate-spin" aria-hidden="true" /> : <ArrowRight className="size-4" aria-hidden="true" />}
          Szukaj
        </button>
      </form>

      {!result && !parse.isPending && !text && (
        <div className="-mx-1 flex gap-1.5 overflow-x-auto px-1 [scrollbar-width:none]">
          {EXAMPLES.map((ex) => (
            <button
              key={ex}
              type="button"
              onClick={() => {
                setText(ex);
                submit(ex);
              }}
              className="flex-none whitespace-nowrap rounded-full border border-dashed border-input px-3 py-1 text-xs text-muted-foreground hover:bg-secondary"
            >
              {ex}
            </button>
          ))}
        </div>
      )}

      {parse.isError && (
        <p role="alert" className="text-sm text-destructive">
          Nie udało się zrozumieć zdania: {(parse.error as Error).message}
        </p>
      )}

      {result && (
        <div className="rounded-xl bg-secondary/60 px-3 py-2 text-[13px]" aria-live="polite">
          {result.chips.length > 0 ? (
            <p>
              <span className="font-semibold">Zrozumiałem:</span>{' '}
              {result.chips.map((c) => c.label).join(' · ')}
              <span className="text-muted-foreground"> ({result.source === 'gemini' ? 'Gemini' : 'reguły, bez AI'})</span>
            </p>
          ) : null}
          {canSwitchBudget && (
            <label className="mt-1 flex items-center gap-2 text-muted-foreground">
              <input
                type="checkbox"
                checked={total}
                onChange={(e) => {
                  setTotal(e.target.checked);
                  go(result, e.target.checked);
                }}
              />
              Kwota {String(result.filters.cena_do)} zł to budżet za wszystkich, nie za osobę
            </label>
          )}
          {result.not_understood.length > 0 && (
            <p className="mt-1 text-muted-foreground">Tego jeszcze nie filtruję: {result.not_understood.join(', ')}.</p>
          )}
          {result.warnings.map((w) => (
            <p key={w} className="mt-1 text-muted-foreground">
              {w}
            </p>
          ))}
        </div>
      )}
    </div>
  );
}
