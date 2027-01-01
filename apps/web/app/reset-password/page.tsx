'use client';

import { Frame } from '@/components/login/Frame';
import { NewPassword } from '@/components/login/NewPassword';
import { useWords } from '@/components/login/parts';

/** Where the link in a reset e-mail lands, and "Change password" in the settings. */
export default function ResetPasswordPage() {
  const { t } = useWords();
  return (
    <Frame aside={{ picture: 'nabil', ...t.aside.safe, help: true }}>
      <NewPassword />
    </Frame>
  );
}
