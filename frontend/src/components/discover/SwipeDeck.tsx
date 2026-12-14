'use client';

import { useCallback, useEffect, useImperativeHandle, useRef, useState, type Ref } from 'react';

import { cn } from '@/lib/utils';

export type SwipeDir = 'left' | 'right' | 'up';

export interface SwipeDeckHandle {
  /** Animuje wyrzucenie górnej karty (dla przycisków i klawiatury). */
  swipe: (dir: SwipeDir) => void;
}

const THRESHOLD_X = 110;
const THRESHOLD_UP = 120;
const FLY_MS = 260;

/**
 * Stos kart do przesuwania palcem lub myszą: w prawo = tak, w lewo = nie, w górę = bardzo.
 * Działa też strzałkami na klawiaturze. Linki, przyciski i pola tekstowe na karcie nie
 * zaczynają przesuwania, więc da się w nie normalnie kliknąć.
 */
export function SwipeDeck<T>({
  items,
  getKey,
  renderCard,
  onSwipe,
  allowUp = true,
  labels = { left: 'NIE', right: 'TAK', up: 'BARDZO!' },
  className,
  ref,
  keyboard = true,
}: {
  items: T[];
  getKey: (item: T) => string;
  renderCard: (item: T, top: boolean) => React.ReactNode;
  onSwipe: (item: T, dir: SwipeDir) => void;
  allowUp?: boolean;
  labels?: { left: string; right: string; up: string };
  className?: string;
  ref?: Ref<SwipeDeckHandle>;
  keyboard?: boolean;
}) {
  const top = items[0];
  const [drag, setDrag] = useState<{ x: number; y: number } | null>(null);
  const [flying, setFlying] = useState<SwipeDir | null>(null);
  const start = useRef<{ x: number; y: number; id: number } | null>(null);
  const busy = useRef(false);

  const finish = useCallback(
    (dir: SwipeDir) => {
      if (!top || busy.current) return;
      busy.current = true;
      setFlying(dir);
      window.setTimeout(() => {
        onSwipe(top, dir);
        setFlying(null);
        setDrag(null);
        busy.current = false;
      }, FLY_MS);
    },
    [top, onSwipe],
  );

  useImperativeHandle(ref, () => ({ swipe: finish }), [finish]);

  useEffect(() => {
    if (!keyboard) return;
    const onKey = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement | null;
      if (el && el.closest('input, textarea, select, [contenteditable="true"]')) return;
      if (e.key === 'ArrowLeft') finish('left');
      else if (e.key === 'ArrowRight') finish('right');
      else if (e.key === 'ArrowUp' && allowUp) {
        e.preventDefault();
        finish('up');
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [finish, allowUp, keyboard]);

  const onPointerDown = (e: React.PointerEvent) => {
    if (busy.current) return;
    if ((e.target as HTMLElement).closest('a, button, input, textarea, select, label')) return;
    start.current = { x: e.clientX, y: e.clientY, id: e.pointerId };
    (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
    setDrag({ x: 0, y: 0 });
  };
  const onPointerMove = (e: React.PointerEvent) => {
    if (!start.current || start.current.id !== e.pointerId) return;
    setDrag({ x: e.clientX - start.current.x, y: e.clientY - start.current.y });
  };
  const onPointerUp = (e: React.PointerEvent) => {
    if (!start.current || start.current.id !== e.pointerId) return;
    const d = { x: e.clientX - start.current.x, y: e.clientY - start.current.y };
    start.current = null;
    if (allowUp && d.y < -THRESHOLD_UP && Math.abs(d.x) < THRESHOLD_X) finish('up');
    else if (d.x > THRESHOLD_X) finish('right');
    else if (d.x < -THRESHOLD_X) finish('left');
    else setDrag(null);
  };

  const x = flying === 'right' ? 700 : flying === 'left' ? -700 : (drag?.x ?? 0);
  const y = flying === 'up' ? -900 : flying ? (drag?.y ?? 0) : (drag?.y ?? 0) * 0.35;
  const rot = flying === 'up' ? 0 : x / 18;
  const strength = Math.min(1, Math.max(Math.abs(x) / THRESHOLD_X, allowUp ? -y / THRESHOLD_UP : 0));
  const hint: SwipeDir | null = flying
    ? flying
    : drag
      ? allowUp && -drag.y > Math.abs(drag.x) && drag.y < -30
        ? 'up'
        : drag.x > 20
          ? 'right'
          : drag.x < -20
            ? 'left'
            : null
      : null;

  return (
    <div className={cn('relative select-none', className)}>
      {items.slice(0, 3).reverse().map((item, revIdx, arr) => {
        const depth = arr.length - 1 - revIdx; // 0 = górna
        const isTop = depth === 0;
        const style: React.CSSProperties = isTop
          ? {
              transform: `translate(${x}px, ${y}px) rotate(${rot}deg)`,
              transition: drag && !flying ? 'none' : `transform ${FLY_MS}ms ease-out`,
              touchAction: 'none',
            }
          : {
              transform: `translateY(${depth * 10}px) scale(${1 - depth * 0.04})`,
              transition: 'transform 200ms ease-out',
            };
        return (
          <div
            key={getKey(item)}
            className={cn('absolute inset-0', isTop ? 'z-20 cursor-grab active:cursor-grabbing' : 'pointer-events-none z-10')}
            style={style}
            aria-hidden={!isTop}
            {...(isTop ? { onPointerDown, onPointerMove, onPointerUp, onPointerCancel: onPointerUp } : {})}
          >
            {renderCard(item, isTop)}
            {isTop && hint && (
              <div
                className={cn(
                  'pointer-events-none absolute top-24 rounded-xl border-4 px-3 py-1 text-2xl font-black tracking-wider',
                  hint === 'right' && 'left-5 -rotate-12 border-emerald-500 text-emerald-500',
                  hint === 'left' && 'right-5 rotate-12 border-rose-500 text-rose-500',
                  hint === 'up' && 'left-1/2 top-1/3 -translate-x-1/2 border-pink-500 bg-white/80 text-pink-500',
                )}
                style={{ opacity: flying ? 1 : Math.max(0.15, strength) }}
                aria-hidden="true"
              >
                {labels[hint]}
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}
