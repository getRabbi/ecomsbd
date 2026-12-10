/** Types for `shell-routes.mjs` (shared by next.config.ts, the shell layouts and pages). */
export const SHELL: '_shell';
export const SHELL_ROUTES: { prefix: string; param: string }[];
export function shellParams(param: string): Record<string, string>[];
export function shellRewrites(): { source: string; destination: string }[];
export function shellSegment(pathname: string | null | undefined, prefix: string): string | null;
