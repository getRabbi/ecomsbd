import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../core/api/api_client.dart';
import '../market/trust.dart';
import 'work.dart';

/// V6 WP-H6.1 on the phone: reviews of a hire on V5's double-blind rules (mirrors
/// `backend/app/hires/reviews.py` and the web's `lib/hire-review.ts`; a test reads both).

/// `HIRE_TAGS` in `backend/app/reviews/trust.py`, in that order.
const hireReviewTags = <String, List<String>>{
  'SELLER': <String>[
    'GREAT_CONTENT',
    'ON_BRIEF',
    'POSTED_ON_TIME',
    'GOOD_RESULTS',
    'EASY_TO_WORK_WITH',
    'SLOW_TO_POST',
    'OFF_BRIEF',
    'LOW_EFFORT',
  ],
  'CREATOR': <String>[
    'PAYS_ON_TIME',
    'GOOD_PRODUCT',
    'FAST_REPLY',
    'CLEAR_BRIEF',
    'FAIR_CHANGES',
    'LATE_PAYMENT',
    'SLOW_REPLY',
    'MANY_CHANGES',
  ],
};

/// What the card says about the window; `null` = no card (nothing to review yet).
({String key, int n})? reviewLine(Json? review, {DateTime? now}) {
  if (review == null || review['state'] == 'NOT_YET') return null;
  final mine = review['mine'] != null;
  final theirs = review['theirs'] != null;
  if (review['enabled'] != true && !mine && !theirs) return null;
  if (mine && theirs) return (key: 'hire.rv.both', n: 0);
  if (review['state'] == 'CLOSED') return (key: 'hire.rv.closed', n: 0);
  final closes = review['closes_at'] as String?;
  final n = daysLeft(closes == null ? null : DateTime.parse(closes), now: now);
  if (mine) return (key: 'hire.rv.waiting', n: n);
  return (
    key: review['theirs_submitted'] == true ? 'hire.rv.theirs' : 'hire.rv.open',
    n: n,
  );
}

class HireReviewRepository {
  const HireReviewRepository(this._api);

  final ApiClient _api;

  Future<void> write(
    String hireId, {
    required int stars,
    required List<String> tags,
    String? text,
  }) async {
    final words = (text ?? '').trim();
    await _api.post(
      '/hires/$hireId/review',
      body: <String, dynamic>{
        'stars': stars,
        'tags': tags,
        'text': words.isEmpty ? null : words,
      },
    );
  }
}

final hireReviewRepositoryProvider = Provider<HireReviewRepository>((ref) {
  return HireReviewRepository(ref.watch(apiClientProvider));
});
