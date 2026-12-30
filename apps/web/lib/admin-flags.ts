/** What each feature flag does, in one plain line, by group. The keys are the API's
 * (`FlagKey` in backend/app/common/feature_flags.py); tests/admin-panel.test.mjs compares them. */

export const FLAG_GROUPS = ['Orders and chat', 'Confirmation', 'Couriers', 'Money', 'Creator network', 'Creator hire', 'Not used', 'New'] as const;
export type FlagGroup = (typeof FLAG_GROUPS)[number];

const HELP: Record<Exclude<FlagGroup, 'New'>, Record<string, string>> = {
  'Orders and chat': {
    ai_parse_enabled: 'AI helps to read an order out of a chat message.',
    autopilot_enabled: 'Autopilot makes orders from ready chat drafts by itself.',
    intake_device_enabled: 'A linked phone sends orders from its chat apps.',
    extension_enabled: 'The Chrome extension reads orders from Messenger and WhatsApp Web.',
    meta_official_path_enabled: "Messenger and WhatsApp connect through Meta's official way.",
    delivery_rules_enabled: 'Shops set their own delivery charges by area.',
    order_documents_enabled: 'Invoices and shipping labels to print.',
    product_events_enabled: 'Counts the steps shops take (for the numbers page).',
    bdcourier_enabled: "Customer history from BD Courier, with the shop's own key.",
  },
  Confirmation: {
    confirmation_engine_enabled: 'Asks customers to confirm an order.',
    voice_confirmation_enabled: 'Confirmation by an automatic phone call.',
    voice_routing_enabled: 'Press 3 connects the customer to the shop; calls back to our number reach the shop.',
    confirmation_sms_link_enabled: 'After the last unanswered call, an SMS with a link to confirm.',
    callback_sms_enabled: "After the customer asks for a call back, an SMS with the shop's number.",
    sms_call_line_enabled: "Puts the shop's number at the end of an SMS when it still fits in one.",
    alpha_sms_enabled: 'Alpha SMS sends the SMS to customers. Its account must be on too.',
  },
  Couriers: {
    steadfast_enabled: 'Steadfast: connect, book and track.',
    pathao_enabled: 'Pathao: connect, book and track.',
    redx_enabled: 'RedX: connect, book and track.',
    carrybee_enabled: 'Carrybee: connect, book and track.',
  },
  Money: {
    manual_payments_enabled: 'Shops pay by bKash or Nagad and type the TrxID.',
    shop_balance_enabled: 'Shops on the web add money to a balance and may let their plan renew from it. Off stops new top-ups and new renewals by itself; what a shop already agreed to goes on. Not before the legal review of the balance text.',
    eps_payments_enabled: 'Shops on the web pay online on the EPS page: plans, packs and fee invoices. Off stops new payments only. A shop can have its own setting.',
    bkash_web_billing_enabled: 'Payment inside the web app through bKash.',
    play_billing_enabled: 'Payment in the Android app through Google Play.',
    referrals_enabled: 'A shop invites another shop and both get a reward.',
  },
  'Creator network': {
    market_enabled: 'The Creators part of the shop, and its deals. A shop can have its own setting.',
    market_public_enabled: 'The public pages: deals, shops and the /go links.',
    market_creator_signup_enabled: 'Anyone may open a creator Studio.',
    market_landing_orders_enabled: "Customers order on a deal's own page.",
    market_ai_copilot_enabled: 'AI writes the listing and the content kit.',
    market_embeddings_enabled: 'Matching by meaning. Off: matching by category.',
    market_learned_ranker_enabled: 'The learned order of deals. Off: the simple count.',
    market_escrow_enabled: 'Commission is held by a payment partner. Off: the shop pays the creator itself.',
    market_messenger_ref_enabled: 'Orders from Messenger count for the creator who sent them.',
    market_digest_enabled: 'Daily summary for creators and to-dos for shops.',
    market_disputes_enabled: 'Shops and creators can open a dispute.',
    market_reviews_enabled: 'Shops and creators review each other.',
    market_today_enabled: 'Shops and creators show a card for 24 hours on the home page.',
    creator_intro_enabled: 'One intro video on a creator\'s profile, a YouTube link. Off: it is gone from every profile. A creator can have its own setting.',
    market_smart_replies_enabled: 'Ready answers in the deal chat.',
    market_customer_share_enabled: 'A customer can share the order and earn.',
  },
  'Creator hire': {
    hire_enabled: 'Hiring creators for a fixed job. A shop or creator can have its own setting.',
    hire_campaigns_enabled: 'Hire briefs that many creators can answer.',
    hire_direct_enabled: 'Hiring one creator directly.',
    hire_direct_unprotected_enabled: 'Direct hires where the shop pays the creator itself, with no protection.',
    hire_swarm_enabled: 'One brief for many small creators at once.',
    hire_cpm_enabled: 'Paying by views, where views can be checked.',
    hire_ai_helpers_enabled: 'AI helps with briefs, prices and matching for hires.',
    social_youtube_enabled: 'Reads views and followers from YouTube.',
    social_meta_enabled: 'Reads views and followers from Facebook and Instagram.',
    social_tiktok_enabled: 'Reads views and followers from TikTok.',
    overlay_studio_enabled: 'The studio for frames and overlays on videos.',
    creator_explore_enabled: 'Creators browse shops and jobs.',
  },
  // In the API's list, but no code asks for them.
  'Not used': {
    provider_auto_address: 'Changes nothing today.',
    risk_aggregator_fallback: 'Changes nothing today.',
    courier_recommendation_enabled: 'Changes nothing today.',
    reconciliation_auto_match: 'Changes nothing today.',
    reconciliation_shadow_mode: 'Changes nothing today.',
  },
};

export const FLAG_KEYS = Object.values(HELP).flatMap((flags) => Object.keys(flags));

/** A flag that is newer than this list still shows, under "New". */
export function flagHelp(key: string): { group: FlagGroup; text: string } {
  for (const [group, flags] of Object.entries(HELP)) {
    const text = flags[key];
    if (text) return { group: group as FlagGroup, text };
  }
  return { group: 'New', text: key.replace(/_/g, ' ') };
}
