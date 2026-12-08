import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../core/api/api_client.dart';
import 'work.dart';

/// V6 Phase H5 on the phone: predicted views (§4.1), price advice (§4.2), Value
/// Score (§4.3), recommendations (§4.4) and the suggested team (§4.5). The rules
/// match the web's `lib/hire-intel.ts` and the API (`discovery/hire/*`); a test
/// reads them. Predictions rank and advise; they never change an amount.

/// Where P25 and the median sit on a bar from P10 to P90 (per cent).
({int p25, int median}) predictionBar(Json p) {
  final p10 = (p['p10'] as num).toDouble();
  final p90 = (p['p90'] as num).toDouble();
  final span = p90 - p10;
  if (span <= 0) return (p25: 50, median: 50);
  int at(String key) =>
      (((p[key] as num).toDouble() - p10) / span * 100).round();
  return (p25: at('p25'), median: at('median'));
}

/// The share of the video's viewers who see the placement, when not all of them.
int? exposurePercent(Json p) {
  final share = (p['exposure'] as num?)?.toDouble() ?? 1;
  return share < 1 ? (share * 100).round() : null;
}

/// `rate_bps` → whole per cent.
int percentOf(num bps) => (bps / 100).round();

/// What the wizard sends for advice; `null` until the budget step can ask.
Json? budgetAdviceBody({
  required int? budgetPaisa,
  required String format,
  required List<String> platforms,
  required String category,
}) {
  if (budgetPaisa == null ||
      budgetPaisa <= 0 ||
      format.isEmpty ||
      platforms.isEmpty) {
    return null;
  }
  return <String, dynamic>{
    'budget_paisa': budgetPaisa,
    'format': format,
    'platforms': platforms,
    'category': category.isEmpty ? null : category,
  };
}

class HireIntelRepository {
  HireIntelRepository(this._api);

  final ApiClient _api;

  /// The creator's fair range on one brief item and platform (H5.2).
  Future<Json> bidAdvice(
    String campaignId,
    String platform, {
    String? itemId,
  }) => _api.get(
    '/opportunities/$campaignId/advice',
    query: <String, dynamic>{
      'platform': platform,
      if (itemId != null) 'item_id': itemId,
    },
  );

  /// What a budget buys (seller, H5.2).
  Future<Json> budgetAdvice(Json body) =>
      _api.post('/hire/campaigns/advice', body: body);
}

final hireIntelRepositoryProvider = Provider<HireIntelRepository>((ref) {
  return HireIntelRepository(ref.watch(apiClientProvider));
});
