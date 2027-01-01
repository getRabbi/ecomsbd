import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../core/api/api_client.dart';
import '../hire/deliver.dart' show fileFormats;
import '../hire/explore.dart';
import '../hire/work.dart' show HireRow;
import '../market/listings.dart' show earnFromTerms;
import '../market/market_v2.dart';
import '../market/market_v2_api.dart';

/// Find creators and the offer on their page (the web's `lib/seller-find.ts` and
/// `lib/seller-offer.ts`). The goal comes first (D8): it decides which price a card shows.

const String sellGoal = 'sell';

/// The paid goals of the design, by format.
const List<String> paidGoals = <String>[
  'SHORT_VIDEO',
  'DEDICATED_VIDEO',
  'LIVE_SELLING',
  'UGC_ASSET',
];

const List<String> findTabs = <String>['you', 'working', 'saved', 'new'];

/// The orders of the list; the ones of the design first.
const Map<String, String> findSorts = <String, String>{
  'recommended': 'mv.x.sort.match',
  'lowest_price': 'mv.x.sort.price',
  'most_views': 's.find.sort.views',
  'most_delivered': 'mv.x.sort.sold',
  'top_rated': 'mv.x.sort.rating',
  'best_value': 'hire.ex.sort.best_value',
  'new': 'hire.ex.sort.new',
};

/// Orders by price say something only while a price is on the cards.
List<String> sortsFor(String goal) => <String>[
  for (final sort in findSorts.keys)
    if (goal != sellGoal || (sort != 'lowest_price' && sort != 'best_value'))
      sort,
];

/// What this creator did for the shop in the last days, from its own orders.
@immutable
class WithShop {
  const WithShop(this.json);

  final Json json;

  static WithShop? of(Object? json) => json is Json ? WithShop(json) : null;

  int _n(String key) => (json[key] as num?)?.toInt() ?? 0;

  int get orders => _n('orders');
  int get delivered => _n('delivered');
  int get returned => _n('returned');
  int get finished => _n('finished');
  int get days => _n('days');
  int get salesPaisa => _n('sales_paisa');
  int get commissionPaisa => _n('commission_paisa');
}

/// One creator of a list, with what the search says about them.
@immutable
class FoundCreator {
  const FoundCreator(
    this.creator, {
    this.reasons = const <String>[],
    this.together,
  });

  factory FoundCreator.fromExplore(Json row) => FoundCreator(
    CreatorModel.fromExplore(row),
    reasons: jsonStrings(row['reasons']),
    together: WithShop.of(row['with_you']),
  );

  final CreatorModel creator;
  final List<String> reasons;
  final WithShop? together;

  /// The tag on the photo: that they sell for this shop, else the first reason.
  String? get tag {
    if (together != null) return 's.find.tag.with';
    for (final code in const <String>[
      'TOP_RATED',
      'NICHE_MATCH',
      'OPEN_FOR_WORK',
      'VERIFIED_CHANNEL',
    ]) {
      if (reasons.contains(code)) return 's.find.tag.$code';
    }
    return null;
  }
}

/// What the newest API adds to a page of the search; empty from an older one.
extension FoundPage on ExplorePage {
  List<FoundCreator> get found => <FoundCreator>[
    for (final row in jsonRows(json['items'])) FoundCreator.fromExplore(row),
  ];

  /// How many creators work with this shop.
  int? get workingCount => (json['working'] as num?)?.toInt();
}

/// The prices the API is asked to put the fee on: each sum once, as `100,200`.
String amountsOf(Iterable<CreatorModel> creators, String goal) {
  if (goal == sellGoal) return '';
  final amounts = <int>{
    for (final creator in creators)
      if (creator.prices[goal] case final int paisa when paisa > 0) paisa,
  }.toList()..sort();
  return amounts.take(60).join(',');
}

/// Everybody once: the shop's own lists first, then the ones saved from the matches.
List<FoundCreator> everySaved(SavedCreators saved) {
  final seen = <String, FoundCreator>{};
  for (final row in <Json>[
    for (final list in saved.lists)
      for (final item in list.items)
        if (item['creator'] is Json) item['creator'] as Json,
    ...saved.saved,
  ]) {
    final found = FoundCreator.fromExplore(row);
    seen.putIfAbsent(found.creator.handle, () => found);
  }
  return seen.values.toList();
}

/// What a creator gets for one delivered order of this product.
int productPays(Json product) => earnFromTerms(
  jsonMap(product['terms']),
  (product['display_price_paisa'] as num?)?.toInt() ?? 0,
);

// ----------------------------------------------------------------- the offer ---

/// `POST /hires/quote`: every sum of the offer comes from here.
@immutable
class OfferQuote {
  const OfferQuote(this.json);

  final Json json;

  int _n(String key) => (json[key] as num?)?.toInt() ?? 0;

  int get fundingPaisa => _n('funding_paisa');
  int get feeBps => _n('fee_bps');
  int get feeGrossPaisa => _n('fee_gross_paisa');
  int get discountPaisa => _n('discount_paisa');
  int get feePaisa => _n('fee_paisa');
  int get totalPaisa => _n('total_paisa');
  int get maxAdvancePaisa => _n('max_advance_paisa');
  int get acceptHours => (json['accept_hours'] as num?)?.toInt() ?? 48;
  int get reviewHours => (json['review_hours'] as num?)?.toInt() ?? 72;
  String? get problem => json['problem'] as String?;
  bool get direct => json['protection'] == 'DIRECT_UNPROTECTED';
  bool get held => json['protection'] == 'ESCROW';
  Json get promotion => jsonMap(json['promotion']);

