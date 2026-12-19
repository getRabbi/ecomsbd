import { redirect } from 'next/navigation';

/** There are no plans any more (fees program P6): old links open the workstation page. */
export default function OldPlansPage() {
  redirect('/workstation');
}
