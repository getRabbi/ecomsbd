import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../market/listings.dart';
import '../market/market_v2.dart' show Json, jsonMap, jsonRows, jsonStrings;

/// Posting a product on one page (D14, D15), the rules of the web's `lib/seller-post.ts`.

/// What shops of this kind usually pay.
@immutable
class UsualRate {
  const UsualRate(this.json);

  final Json json;

  num? get low => _pct('low_bps');
  num? get high => _pct('high_bps');

  num? _pct(String key) {
    final bps = json[key];
    if (bps is! num) return null;
    final pct = bps / 100;
    return pct == pct.roundToDouble() ? pct.toInt() : pct;
  }
}

/// `low`, `good` or `high` for this rate; `null` while too few products say anything.
String? rateAdvice(num ratePct, UsualRate? usual) {
  final low = usual?.low;
  final high = usual?.high;
  if (low == null || high == null) return null;
  return ratePct < low
      ? 'low'
      : ratePct > high
      ? 'high'
      : 'good';
}

/// The API keeps up to three key points of this many letters each.
const int pointLength = 200;

/// One text box is three points for the API: by line, and a long line goes on in the next
/// one.
List<String> sayPoints(String text) {
  final points = <String>[];
  for (final line in text.split('\n').map((one) => one.trim())) {
    var rest = line;
    while (rest.isNotEmpty) {
      final space = rest.length > pointLength
          ? rest.lastIndexOf(' ', pointLength)
          : -1;
      final end = rest.length <= pointLength
          ? rest.length
          : space > 0
          ? space
          : pointLength;
      points.add(rest.substring(0, end).trim());
      rest = rest.substring(end).trim();
    }
  }
  if (points.length > 3) {
    // More lines than points: the last one takes the rest, as far as it fits.
    final rest = points.skip(2).join(' ');
    points
      ..length = 2
      ..add(rest.length > pointLength ? rest.substring(0, pointLength) : rest);
  }
  return <String>[
    for (var i = 0; i < 3; i++) i < points.length ? points[i] : '',
  ];
}

String sayText(List<String> points) =>
    points.where((point) => point.isNotEmpty).join('\n');

/// The saved terms this page has no field for, when they are not the usual ones: they go
/// back unchanged, and the seller is told so (QA-03).
List<String> keptParts(Json? terms) {
  if (terms == null) return const <String>[];
  final who = jsonMap(terms['eligibility']);
  num n(Object? value, num usual) => value is num ? value : usual;
  return <String>[
    if (terms['tiers'] is List && (terms['tiers'] as List).isNotEmpty) 'tiers',
    if (n(terms['cap_paisa_per_order'], 0) > 0) 'cap',
    if (n(terms['new_customer_bonus_paisa'], 0) > 0) 'bonus',
    if (terms['scope'] == 'WHOLE_ORDER') 'scope',
    if (n(terms['attribution_window_days'], 7) != 7) 'window',
    if (terms['hold_days_override'] != null) 'hold',
    if (terms['valid_from'] != null || terms['valid_until'] != null) 'dates',
    if (n(who['min_level'], 1) > 1) 'level',
    if (jsonStrings(who['districts']).isNotEmpty) 'districts',
  ];
}

typedef Say = String Function(String key, [Map<String, Object?>? vars]);

/// What the seller reads before saving, one sentence each (QA-04): the server's answer, by
/// the rule that saving applies.
List<String> effectLines(
  Json effect, {
  required Say say,
  required String Function(DateTime at) day,
}) {
  String parts(String key) =>
      jsonStrings(effect[key]).map((part) => say('ls.part.$part')).join(', ');
  int n(String key) => (effect[key] as num?)?.toInt() ?? 0;
  final same = effect['same'] == true;
  final now = <String, Object?>{'n': n('creators_now')};
  final lines = <String>[];
  if (same) {
    lines.add(say('ls.effect.same'));
  } else if (effect['change'] == 'REDUCTION') {
    lines.add(
      say('ls.effect.lower', <String, Object?>{'what': parts('worse')}),
    );
    if (jsonStrings(effect['better']).isNotEmpty) {
      lines.add(
        say('ls.effect.alsoBetter', <String, Object?>{'what': parts('better')}),
      );
    }
    final at = DateTime.tryParse('${effect['effective_at']}');
    if (n('creators_waiting') > 0 && at != null) {
      lines.add(
        say('ls.effect.wait', <String, Object?>{
          'n': n('creators_waiting'),
          'days': n('notice_days'),
          'date': day(at),
        }),
      );
    }
    if (n('creators_now') > 0) lines.add(say('ls.effect.now', now));
  } else {
    lines.add(
      effect['change'] == 'IMPROVEMENT'
          ? say('ls.effect.better', <String, Object?>{'what': parts('better')})
          : say('ls.effect.neutral'),
    );
    if (n('creators_now') > 0) lines.add(say('ls.effect.now', now));
  }
  if (!same && n('creators_now') + n('creators_waiting') == 0) {
    lines.add(say('ls.effect.nobody'));
  }
  if (!same && n('creators_private') > 0) {
    lines.add(
      say('ls.effect.private', <String, Object?>{'n': n('creators_private')}),
    );
  }
  return lines;
}

// ---------------------------------------------------------------------- reads ---

/// The shop's products, by a word.
final shopProductsProvider = FutureProvider.autoDispose
    .family<List<Json>, String>(
      (ref, search) async => jsonRows(
        (await ref
            .watch(apiClientProvider)
            .get(
              '/products',
              query: <String, dynamic>{
                'limit': 20,
                if (search.isNotEmpty) 'search': search,
              },
            ))['items'],
      ),
    );

final usualRateProvider = FutureProvider.autoDispose.family<UsualRate, String>(
  (ref, category) async => UsualRate(
    await ref
        .watch(apiClientProvider)
        .get(
          '/market/usual-commission',
          query: <String, dynamic>{'category': category},
        ),
  ),
);

/// What one delivered order costs the shop: the API's fee on what the creator earns.
final orderFeeProvider = FutureProvider.autoDispose.family<Json, int>(
  (ref, earnPaisa) => ref
      .watch(apiClientProvider)
      .get(
        '/promotions/quote',
        query: <String, dynamic>{'type': 'COMMISSION', 'amount': earnPaisa},
      ),
);

/// What new terms (as JSON text) do to the creators of a listing.
final termsEffectProvider = FutureProvider.autoDispose
    .family<Json, ({String id, String terms})>(
      (ref, ask) => ref
          .watch(listingsRepositoryProvider)
          .effect(ask.id, jsonDecode(ask.terms) as Json),
    );
