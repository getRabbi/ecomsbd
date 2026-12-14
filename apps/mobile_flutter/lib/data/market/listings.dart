/// Listings (L-4): the phone's "Post a listing" draft, its API payloads, the
/// seller's listing page data (B4/B5), and what a creator earns per order.
///
/// Same numbers as the web's `lib/listings.ts`: the creator's rate applies to
/// the price after the buyer discount; every estimate is labelled on screen.
library;

import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../core/api/api_client.dart';

/// The steps of "Post a listing", one screen each on the phone.
const listingSteps = <String>[
  'goal',
  'product',
  'commission',
  'creators',
  'order',
  'brief',
  'check',
];

const listingPlatforms = <String>[
  'FACEBOOK',
  'INSTAGRAM',
  'TIKTOK',
  'YOUTUBE',
  'WHATSAPP',
];

const listingDestinations = <String>[
  'FORM',
  'MESSENGER',
  'WHATSAPP',
  'WEBSITE',
];

/// The seller's answers so far.
class ListingDraft {
  String goal = 'sell';
  String? productId;
  String productName = '';
  int productPricePaisa = 0;
  bool newProduct = false;
  String newName = '';
  String newPrice = '';
  String? newCategory;
  String newDescription = '';
  String basis = 'PERCENT';
  int ratePct = 12;
  int fixedTaka = 100;
  int discountPct = 0;
  bool samples = false;
  String join = 'OPEN';
  List<String> niches = <String>[];
  List<String> platforms = <String>[];
  int minFollowers = 0;
  int maxCreators = 0;
  String destination = 'FORM';
  String destinationUrl = '';
  List<String> points = <String>['', '', ''];
  String doText = '';
  String dontText = '';
  String hashtags = '';

  int get pricePaisa => newProduct ? takaToPaisa(newPrice) : productPricePaisa;
}

int takaToPaisa(String text) {
  const bn = '০১২৩৪৫৬৭৮৯';
  final ascii = text.split('').map((c) {
    final i = bn.indexOf(c);
    return i >= 0 ? '$i' : c;
  }).join();
  final value = double.tryParse(ascii.replaceAll(',', '').trim());
  return value == null || value <= 0 ? 0 : (value * 100).round();
}

int buyerPricePaisa(int pricePaisa, int discountPct) =>
    (pricePaisa * (100 - discountPct) / 100).round();

/// What a creator earns on one delivered order (before tiers and bonus).
int earnPerOrderPaisa({
  required String basis,
  required int pricePaisa,
  required int discountPct,
  required int ratePct,
  required int fixedTaka,
}) {
  if (basis == 'FIXED') return fixedTaka * 100;
  return (buyerPricePaisa(pricePaisa, discountPct) * ratePct / 100).round();
}

int draftEarnPaisa(ListingDraft d) => earnPerOrderPaisa(
  basis: d.basis,
  pricePaisa: d.pricePaisa,
  discountPct: d.discountPct,
  ratePct: d.ratePct,
  fixedTaka: d.fixedTaka,
);

/// From the API's terms (`/market/listings/{id}/me`, feed `commission`).
int earnFromTerms(Map<String, dynamic>? terms, int pricePaisa) {
  if (terms == null || terms['basis'] == null) return 0;
  final discount = ((terms['customer_discount_bps'] as num?) ?? 0) / 100;
  if (terms['basis'] == 'FIXED') {
    return ((terms['fixed_paisa_per_unit'] as num?) ?? 0).toInt();
  }
  final rate = ((terms['rate_bps'] as num?) ?? 0) / 10000;
  return (pricePaisa * (100 - discount) / 100 * rate).round();
}

bool httpsUrlOk(String url) => RegExp(
  r'^https://[a-z0-9.-]+\.[a-z]{2,}(?::\d{2,5})?(?:[/?#]\S*)?$',
  caseSensitive: false,
).hasMatch(url.trim());

