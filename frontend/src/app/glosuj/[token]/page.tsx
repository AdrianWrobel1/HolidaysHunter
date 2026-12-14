import type { Metadata } from 'next';

import { GuestVoteScreen } from '@/components/together/GuestVoteScreen';

export const metadata: Metadata = {
  title: 'Wybierzmy razem wakacje',
  description: 'Oceń kilka ofert wakacji: 👍, 👎 albo ❤️. Bez logowania.',
  // prywatny link: nie do wyszukiwarek
  robots: { index: false, follow: false },
};

export default async function GuestVotePage({ params }: { params: Promise<{ token: string }> }) {
  const { token } = await params;
  return <GuestVoteScreen token={token} />;
}
