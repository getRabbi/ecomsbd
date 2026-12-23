'use client';

import { CasePage } from '@/components/admin/Cases';

/** What sellers and creators sent with "Send feedback" in the app or on the web. */
export default function FeedbackPage() {
  return <CasePage title="Feedback" hint="Sent from the app and the web. Open one to see its picture and to answer." feedback />;
}