/// The first step that still needs an answer, as `(step, stringKey)`.
(int, String)? firstProblem(ListingDraft d) {
  if (d.goal != 'sell') return (0, 'ls.err.goal');
  if (d.newProduct) {
    if (d.newName.trim().length < 3) return (1, 'ls.err.name');
    if (takaToPaisa(d.newPrice) <= 0) return (1, 'ls.err.price');
    if (d.newCategory == null) return (1, 'ls.err.category');
  } else if (d.productId == null) {
    return (1, 'ls.err.product');
  }
  if (d.basis == 'PERCENT' && (d.ratePct < 5 || d.ratePct > 50)) {
    return (2, 'ls.err.rate');
  }
  if (d.basis == 'FIXED' && d.fixedTaka < 30) return (2, 'ls.err.fixed');
  if (d.destination == 'WEBSITE' && !httpsUrlOk(d.destinationUrl)) {
    return (4, 'ls.err.url');
  }
  return null;
}

Map<String, dynamic> termsPayload(ListingDraft d) => <String, dynamic>{
  'basis': d.basis,
  if (d.basis == 'PERCENT') 'rate_bps': d.ratePct * 100,
  if (d.basis == 'FIXED') 'fixed_paisa_per_unit': d.fixedTaka * 100,
  'customer_discount_bps': d.discountPct * 100,
  'samples_allowed': d.samples,
};

List<String> hashtagList(String text) => <String>[
  for (final raw in text.split(RegExp(r'[\s,]+')))
    if (raw.replaceAll('#', '').trim().isNotEmpty)
      '#${raw.replaceAll('#', '').trim()}',
].take(10).toList();

Map<String, dynamic>? briefPayload(ListingDraft d) {
  final points = <String>[
    for (final p in d.points)
      if (p.trim().isNotEmpty) p.trim(),
  ];
  final tags = hashtagList(d.hashtags);
  if (points.isEmpty &&
      d.doText.trim().isEmpty &&
      d.dontText.trim().isEmpty &&
      tags.isEmpty) {
    return null;
  }
  return <String, dynamic>{
    'points': points,
    'do': d.doText.trim().isEmpty ? null : d.doText.trim(),
    'dont': d.dontText.trim().isEmpty ? null : d.dontText.trim(),
    'hashtags': tags,
  };
}

Map<String, dynamic> listingPatch(ListingDraft d) => <String, dynamic>{
  'deal_mode': d.join,
  'auto_approve': <String, dynamic>{
    if (d.niches.isNotEmpty) 'niches': d.niches,
    if (d.platforms.isNotEmpty) 'platforms': d.platforms,
    if (d.minFollowers > 0) 'min_followers': d.minFollowers,
  },
  'max_creators': d.maxCreators > 0 ? d.maxCreators : null,
  'destination': d.destination,
  'destination_url': d.destination == 'WEBSITE'
      ? d.destinationUrl.trim()
      : null,
  'brief': briefPayload(d),
};

@immutable
class ListingCreator {
  const ListingCreator({
    required this.name,
    required this.handle,
    required this.status,
    required this.orders,
    required this.delivered,
    required this.earnedPaisa,
  });

  factory ListingCreator.fromJson(Map<String, dynamic> json) {
    final other = json['counterpart'] as Map<String, dynamic>? ?? const {};
    final stats = json['stats'] as Map<String, dynamic>? ?? const {};
    return ListingCreator(
      name: '${other['name'] ?? other['display_name'] ?? ''}',
      handle: '${other['handle'] ?? ''}',
      status: json['status'] as String? ?? '',
      orders: (stats['orders'] as num?)?.toInt() ?? 0,
      delivered: (stats['delivered'] as num?)?.toInt() ?? 0,
      earnedPaisa: (stats['earned_paisa'] as num?)?.toInt() ?? 0,
    );
  }

  final String name;
  final String handle;
  final String status;
  final int orders;
  final int delivered;
  final int earnedPaisa;
}

@immutable
class ListingTotals {
  const ListingTotals({
    required this.clicks,
    required this.orders,
    required this.delivered,
    required this.earnedPaisa,
  });

