import { OfferDetailScreen } from '@/components/offer/OfferDetailScreen';

export default async function OfferPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return (
    <main>
      <OfferDetailScreen id={id} />
    </main>
  );
}
