import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../core/api/api_client.dart';
import 'work.dart';

/// V6 WP-H4 on the phone: swarm slots, badges, Spotlight, niche leaderboards and
/// result cards (spec §5, H12). The rules match the web's `lib/hire-growth.ts`
/// and the API (`hire_campaigns/swarm.py`, `creator_profiles/growth.py`,
/// `hires/result_card.py`); a test reads them.

/// `backend/app/creator_profiles/growth.py` BADGES, in that order.
const growthBadges = <String>[
  'VERIFIED_VIEWS',
  'TOP_RATED',
  'ON_TIME_PRO',
  'RISING',
  'LIVE_SELLER',
];
const boardMetrics = <String>['VIEWS', 'SALES'];
const boardAll = 'ALL';
const maxSlots = 200;
const cardStates = <String>['REQUESTED', 'ALLOWED', 'REFUSED'];

/// A creator may join: a swarm with a free slot, open, eligible, not in it yet.
bool canJoin(Json opportunity) {
  final swarm = opportunity['swarm'] as Json?;
  final reasons = opportunity['reasons'] as List<dynamic>? ?? const <dynamic>[];
  return swarm != null &&
      opportunity['accepting'] == true &&
      reasons.isEmpty &&
      opportunity['my_slot'] == null &&
      ((swarm['slots_left'] as num?) ?? 0) > 0;
}

/// Each side's result-card buttons (`app/hires/result_card.py`).
List<String> cardActions({
  required bool seller,
  required String state,
  required String? card,
}) {
  final measured = state == 'MEASURING' || state == 'SETTLED';
  if (!seller) {
    return measured && card == null ? const <String>['ask'] : const <String>[];
  }
  if (card == 'REQUESTED') return const <String>['allow', 'refuse'];
  if (card == 'ALLOWED') return const <String>['refuse'];
  return const <String>[];
}

/// The headline: orders first ("sold 47 orders"), else verified views, else clicks.
({String key, int n})? cardHeadline(Json card) {
  if (card['state'] != 'ALLOWED') return null;
  final orders = (card['orders'] as num?)?.toInt() ?? 0;
  final views = (card['views'] as num?)?.toInt() ?? 0;
  final clicks = (card['clicks'] as num?)?.toInt() ?? 0;
  if (orders > 0) return (key: 'hire.g.card.orders', n: orders);
  if (views > 0) return (key: 'hire.g.card.views', n: views);
  if (clicks > 0) return (key: 'hire.g.card.clicks', n: clicks);
  return null;
}

class HireGrowthRepository {
  const HireGrowthRepository(this._api);

  final ApiClient _api;

  Future<Json> join(String campaignId, String? platform) => _api.post(
    '/opportunities/$campaignId/join',
    body: <String, dynamic>{'platform': platform},
  );

  Future<Json> slots(String campaignId) =>
      _api.get('/hire/campaigns/$campaignId/slots');

  Future<Json> spotlight() => _api.get('/creators/spotlight');

  Future<Json> board(String metric, String niche) => _api.get(
    '/creators/leaderboards',
    query: <String, dynamic>{'metric': metric, 'niche': niche},
  );

  Future<Json> card(String hireId) => _api.get('/hires/$hireId/result-card');

  Future<Json> cardStep(String hireId, String action) => action == 'ask'
      ? _api.post('/hires/$hireId/result-card')
      : _api.post(
          '/hires/$hireId/result-card/consent',
          body: <String, dynamic>{'allow': action == 'allow'},
        );
}

final hireGrowthRepositoryProvider = Provider<HireGrowthRepository>((ref) {
  return HireGrowthRepository(ref.watch(apiClientProvider));
});
