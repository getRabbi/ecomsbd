import type { StringKey } from './i18n';

/**
 * A permission code (`order.write`, from the backend's `Permission`) in the
 * seller's words, for the Team page. A code the web does not know yet (a new
 * backend permission) is shown as it is rather than as a blank.
 */
export function permissionLabel(permission: string, t: (key: StringKey) => string): string {
  const key = `team.perm.${permission}` as StringKey;
  const label = t(key);
  return label === key ? permission : label;
}