  /// As the API counts it; the most it takes is half.
  int part(int bps) => fundingPaisa * bps ~/ 10000;
}

/// The shares the shop may pay before the work starts.
const List<int> offerAdvances = <int>[0, 2500, 5000];

/// An offer for a paid job as the seller fills it in.
@immutable
class JobOffer {
  const JobOffer({
    required this.packageId,
    this.rush = false,
    this.productId,
    this.words = '',
    this.draftDue,
    this.advanceBps = 0,
    this.consent = false,
  });

  final String packageId;
  final bool rush;
  final String? productId;
  final String words;

  /// `null`: the package's own days from today.
  final DateTime? draftDue;
  final int advanceBps;
  final bool consent;

  JobOffer copyWith({
    String? packageId,
    bool? rush,
    String? Function()? productId,
    String? words,
    DateTime? draftDue,
    int? advanceBps,
    bool? consent,
  }) => JobOffer(
    packageId: packageId ?? this.packageId,
    rush: rush ?? this.rush,
    productId: productId == null ? this.productId : productId(),
    words: words ?? this.words,
    draftDue: draftDue ?? this.draftDue,
    advanceBps: advanceBps ?? this.advanceBps,
    consent: consent ?? this.consent,
  );
}

/// "2027-01-04" of a day in Dhaka.
String isoDay(DateTime at) =>
    '${at.year}-${'${at.month}'.padLeft(2, '0')}-${'${at.day}'.padLeft(2, '0')}';

/// Today in Dhaka, plus [days].
DateTime dhakaDay(DateTime now, [int days = 0]) {
  final today = inDhaka(now);
  return DateTime(today.year, today.month, today.day + days);
}

/// What the API needs: `total_paisa` is the sum on the screen, so another one now sends
/// nothing (D11).
Json offerBody(
  String handle,
  JobOffer offer,
  OfferQuote quote, {
  required int days,
  required DateTime now,
}) => <String, dynamic>{
  'creator_handle': handle,
  'package_id': offer.packageId,
  'rush': offer.rush,
  'instructions': offer.words.trim(),
  'draft_due': isoDay(offer.draftDue ?? dhakaDay(now, days)),
  'listing_id': offer.productId,
  'accept_unprotected': offer.consent,
  'advance_bps': quote.maxAdvancePaisa > 0 ? offer.advanceBps : 0,
  'total_paisa': quote.totalPaisa,
};

enum OfferLacks { price, product, consent }

/// The first thing still missing, or nothing.
OfferLacks? missingIn(
  JobOffer offer,
  OfferQuote? quote, {
  required bool needsProduct,
}) {
  if (needsProduct && offer.productId == null) return OfferLacks.product;
  if (quote == null || quote.problem != null) return OfferLacks.price;
  return quote.direct && !offer.consent ? OfferLacks.consent : null;
}

/// The video files go to the shop; the creator posts nothing.
bool filesOnly(String format) => fileFormats.contains(format);

// ---------------------------------------------------------------------- reads ---

class SellerFindRepository {
  const SellerFindRepository(this._api);

  final ApiClient _api;

  /// What the shop pays in all for these prices, by the price.
  Future<Map<int, int>> totals(String amounts) async => <int, int>{
    for (final MapEntry(:key, :value) in jsonMap(
      (await _api.get(
        '/creators/totals',
        query: <String, dynamic>{'amounts': amounts},
      ))['items'],
    ).entries)
      if (value is num) int.parse(key): value.toInt(),
  };

  Future<OfferQuote> quote(
    String handle,
    String packageId, {
    required bool rush,
  }) async => OfferQuote(
    await _api.post(
      '/hires/quote',
      body: <String, dynamic>{
        'creator_handle': handle,
        'package_id': packageId,
        'rush': rush,
      },
    ),
  );

  Future<HireRow> send(Json body) async =>
      HireRow(await _api.post('/hires', body: body));
}

final sellerFindRepositoryProvider = Provider<SellerFindRepository>(
  (ref) => SellerFindRepository(ref.watch(apiClientProvider)),
);

/// The totals of a list, by `amountsOf`. An older API has no such route: no price then,
/// and the creator's own page says it.
final creatorTotalsProvider = FutureProvider.autoDispose
    .family<Map<int, int>, String>((ref, amounts) async {
      if (amounts.isEmpty) return const <int, int>{};
      return ref.watch(sellerFindRepositoryProvider).totals(amounts);
    });

/// The shop's products creators can sell now.
final liveProductsProvider = FutureProvider.autoDispose<List<Json>>(
  (ref) => ref.watch(marketV2RepositoryProvider).liveListings(),
);

typedef OfferAsk = ({String handle, String packageId, bool rush});

/// The price of one package now; read again with `ref.invalidate` when a code or the API
/// itself changed it.
final offerQuoteProvider = FutureProvider.autoDispose
    .family<OfferQuote, OfferAsk>(
      (ref, ask) => ref
          .watch(sellerFindRepositoryProvider)
          .quote(ask.handle, ask.packageId, rush: ask.rush),
    );

/// Every kind of paid ad, in the order of the filter.
const List<String> formatCodes = <String>[
  'MIDROLL_SEGMENT',
  'DEDICATED_VIDEO',
  'SHORT_VIDEO',
  'OVERLAY_LOWER_THIRD',
  'OVERLAY_CORNER',
  'OVERLAY_TOP_BANNER',
  'END_CARD',
  'PINNED_LINK',
  'STORY_SET',
  'LIVE_SHOUTOUT',
  'LIVE_SELLING',
  'UGC_ASSET',
  'GIVEAWAY',
  'BUNDLE',
];
