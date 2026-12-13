import type { BestTimeResponse, OfferResponse } from '@/types/api';
import type { PriceAge } from './value';

export type BuyVerdict = 'buy' | 'wait' | 'check' | 'neutral';

export interface BuyDecision {
  verdict: BuyVerdict;
  title: string;
  reasons: string[];
}

/**
 * "Kup teraz albo czekaj" z trzech źródeł, których nie zgadujemy:
 * 1. wiek ceny (stara cena = najpierw sprawdź),
 * 2. wartość: o ile taniej niż mediana podobnych ofert i czy to najniższa cena tej oferty,
 * 3. jak zwykle zmieniały się ceny w tym kraju w miarę zbliżania się wylotu (best-time).
 */
export function buyDecision(
  value: OfferResponse['value'],
  age: PriceAge | null,
  rec: BestTimeResponse['recommendation'] | undefined,
  thresholdPct: number,
): BuyDecision {
  if (age?.stale) {
    return {
      verdict: 'check',
      title: 'Najpierw sprawdź cenę',
      reasons: [`${age.label}. Cena mogła się zmienić, więc nie oceniamy jej, dopóki import jej nie potwierdzi.`],
    };
  }
  const reasons: string[] = [];
  const pct = value ? Math.round(value.pct) : null;
  const strong = pct !== null && pct >= thresholdPct;
  const lowest = value?.lowest_days != null;
  if (pct !== null) {
    reasons.push(
      pct >= 1 ? `${pct}% taniej niż zwykle (${value!.proof.toLowerCase()}).` : pct <= -1 ? `${Math.abs(pct)}% drożej niż zwykle.` : 'Cena jak zwykle dla podobnych ofert.',
    );
  }
  if (lowest) reasons.push(value!.lowest_days! >= 90 ? 'To najniższa cena tej oferty od 90 dni.' : `To najniższa cena tej oferty, odkąd ją śledzimy (${value!.lowest_days} dni).`);
  if (rec && rec.verdict !== 'insufficient_data') reasons.push(rec.message);

  if (strong && rec?.verdict !== 'wait') return { verdict: 'buy', title: 'Kupuj teraz', reasons };
  if (strong && rec?.verdict === 'wait') {
    return { verdict: 'buy', title: 'Dobra cena już teraz', reasons: [...reasons, 'Ceny w tym kraju zwykle jeszcze spadają, ale ta oferta już jest wyraźnie poniżej normy.'] };
  }
  if (rec?.verdict === 'buy_now') return { verdict: 'buy', title: 'Raczej kupuj', reasons };
  if (rec?.verdict === 'wait' || (pct !== null && pct <= -5)) return { verdict: 'wait', title: 'Warto poczekać', reasons };
  if (pct === null && (!rec || rec.verdict === 'insufficient_data')) {
    return { verdict: 'neutral', title: 'Za mało danych', reasons: ['Nie mamy jeszcze dość podobnych ofert ani historii cen, żeby doradzić.'] };
  }
  return { verdict: 'neutral', title: 'Bez pośpiechu', reasons: reasons.length ? reasons : ['Cena typowa, nic nie wskazuje na szybką zmianę.'] };
}
