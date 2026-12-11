import { ImageOff } from 'lucide-react';

import { cn } from '@/lib/utils';

/** Zdjęcie hotelu z biura (zewnętrzny adres) z neutralnym tłem, gdy go brak. */
export function OfferImage({ src, alt, className }: { src: string | null; alt: string; className?: string }) {
  if (!src) {
    return (
      <div className={cn('flex items-center justify-center bg-secondary text-muted-foreground', className)}>
        <ImageOff className="size-5" aria-hidden="true" />
        <span className="sr-only">Brak zdjęcia</span>
      </div>
    );
  }
  // Zdjęcia pochodzą z wielu domen biur, więc zwykły <img> zamiast next/image.
  // eslint-disable-next-line @next/next/no-img-element
  return <img src={src} alt={alt} loading="lazy" className={cn('bg-secondary object-cover', className)} />;
}
