/**
 * V6 WP-H6.2: what a paid-work list showed and what was opened (spec §2.10.12), sent to
 * `POST /v1/hire/events` the way V5 sends deal events. The lists mirror
 * `backend/app/discovery/hire/signals.py`; a test reads that file. Counters only.
 */
import type { EventSink } from './discovery';

/** A creator looks at campaigns. */
export const BRIEF_EVENTS: EventSink = { path: '/hire/events', subject: 'campaign_id' };
/** A shop looks at creators. */
export const CREATOR_EVENTS: EventSink = { path: '/hire/events', subject: 'creator_handle' };

export const HIRE_SURFACES = {
  opportunities: 'campaign_id',
  explore: 'creator_handle',
  spotlight: 'creator_handle',
  brief_creators: 'creator_handle',
} as const;

/** Every ranked V6 list answers with these (one impression per item and response). */
export interface Served {
  request_id?: string;
  model_version?: string;
}
