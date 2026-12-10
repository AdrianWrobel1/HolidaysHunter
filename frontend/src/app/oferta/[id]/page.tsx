import { PageShell, UnderConstruction } from '@/components/app/PageShell';

export default async function OfferPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return (
    <PageShell title="Oferta">
      <p className="mb-4 text-sm text-muted-foreground">ID: {id}</p>
      <UnderConstruction what="Strona oferty" />
    </PageShell>
  );
}
