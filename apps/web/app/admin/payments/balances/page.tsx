import { PageHead } from '@/components/admin/parts';
import { ShopBalances } from '@/components/admin/ShopBalances';

/** Payments → Shop balances: money that belongs to shops, and writing down what was sent back. */
export default function ShopBalancesPage() {
  return (
    <>
      <PageHead title="Shop balances" hint="Money shops paid ahead. It is theirs until a plan is renewed from it." />
      <ShopBalances />
    </>
  );
}