  factory ListingTotals.fromJson(Map<String, dynamic> json) {
    final t = json['totals'] as Map<String, dynamic>? ?? const {};
    return ListingTotals(
      clicks: (t['clicks_30d'] as num?)?.toInt() ?? 0,
      orders: (t['orders'] as num?)?.toInt() ?? 0,
      delivered: (t['delivered'] as num?)?.toInt() ?? 0,
      earnedPaisa: (t['earned_paisa'] as num?)?.toInt() ?? 0,
    );
  }

  final int clicks;
  final int orders;
  final int delivered;
  final int earnedPaisa;

  /// Clicks that became orders, or null with no clicks (never a made-up 0 %).
  String? get conversion =>
      clicks == 0 ? null : '${(orders * 1000 / clicks).round() / 10}%';
}

@immutable
class SellerListing {
  const SellerListing({
    required this.id,
    required this.slug,
    required this.title,
    required this.status,
    required this.pricePaisa,
    required this.terms,
    required this.dealMode,
  });

  factory SellerListing.fromJson(Map<String, dynamic> json) => SellerListing(
    id: json['id'] as String,
    slug: json['slug'] as String? ?? '',
    title: json['title_en'] as String? ?? '',
    status: json['status'] as String? ?? 'DRAFT',
    pricePaisa: (json['display_price_paisa'] as num?)?.toInt() ?? 0,
    terms: json['terms'] as Map<String, dynamic>?,
    dealMode: json['deal_mode'] as String? ?? 'OPEN',
  );

  final String id;
  final String slug;
  final String title;
  final String status;
  final int pricePaisa;
  final Map<String, dynamic>? terms;
  final String dealMode;

  String get dealPageUrl => 'https://ecomsbd.com/deals/$slug';
}

class ListingsRepository {
  const ListingsRepository(this._api);

  final ApiClient _api;

  /// B1: a new product and its listing in one call (no photos from the phone).
  Future<String> withProduct({
    required String name,
    required int pricePaisa,
    required String category,
    String? description,
  }) async {
    final json = await _api.postForm(
      '/market/listings/with-product',
      fields: <String, dynamic>{
        'data': jsonEncode(<String, dynamic>{
          'name': name,
          'price_paisa': pricePaisa,
          'category': category,
          if (description != null && description.isNotEmpty)
            'description_en': description,
        }),
      },
    );
    return json['id'] as String;
  }

  Future<String> fromProduct(String productId) async {
    final json = await _api.post(
      '/market/listings/from-product',
      body: <String, dynamic>{'product_id': productId},
    );
    return json['id'] as String;
  }

  Future<void> save(String id, ListingDraft d) async {
    await _api.patch('/market/listings/$id', body: listingPatch(d));
    await _api.put('/market/listings/$id/terms', body: termsPayload(d));
  }

  Future<SellerListing> publish(String id) async =>
      SellerListing.fromJson(await _api.post('/market/listings/$id/publish'));

  Future<SellerListing> listing(String id) async =>
      SellerListing.fromJson(await _api.get('/market/listings/$id'));

  Future<List<ListingCreator>> creators(String id) async {
    final json = await _api.get('/market/listings/$id/creators');
    return <ListingCreator>[
      for (final row in (json['items'] as List<dynamic>? ?? const <dynamic>[]))
        ListingCreator.fromJson(row as Map<String, dynamic>),
    ];
  }

  Future<ListingTotals> performance(String id) async => ListingTotals.fromJson(
    await _api.get(
      '/market/listings/$id/performance',
      query: <String, dynamic>{'weeks': 4},
    ),
  );
}

final listingsRepositoryProvider = Provider<ListingsRepository>((ref) {
  return ListingsRepository(ref.watch(apiClientProvider));
});

final sellerListingProvider = FutureProvider.autoDispose
    .family<SellerListing, String>(
      (ref, id) => ref.watch(listingsRepositoryProvider).listing(id),
    );

final listingCreatorsProvider = FutureProvider.autoDispose
    .family<List<ListingCreator>, String>(
      (ref, id) => ref.watch(listingsRepositoryProvider).creators(id),
    );

final listingTotalsProvider = FutureProvider.autoDispose
    .family<ListingTotals, String>(
      (ref, id) => ref.watch(listingsRepositoryProvider).performance(id),
    );
