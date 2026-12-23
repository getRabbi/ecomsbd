'use client';

import { useState } from 'react';

import { Field, useAdmin } from '@/components/admin/AdminConsole';
import { FlagTable } from '@/components/admin/FlagTable';
import { PageHead, Panel, ShopPicker, Tabs } from '@/components/admin/parts';

/** What is on for everyone, or for one shop. */
export default function FlagsPage() {
  const admin = useAdmin();
  const [shop, setShop] = useState<{ tenant_id: string; name: string } | null>(null);
  const [find, setFind] = useState('');
  const [only, setOnly] = useState<'all' | 'on' | 'own'>('all');
  return (
    <>
      <PageHead title="Flags" hint={admin.can('admin.feature_flag_write') ? 'Switches for parts of the product. A change works at once.' : 'Switches for parts of the product. Your role can only look.'} />
      <Panel>
        <div className="admin__row">
          <Field label="Find a flag">
            <input className="input" type="search" autoComplete="off" value={find} onChange={(event) => setFind(event.target.value)} data-testid="flag-find" />
          </Field>
          <ShopPicker label="For one shop, or empty for everyone" value={shop} onChange={setShop} />
        </div>
        <Tabs label="Which flags" value={only} onChange={setOnly} tabs={{ all: 'All', on: 'On', own: shop ? 'Its own settings' : 'Different in some shops' }} />
        <FlagTable tenant={shop?.tenant_id ?? null} find={find} only={only === 'all' ? '' : only} />
      </Panel>
    </>
  );
}
