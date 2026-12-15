/** P2: waits before the 2nd and 3rd try of a GET that never got an answer. */
export const RETRY_DELAYS_MS = [400, 1200];

/** A gateway status: the request did not reach the API, or the API was restarting. */
function gatewayStatus(status: number): boolean {
  return status === 502 || status === 503 || status === 504;
}

function wait(ms: number, signal?: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(resolve, ms);
    signal?.addEventListener(
      'abort',
      () => {
        clearTimeout(timer);
        reject(signal.reason ?? new DOMException('Aborted', 'AbortError'));
      },
      { once: true },
    );
  });
}

/**
 * P2: try an idempotent read again, quietly, when it got no answer at all.
 *
 * Right after a hard load the first reads sometimes failed in the network
 * layer (status 0, a `TypeError` from fetch) or at the platform's gateway
 * (502/503/504 with no API body), and the page showed "Could not reach the
 * server" although "Try again" worked a second later. A GET changes nothing,
 * so it is sent up to twice more before that message is shown. An answer from
 * the API itself (any 4xx, a 500 with its JSON) is final, and an aborted call
 * (the screen moved on) is never retried.
 */
export async function withQuietRetry(
  send: () => Promise<Response>,
  signal?: AbortSignal,
  delays: readonly number[] = RETRY_DELAYS_MS,
): Promise<Response> {
  for (let attempt = 0; ; attempt += 1) {
    const last = attempt >= delays.length;
    try {
      const response = await send();
      if (last || !gatewayStatus(response.status)) {
        return response;
      }
    } catch (caught) {
      if (last || signal?.aborted || !(caught instanceof TypeError)) {
        throw caught;
      }
    }
    await wait(delays[attempt] ?? 0, signal);
  }
}
