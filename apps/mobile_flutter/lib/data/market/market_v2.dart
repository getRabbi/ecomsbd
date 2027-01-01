import 'dart:convert';

import 'package:flutter/foundation.dart';

import '../hire/explore.dart';
import 'deals.dart';
import 'discovery.dart';

/// Marketplace V2 on the phone: the shapes of Today, the matches of the day, the sold
/// videos, the budget and compare reads, one creator model for every card, and the pure
/// helpers. The same rules as the web's `lib/market-v2.ts`; the words are `mv.*`.
///
/// No fee, sum or percentage is made here: a price with the fee in it comes from the API
/// (D5), and a value the API leaves out is not shown, nor its label (D1).

typedef Json = Map<String, dynamic>;

/// A string key and what goes into it.
typedef Tr = String Function(String key, [Map<String, Object?>? vars]);

Json jsonMap(Object? value) =>
    value is Json ? value : const <String, dynamic>{};

List<Json> jsonRows(Object? value) => <Json>[
  for (final row in (value as List<dynamic>? ?? const <dynamic>[]))
    if (row is Json) row,
];

List<String> jsonStrings(Object? value) => <String>[
  for (final item in (value as List<dynamic>? ?? const <dynamic>[])) '$item',
];

int? _int(Object? value) => (value as num?)?.toInt();

// ----------------------------------------------------------- one creator model ---

/// The newest review's words on a card, and what a reader may know of who wrote it.
@immutable
class ReviewLine {
  const ReviewLine({
    required this.text,
    required this.month,
    required this.bySeller,
    this.category,
  });

  static ReviewLine? of(Object? value) {
    final json = jsonMap(value);
    final text = json['text'] as String?;
    if (text == null || text.isEmpty) return null;
    final kind = jsonMap(json['author_kind']);
    return ReviewLine(
      text: text,
      month: json['month'] as String? ?? '',
      bySeller: kind['side'] != 'CREATOR',
      category: kind['category'] as String?,
    );
  }

  final String text;

  /// "2026-12".
  final String month;
  final bool bySeller;
  final String? category;
}

/// The channel a card leads with: a checked one first, then the most usual views.
ChannelStat? mainStat(List<ChannelStat> stats) {
  if (stats.isEmpty) return null;
  final sorted = <ChannelStat>[...stats]
    ..sort((a, b) {
      final proven = (b.verified ? 1 : 0) - (a.verified ? 1 : 0);
      if (proven != 0) return proven;
      final views = (b.medianViews ?? -1).compareTo(a.medianViews ?? -1);
      return views != 0
          ? views
          : (b.followers ?? 0).compareTo(a.followers ?? 0);
    });
  return sorted.first;
}

List<ChannelStat> _stats(Object? value) => <ChannelStat>[
  for (final row in jsonRows(value)) ChannelStat.fromJson(row),
];

Map<String, int> _prices(Object? value) => <String, int>{
  for (final entry in jsonMap(value).entries)
    if (entry.value is num) entry.key: (entry.value as num).toInt(),
};

/// What a creator card shows, from whichever read brought the creator.
@immutable
class CreatorModel {
  const CreatorModel({
    required this.handle,
    required this.name,
    this.tenantId,
    this.photo,
    this.level = 1,
    this.niches = const <String>[],
    this.districts = const <String>[],
    this.platform,
    this.followers,
    this.views,
    this.engagementBps,
    this.verified = false,
    this.prices = const <String, int>{},
    this.fromPaisa,
    this.hireOpen = false,
    this.band,
    this.onTimeBps,
    this.rating,
    this.reviews = 0,
    this.review,
  });

  /// A creator as the matching feeds send them.
  factory CreatorModel.fromFeed(Json c) {
    final stat = mainStat(_stats(c['stats']));
    final channels = jsonRows(c['channels'])
      ..sort(
        (a, b) =>
            (_int(b['followers']) ?? 0).compareTo(_int(a['followers']) ?? 0),
      );
    final channel = channels.firstOrNull;
    final reach = _int(channel?['followers']);
    return CreatorModel(
      handle: c['handle'] as String? ?? '',
      tenantId: c['creator_tenant_id'] as String?,
      name: c['name'] as String? ?? '',
      photo: c['avatar_url'] as String?,
      level: _int(c['level']) ?? 1,
      niches: jsonStrings(c['niches']),
      districts: jsonStrings(c['audience_districts']),
      platform: stat?.platform ?? channel?['platform'] as String?,
      followers: stat != null ? stat.followers : (reach == 0 ? null : reach),
      views: stat?.medianViews,
      engagementBps: stat?.engagementBps,
      verified: stat?.verified ?? channel?['verified'] == true,
      prices: _prices(c['prices']),
      fromPaisa: _int(c['rate_from_paisa']),
      hireOpen: c['hire_open'] == true,
      band: c['delivered_band'] as String?,
      onTimeBps: _int(c['on_time_bps']),
      rating: c['rating_avg'] as String?,
      reviews: _int(c['reviews']) ?? 0,
      review: ReviewLine.of(c['review']),
    );
  }

  /// A creator as the search, the budget, compare and the shortlists send them.
  factory CreatorModel.fromExplore(Json c) {
    final stat = mainStat(_stats(c['stats']));
    return CreatorModel(
      handle: c['handle'] as String? ?? '',
      name: c['display_name'] as String? ?? '',
      photo: jsonStrings(c['avatar_urls']).firstOrNull,
      level: _int(c['level']) ?? 1,
      niches: jsonStrings(c['niches']),
      districts: jsonStrings(c['districts']),
      platform: stat?.platform,
      followers: stat?.followers,
      views: stat?.medianViews,
      engagementBps: stat?.engagementBps,
      verified: stat?.verified ?? false,
      prices: _prices(c['prices']),
      fromPaisa: _int(c['rate_from_paisa']),
      hireOpen: c['hire_open'] == true,
      band: c['delivered_band'] as String?,
      onTimeBps: _int(c['on_time_bps']),
      rating: c['rating_avg'] as String?,
      reviews: _int(c['reviews']) ?? 0,
      review: ReviewLine.of(c['review']),
    );
  }

  /// Who is behind a Today card; the card itself says the rest.
  factory CreatorModel.fromFace(Face face) => CreatorModel(
    handle: face.handle ?? '',
    tenantId: face.id,
    name: face.name,
    photo: face.imageUrl,
    niches: <String>[?face.category],
    hireOpen: face.hireOpen,
  );

  /// `GET /network/creators/{handle}`.
  factory CreatorModel.fromPage(Json page) {
    final channel = jsonMap(page['profile'] ?? page['channel']);
    final prices = <String, int>{};
    for (final pack in packagesOf(channel)) {
      if (pack.terms['model'] != 'FLAT') continue;
      final paisa = _int(pack.terms['price_paisa']) ?? 0;
      final now = prices[pack.format];
      prices[pack.format] = now == null || paisa < now ? paisa : now;
    }
    final stats = _stats(channel['stats']);
    final stat = mainStat(stats);
    return CreatorModel(
      handle: page['handle'] as String? ?? '',
      name: page['display_name'] as String? ?? '',
      photo: jsonStrings(page['avatar_urls']).firstOrNull,
      level: _int(page['level']) ?? 1,
      niches: jsonStrings(page['niches']),
      districts: jsonStrings(jsonMap(channel['about'])['districts']),
      platform: stat?.platform,
      followers: stat?.followers,
      views: stat?.medianViews,
      engagementBps: stat?.engagementBps,
      verified: stats.any((s) => s.verified),
      prices: prices,
      fromPaisa: _int(channel['rate_from_paisa']),
      // An older API sends the channel only when this creator takes hires.
      hireOpen: page['hire_open'] as bool? ?? page['channel'] != null,
      band: page['delivered_band'] as String?,
      onTimeBps: _int(jsonMap(channel['hire_record'])['on_time_bps']),
      rating: page['rating_avg'] as String?,
      reviews: _int(page['reviews']) ?? 0,
    );
  }

  final String handle;

  /// Only the matching feeds send it; their actions need it.
  final String? tenantId;
  final String name;
  final String? photo;
  final int level;
  final List<String> niches;
  final List<String> districts;
  final String? platform;
  final int? followers;
  final int? views;
  final int? engagementBps;
  final bool verified;

  /// The lowest price of each format, in paisa.
  final Map<String, int> prices;
  final int? fromPaisa;
  final bool hireOpen;
  final String? band;
  final int? onTimeBps;
  final String? rating;
  final int reviews;
  final ReviewLine? review;

  String get firstName => firstNameOf(name);
}

String firstNameOf(String name) {
  final first = name.trim().split(RegExp(r'\s+')).first;
  return first.isEmpty ? name : first;
}

// ------------------------------------------------------------------ platforms ---

/// The reads say `facebook_page`, `FACEBOOK_PAGE` or `FACEBOOK`: one platform.
String platformKey(String? code) {
  final name = (code ?? '').toLowerCase();
  for (final key in const <String>[
    'facebook',
    'youtube',
    'tiktok',
    'instagram',
  ]) {
    if (name.startsWith(key)) return key;
  }
  return 'other';
}

/// Platform names stay in English letters in both languages (D12); unknown: empty.
String platformLabel(String? code) => switch (platformKey(code)) {
  'facebook' => 'Facebook',
  'youtube' => 'YouTube',
  'tiktok' => 'TikTok',
  'instagram' => 'Instagram',
  _ => '',
};

// -------------------------------------------------------------------- numbers ---

/// Bangla digits in Bangla, as written in English.
String inDigits(Object? value, {required bool bangla}) => bangla
    ? '${value ?? ''}'.replaceAllMapped(
        RegExp('[0-9]'),
        (m) => '০১২৩৪৫৬৭৮৯'[int.parse(m[0]!)],
      )
    : '${value ?? ''}';

String _trim(double n, int digits) =>
    n.toStringAsFixed(digits).replaceFirst(RegExp(r'\.?0+$'), '');

/// 128,400 → "128.4K" · "১.২৮ লাখ"; 42,600 → "42.6K" · "৪২.৬ হাজার".
String shortCount(int n, {required bool bangla}) {
  if (bangla) {
    final text = n >= 10000000
        ? '${_trim(n / 1e7, 2)} কোটি'
        : n >= 100000
        ? '${_trim(n / 1e5, 2)} লাখ'
        : n >= 1000
        ? '${_trim(n / 1e3, 1)} হাজার'
        : '$n';
    return inDigits(text, bangla: true);
  }
  // 999,950 and up would round to "1000K".
  if (n >= 999950) return '${_trim(n / 1e6, 1)}M';
  if (n >= 1000) return '${_trim(n / 1e3, 1)}K';
  return '$n';
}

/// 680 → "6.8%", 9600 → "96%".
String percentText(int bps, {required bool bangla}) =>
    '${inDigits(_whole(bps / 100), bangla: bangla)}%';

String _whole(double n) =>
    n == n.roundToDouble() ? '${n.round()}' : n.toStringAsFixed(1);

// --------------------------------------------------------------------- prices ---

/// The formats of the tiles, in the design's order.
const List<String> tileFormats = <String>[
  'SHORT_VIDEO',
  'DEDICATED_VIDEO',
  'STORY_SET',
  'LIVE_SELLING',
];
const String commissionOnly = 'COMMISSION_ONLY';

/// What the price box of a card says; no [paisa]: this creator does not offer it.
typedef ShownPrice = ({String? format, int? paisa});

/// A format was picked: its price, or that it is not offered. Else the Reel price, else
/// the cheapest one. No price at all: no box.
ShownPrice? shownPrice(CreatorModel c, {String? format}) {
  final offered = c.prices.entries.toList()
    ..sort((a, b) => a.value.compareTo(b.value));
  if (format != null) {
    final paisa = c.prices[format];
    if (paisa != null) return (format: format, paisa: paisa);
    return offered.isNotEmpty || c.fromPaisa != null
        ? (format: format, paisa: null)
        : null;
  }
  final reel = c.prices['SHORT_VIDEO'];
  if (reel != null) return (format: 'SHORT_VIDEO', paisa: reel);
  if (offered.isNotEmpty) {
    return (format: offered.first.key, paisa: offered.first.value);
  }
  return c.fromPaisa == null ? null : (format: null, paisa: c.fromPaisa);
}

/// One package of a rate card, as the API sends it.
@immutable
class RatePackage {
  const RatePackage(this.json);

  final Json json;

  String get id => json['id'] as String? ?? '';
  String? get title {
    final text = (json['title'] as String?)?.trim();
    return text == null || text.isEmpty ? null : text;
  }

  String get format => json['format'] as String? ?? '';
  String? get platform => json['platform'] as String?;
  int get deliveryDays => _int(json['delivery_days']) ?? 0;
  int get revisions => _int(json['revisions']) ?? 0;
  Json get terms => jsonMap(json['terms']);
  int get rushPaisa => _int(jsonMap(json['extras'])['rush_paisa']) ?? 0;
  int? get rushDays => _int(jsonMap(json['extras'])['rush_days']);
}

List<RatePackage> packagesOf(Json channel) => <RatePackage>[
  for (final row in jsonRows(jsonMap(channel['rate_card'])['packages']))
    RatePackage(row),
];

enum PriceBasis { total, views, clicks, delivery }

/// One package's price in one shape, for all pricing models.
@immutable
class PackagePrice {
  const PackagePrice({
    required this.basis,
    required this.paisa,
    this.fundingPaisa = 0,
    this.capPaisa,
    this.plusCommission = false,
  });

  /// As `funding_paisa` in the API.
  factory PackagePrice.of(Json terms, {bool plusCommission = false}) {
    int paisa(String key) => _int(terms[key]) ?? 0;
    switch (terms['model']) {
      case 'FLAT':
        return PackagePrice(
          basis: PriceBasis.total,
          paisa: paisa('price_paisa'),
          fundingPaisa: paisa('price_paisa'),
          plusCommission: plusCommission,
        );
      case 'CPM' || 'FLAT_PLUS_CPM':
        return PackagePrice(
          basis: PriceBasis.views,
          paisa: paisa('rate_per_1000_paisa'),
          fundingPaisa: paisa('cap_paisa'),
          capPaisa: paisa('cap_paisa'),
          plusCommission: plusCommission,
        );
      case 'CPC':
        return PackagePrice(
          basis: PriceBasis.clicks,
          paisa: paisa('rate_per_click_paisa'),
          fundingPaisa: paisa('cap_paisa'),
          capPaisa: paisa('cap_paisa'),
          plusCommission: plusCommission,
        );
      case 'HYBRID':
        return PackagePrice.of(jsonMap(terms['base']), plusCommission: true);
      default:
        return const PackagePrice(
          basis: PriceBasis.delivery,
          paisa: null,
          plusCommission: true,
        );
    }
  }

  final PriceBasis basis;

  /// The big number of the row; `null`: a commission has no price of its own.
  final int? paisa;

  /// What the shop pays the creator at the most, before the fee; 0: nothing up front.
  final int fundingPaisa;

  /// The most a package paid by views or clicks can cost, before the fee.
  final int? capPaisa;
  final bool plusCommission;
}

/// `GET /creators/price-range?format=`.
@immutable
class PriceRange {
  const PriceRange({required this.known, this.lowPaisa, this.highPaisa});

  factory PriceRange.fromJson(Json json) => PriceRange(
    known: json['status'] == 'OK',
    lowPaisa: _int(json['low_paisa']),
    highPaisa: _int(json['high_paisa']),
  );

  final bool known;
  final int? lowPaisa;
  final int? highPaisa;

  bool get usable => known && lowPaisa != null && highPaisa != null;
}

/// Where the price sits in the usual range, 0–100, and what to call it.
({int at, String word})? fairMark(int paisa, PriceRange? range) {
  if (range == null || !range.usable) return null;
  final low = range.lowPaisa!;
  final high = range.highPaisa!;
  if (high <= low) return null;
  final at = ((paisa - low) / (high - low) * 100).round();
  return (
    at: at.clamp(0, 100),
    word: at < 34
        ? 'mv.fair.low'
        : at > 100
        ? 'mv.fair.high'
        : 'mv.fair.ok',
  );
}

/// The price a shop pays, from `GET /promotions/quote` or `POST /hires/quote` (D5).
@immutable
class FeeQuote {
  const FeeQuote({
    required this.creatorPaisa,
    required this.feeGrossPaisa,
    required this.discountPaisa,
    required this.totalPaisa,
    required this.feeBps,
    this.offerEn,
    this.offerBn,
    this.protection,
    this.problem,
  });

  factory FeeQuote.deal(Json q) => FeeQuote(
    creatorPaisa: _int(q['creator_paisa']) ?? 0,
    feeGrossPaisa: _int(q['fee_gross_paisa']) ?? 0,
    discountPaisa: _int(q['discount_paisa']) ?? 0,
    totalPaisa: _int(q['seller_total_paisa']) ?? 0,
    feeBps: _int(q['seller_fee_bps']) ?? 0,
    offerEn: jsonMap(q['promotion'])['name_en'] as String?,
    offerBn: jsonMap(q['promotion'])['name_bn'] as String?,
  );

  factory FeeQuote.hire(Json q) => FeeQuote(
    creatorPaisa: _int(q['funding_paisa']) ?? 0,
    feeGrossPaisa: _int(q['fee_gross_paisa']) ?? 0,
    discountPaisa: _int(q['discount_paisa']) ?? 0,
    totalPaisa: _int(q['total_paisa']) ?? 0,
    feeBps: _int(q['fee_bps']) ?? 0,
    offerEn: jsonMap(q['promotion'])['name_en'] as String?,
    offerBn: jsonMap(q['promotion'])['name_bn'] as String?,
    protection: q['protection'] as String?,
    problem: q['problem'] as String?,
  );

  final int creatorPaisa;
  final int feeGrossPaisa;
  final int discountPaisa;
  final int totalPaisa;
  final int feeBps;
  final String? offerEn;
  final String? offerBn;

  /// How the money is protected, and why a hire cannot be made; hires only.
  final String? protection;
  final String? problem;
}

/// D10: 1,500–50,000 taka, in steps of 500; opens at 8,000.
const int budgetMin = 1500;
const int budgetMax = 50000;
const int budgetStep = 500;
const int budgetStart = 8000;

/// "Book with a small part, see the video, then pay the rest." Off until the payment
/// partner really splits a payment (D4), as on the web.
const bool paymentStepsOpen = false;

// ---------------------------------------------------------------- Today's cards ---

@immutable
class Face {
  const Face({
    required this.id,
    required this.name,
    required this.seller,
    this.handle,
    this.imageUrl,
    this.category,
    this.hireOpen = false,
  });

  factory Face.fromJson(Json json) => Face(
    id: json['id'] as String? ?? '',
    name: json['name'] as String? ?? '',
    seller: json['side'] == 'SELLER',
    handle: json['handle'] as String?,
    imageUrl: json['image_url'] as String?,
    category: json['category'] as String?,
    hireOpen: json['hire_open'] == true,
  );

  final String id;
  final String name;
  final bool seller;
  final String? handle;
  final String? imageUrl;
  final String? category;
  final bool hireOpen;
}

/// What a card carries: a creator's package or a shop's listing.
@immutable
class TodayAttachment {
  const TodayAttachment(this.json);

  final Json json;

  bool get isListing => json['type'] == 'LISTING';
  String get id => json['id'] as String? ?? '';
  String get slug => json['slug'] as String? ?? '';
  int? get perDeliveredPaisa => _int(json['per_delivered_paisa']);
  RatePackage get package => RatePackage(json);
  String title({required bool bangla}) => listingTitle(json, bangla: bangla);
}

String listingTitle(Json listing, {required bool bangla}) {
  final bn = listing['title_bn'] as String?;
  return bangla && bn != null && bn.isNotEmpty
      ? bn
      : listing['title_en'] as String? ?? '';
}

@immutable
class TodayCard {
  const TodayCard({
    required this.id,
    required this.auto,
    required this.kind,
    required this.by,
    required this.at,
    this.line,
    this.text,
    this.params = const <String, dynamic>{},
    this.imageUrl,
    this.attachment,
    this.mine = false,
    this.state,
  });

  factory TodayCard.fromJson(Json json) => TodayCard(
    id: json['id'] as String? ?? '',
    auto: json['source'] == 'AUTO',
    kind: json['kind'] as String? ?? '',
    by: Face.fromJson(jsonMap(json['by'])),
    at: DateTime.tryParse('${json['at']}') ?? DateTime.now(),
    line: json['line'] as String?,
    text: json['text'] as String?,
    params: jsonMap(json['params']),
    imageUrl: json['image_url'] as String?,
    attachment: json['attachment'] is Json
        ? TodayAttachment(json['attachment'] as Json)
        : null,
    mine: json['mine'] == true,
    state: json['state'] as String?,
  );

  final String id;

  /// Made by ecomsbd from real events: it carries no words, the app writes them.
  final bool auto;
  final String kind;
  final Face by;
  final DateTime at;
  final String? line;
  final String? text;
  final Json params;
  final String? imageUrl;
  final TodayAttachment? attachment;
  final bool mine;

  /// Own cards only: LIVE, HELD, REMOVED or ENDED.
  final String? state;

  bool get held => state == 'HELD';
  bool get removed => state == 'REMOVED';
}

/// Below this many cards the rail shows only the add tile and own cards.
const int railMin = 2;
const int todayLineMax = 60;
const int todayTextMax = 140;

/// Own cards first; fewer than two say nothing about today.
List<TodayCard> railCards(List<TodayCard> cards) => <TodayCard>[
  ...cards.where((card) => card.mine),
  if (cards.length >= railMin) ...cards.where((card) => !card.mine),
];

/// The words of a card: a person's own, or for an automatic card the app's (D8).
({String line, String text}) cardWords(
  TodayCard card,
  Tr t, {
  required bool bangla,
}) {
  final own = (line: card.line ?? '', text: card.text ?? '');
  if (!card.auto) return own;
  switch (card.kind) {
    case 'SOLD':
      final platform = platformLabel(card.params['platform'] as String?);
      final days = _int(card.params['days']) ?? 7;
      return (
        line: t('mv.auto.SOLD', <String, Object?>{
          'band': inDigits(card.params['band'], bangla: bangla),
        }),
        text: platform.isEmpty
            ? t('mv.auto.SOLD.any', <String, Object?>{'days': days})
            : t('mv.auto.SOLD.text', <String, Object?>{
                'platform': platform,
                'days': days,
              }),
      );
    case 'AVAILABLE' || 'NEW_CREATOR' || 'NEW_LISTING':
      return (
        line: t('mv.auto.${card.kind}'),
        text: t('mv.auto.${card.kind}.text'),
      );
    default:
      return own;
  }
}

String agoText(DateTime at, Tr t, {DateTime? now}) {
  final minutes = (now ?? DateTime.now()).difference(at).inMinutes;
  if (minutes < 2) return t('mv.ago.now');
  if (minutes < 60) {
    return t('mv.ago.minutes', <String, Object?>{'n': minutes});
  }
  final hours = minutes ~/ 60;
  return hours < 24
      ? t('mv.ago.hours', <String, Object?>{'n': hours})
      : t('mv.ago.days', <String, Object?>{'n': hours ~/ 24});
}

const Duration _seenKept = Duration(days: 14);

/// The key of the cards this phone opened, kept on this phone only.
const String todaySeenKey = 'mv:today-seen';

/// `{id: forget it at}` in milliseconds; what is over 14 days old is gone.
Map<String, int> readSeen(String? raw, {DateTime? now}) {
  final at = (now ?? DateTime.now()).millisecondsSinceEpoch;
  try {
    return <String, int>{
      for (final entry in jsonMap(jsonDecode(raw ?? '{}')).entries)
        if (entry.value is num && (entry.value as num) > at)
          entry.key: (entry.value as num).toInt(),
    };
  } on FormatException {
    return <String, int>{};
  }
}

String markSeen(String? raw, String id, {DateTime? now}) {
  final at = now ?? DateTime.now();
  return jsonEncode(<String, int>{
    ...readSeen(raw, now: at),
    id: at.add(_seenKept).millisecondsSinceEpoch,
  });
}

/// `GET /market/today`, for either side.
@immutable
class TodayAnswer {
  const TodayAnswer(this.json);

  final Json json;

  bool get enabled => json['enabled'] == true;
  bool get canPost => json['can_post'] == true;
  List<String> get kinds => jsonStrings(json['kinds']);
  int get maxLive => _int(json['max_live']) ?? 3;
  List<TodayCard> get cards => <TodayCard>[
    for (final row in jsonRows(json['cards'])) TodayCard.fromJson(row),
  ];
  DayMatches? get matches =>
      json['matches'] is Json ? DayMatches(json['matches'] as Json) : null;
  List<SoldVideo> get sold => <SoldVideo>[
    for (final row in jsonRows(json['sold'])) SoldVideo.fromJson(row),
  ];
}

// -------------------------------------------------------------------- matches ---

/// The picks of the day (D9): creators for a shop, deals for a creator.
@immutable
class DayMatches {
  const DayMatches(this.json);

  final Json json;

  DateTime? get nextAt => DateTime.tryParse('${json['next_at']}');
  String get surface => json['event_surface'] as String? ?? 'other';
  List<CreatorMatch> get creators => <CreatorMatch>[
    for (final row in jsonRows(json['items']))
      if (row['creator'] is Json) CreatorMatch(row),
  ];
  List<DealMatch> get deals => <DealMatch>[
    for (final row in jsonRows(json['items']))
      if (row['deal'] is Json) DealMatch(row),
  ];
}

@immutable
class CreatorMatch {
  const CreatorMatch(this.json);

  final Json json;

  CreatorModel get creator => CreatorModel.fromFeed(jsonMap(json['creator']));
  String? get listingId => json['invite_listing_id'] as String?;
  String get listingTitle =>
      jsonMap(json['params'])['listing_title'] as String? ?? '';
  List<Json> get why => jsonRows(json['why']);
  String get requestId => json['request_id'] as String? ?? '';
  bool get passed => json['passed'] == true;
  bool get saved => json['saved'] == true;
  bool get invited => json['invited'] == true;
}

/// The shop behind a deal; none: its profile is not open to creators.
@immutable
class DealShop {
  const DealShop(this.json);

  static DealShop? of(Object? value) =>
      value is Json && value['id'] != null ? DealShop(value) : null;

  final Json json;

  String get id => json['id'] as String;
  String? get city => json['city'] as String?;
  String? get category => json['category'] as String?;
  String? get rating => json['rating_avg'] as String?;
  int get reviews => _int(json['reviews']) ?? 0;
}

/// A deal as every list of the creator side sends it.
@immutable
class DealCard {
  const DealCard(this.json);

  final Json json;

  String get id => json['id'] as String? ?? '';
  String get category => json['category'] as String? ?? '';
  String get shopName => json['seller_name'] as String? ?? '';
  String? get imageUrl =>
      jsonStrings(json['image_urls']).firstOrNull ??
      json['image_url'] as String?;
  bool get paysOnTime => jsonStrings(json['badges']).contains('PAYS_ON_TIME');
  bool get openToTake => (json['deal_mode'] as String? ?? 'OPEN') == 'OPEN';
  int get perDeliveredPaisa => _int(json['per_delivered_paisa']) ?? 0;
  String title({required bool bangla}) => listingTitle(json, bangla: bangla);

  /// What the deal page opens with; it reads the rest itself.
  FeedDeal get feedDeal => FeedDeal.fromJson(json);
}

@immutable
class DealMatch {
  const DealMatch(this.json);

  final Json json;

  DealCard get deal => DealCard(jsonMap(json['deal']));
  DealShop? get shop => DealShop.of(json['shop']);
  List<ReasonChip> get reasons => <ReasonChip>[
    for (final row in jsonRows(json['reason_chips'])) ReasonChip.fromJson(row),
  ];
  String get requestId => json['request_id'] as String? ?? '';
  bool get passed => json['passed'] == true;
  bool get saved => json['saved'] == true;
  bool get taken => json['taken'] == true;
}

@immutable
class SoldVideo {
  const SoldVideo({
    required this.by,
    required this.platform,
    required this.band,
    required this.days,
  });

  factory SoldVideo.fromJson(Json json) => SoldVideo(
    by: Face.fromJson(jsonMap(json['creator'])),
    platform: json['platform'] as String?,
    band: '${json['band'] ?? ''}',
    days: _int(json['days']) ?? 7,
  );

  final Face by;
  final String? platform;
  final String band;
  final int days;
}

/// The match percentage of a card, when the matching gave one.
int? matchPercent(List<Json> why) {
  for (final reason in why) {
    if (reason['code'] != 'MATCH') continue;
    final pct = jsonMap(reason['params'])['pct'];
    return pct is num && pct > 0 ? pct.round() : null;
  }
  return null;
}

/// The clock and the calendar in Dhaka (UTC+6, no summer time).
DateTime inDhaka(DateTime at) => at.toUtc().add(const Duration(hours: 6));

bool _sameDay(DateTime a, DateTime b) =>
    a.year == b.year && a.month == b.month && a.day == b.day;

/// "9 AM" · "সকাল ৯টা" of the next set, in Dhaka.
String nextTime(DateTime at, {required bool bangla}) {
  final time = inDhaka(at);
  final twelve = time.hour % 12 == 0 ? 12 : time.hour % 12;
  final tail = time.minute == 0
      ? ''
      : ':${time.minute.toString().padLeft(2, '0')}';
  if (!bangla) return '$twelve$tail ${time.hour < 12 ? 'AM' : 'PM'}';
  final part = switch (time.hour) {
    < 4 => 'রাত',
    < 12 => 'সকাল',
    < 16 => 'দুপুর',
    < 18 => 'বিকাল',
    _ => 'রাত',
  };
  return inDigits(
    '$part $twelve$tail${tail.isEmpty ? 'টা' : ''}',
    bangla: true,
  );
}

/// Whether the next set still comes today, in Dhaka.
bool nextIsToday(DateTime at, {DateTime? now}) =>
    _sameDay(inDhaka(at), inDhaka(now ?? DateTime.now()));

/// Up to six niches of the creators on the page, most common first: the chips never lead
/// to an empty list.
List<String> nichesOf(Iterable<CreatorModel> creators, {int limit = 6}) {
  final seen = <String, int>{};
  for (final creator in creators) {
    for (final niche in creator.niches) {
      seen[niche] = (seen[niche] ?? 0) + 1;
    }
  }
  final first = seen.keys.toList();
  // `sort` keeps no order between equals: the one seen first goes first.
  return (<String>[...first]..sort((a, b) {
        final most = seen[b]!.compareTo(seen[a]!);
        return most != 0 ? most : first.indexOf(a).compareTo(first.indexOf(b));
      }))
      .take(limit)
      .toList();
}

// -------------------------------------------------------------------- compare ---

enum CompareKey {
  price,
  followers,
  views,
  cpm,
  delivered,
  onTime,
  rating,
  engagement,
}

typedef CompareRow = ({CompareKey key, List<num?> values, List<bool> best});

/// "100+" → 100, only to put the bands in order.
int? bandFloor(String? band) {
  final digits = RegExp(r'^\d+').firstMatch(band ?? '')?[0];
  final floor = digits == null ? 0 : int.parse(digits);
  return floor == 0 ? null : floor;
}

/// One creator of `GET /creators/compare`.
@immutable
class CompareCard {
  const CompareCard(this.json);

  final Json json;

  CreatorModel get creator => CreatorModel.fromExplore(json);
  Json get deals => jsonMap(json['deals']);

  /// The package of a format they make but price by views, clicks or delivery, so there is
  /// no total; `null`: there is one, or they do not offer the format.
  PackagePrice? rateOf(String format) {
    if (deals.containsKey(format)) return null;
    for (final row in jsonRows(json['packages'])) {
      final pack = RatePackage(row);
      if (pack.format == format) return PackagePrice.of(pack.terms);
    }
    return null;
  }

  num? value(CompareKey key, String? format) {
    final deal = jsonMap(deals[format]);
    final c = creator;
    return switch (key) {
      CompareKey.price => _int(deal['total_paisa']),
      CompareKey.followers => c.followers,
      CompareKey.views => _int(json['median_views']) ?? c.views,
      CompareKey.cpm => _int(deal['per_1000_views_paisa']),
      CompareKey.delivered => bandFloor(c.band),
      CompareKey.onTime => c.onTimeBps,
      CompareKey.rating =>
        c.reviews > 0 && c.rating != null ? double.tryParse(c.rating!) : null,
      CompareKey.engagement => c.engagementBps,
    };
  }
}

/// The rows of the comparison. A row nobody has a value for is left out, but never the
/// price: that nobody makes this format is the answer (QA-09). A value all share is no
/// "best", and neither is the only one there is.
List<CompareRow> compareRows(List<CompareCard> cards, String? format) =>
    <CompareRow>[
      for (final key in CompareKey.values) ?_compareRow(cards, format, key),
    ];

CompareRow? _compareRow(
  List<CompareCard> cards,
  String? format,
  CompareKey key,
) {
  final values = <num?>[for (final card in cards) card.value(key, format)];
  final known = values.nonNulls.toList();
  if (known.isEmpty) {
    if (key != CompareKey.price) return null;
    return (
      key: key,
      values: values,
      best: <bool>[for (final _ in values) false],
    );
  }
  final low = key == CompareKey.price || key == CompareKey.cpm;
  final top = known.reduce((a, b) => (low ? a < b : a > b) ? a : b);
  final differ = known.toSet().length > 1;
  return (
    key: key,
    values: values,
    best: <bool>[for (final value in values) differ && value == top],
  );
}

/// The formats a comparison can be about: the usual four, then what else they offer.
List<String> compareFormats(List<CompareCard> cards, String? picked) =>
    <String>{
      ...tileFormats,
      for (final card in cards) ...<String>[
        ...card.deals.keys,
        for (final row in jsonRows(card.json['packages']))
          RatePackage(row).format,
      ],
      ?picked,
    }.toList();

/// The format a comparison is about: the picked one, else one all of them price, else the
/// first priced.
String? compareFormat(List<CompareCard> cards, String? picked) {
  if (picked != null) return picked;
  if (cards.isEmpty) return null;
  final shared = cards.first.deals.keys
      .where((format) => cards.every((card) => card.deals.containsKey(format)))
      .toList();
  if (shared.contains('SHORT_VIDEO')) return 'SHORT_VIDEO';
  return shared.firstOrNull ??
      cards.expand((card) => card.deals.keys).firstOrNull;
}

// ------------------------------------------------------- creator and shop pages ---

/// The word under a channel: who checked its numbers, and when (D2).
String sourceKey(ChannelStat stat) {
  if (stat.source == 'SUPPORT') return 'mv.p.src.support';
  if (!stat.verified) return 'mv.p.src.told';
  return stat.readAt == null ? 'mv.p.src.checkedPlain' : 'mv.p.src.checked';
}

List<ChannelStat> channelStats(Json channel) => _stats(channel['stats']);

/// `GET /network/brands/{id}`, and `GET /network/my-shop` for the shop itself.
@immutable
class ShopPage {
  const ShopPage(this.json);

  final Json json;

  String get id => json['id'] as String? ?? '';
  String get name => json['name'] as String? ?? '';
  String? get category =>
      json['shop_category'] as String? ?? json['category'] as String?;
  String? get city => json['city'] as String?;
  String? get since => json['since'] as String?;
  String? get logoUrl => json['logo_url'] as String?;
  String? get coverUrl => json['cover_url'] as String?;
  String? get facebook => json['facebook_page'] as String?;
  String? get website => json['website'] as String?;
  String? get rating => json['rating_avg'] as String?;
  int get reviews => _int(json['reviews']) ?? 0;
  bool get paysOnTime => json['pays_on_time'] == true;
  String? get deliveredBand => json['delivered_band'] as String?;
  bool get following => json['following'] == true;
  List<String> get badges => jsonStrings(json['badges']);

  /// The last statements, oldest first: paid in time or not. Empty under five (D6).
  List<bool> get paymentStrip => <bool>[
    for (final paid in (json['payment_strip'] as List<dynamic>? ?? const []))
      paid == true,
  ];
  List<DealCard> get deals => <DealCard>[
    for (final row in jsonRows(json['deals'])) DealCard(row),
  ];
  List<Json> get campaigns => jsonRows(json['campaigns']);
  String? about({required bool bangla}) {
    final bn = json['about_bn'] as String?;
    final en = json['about_en'] as String?;
    final text = bangla ? (bn ?? en) : (en ?? bn);
    return text == null || text.trim().isEmpty ? null : text;
  }

  /// The deal that pays most per delivered parcel.
  DealCard? get bestDeal {
    DealCard? best;
    for (final deal in deals) {
      if (best == null || deal.perDeliveredPaisa > best.perDeliveredPaisa) {
        best = deal;
      }
    }
    return best;
  }
}

// ------------------------------------------------------------ the two Homes ---

/// `sh.morning` … by the hour in Dhaka.
String greetingKey(DateTime at) => switch (inDhaka(at).hour) {
  < 12 => 'sh.morning',
  < 17 => 'sh.afternoon',
  _ => 'sh.evening',
};

/// A job that waits on a Home: its key, how many, and the first is the one to do first.
typedef OpenJob = ({String key, int count});

/// The seller's open jobs, in the order to do them.
List<OpenJob> sellerNeeds(
  Json counts, {
  int statementsDue = 0,
  int toReview = 0,
}) => <OpenJob>[
  (key: 'check', count: _int(counts['to_check']) ?? 0),
  (key: 'ship', count: _int(counts['to_ship']) ?? 0),
  (key: 'requests', count: _int(counts['requests']) ?? 0),
  (key: 'statement', count: statementsDue),
  (key: 'messages', count: _int(counts['unread']) ?? 0),
  (key: 'reviews', count: toReview),
].where((job) => job.count > 0).toList();

/// "Waiting for you": what a shop waits for first, then money, then the rest.
List<OpenJob> creatorJobs(Json counts, {int toReview = 0}) => <OpenJob>[
  (key: 'draft', count: _int(counts['drafts']) ?? 0),
  (key: 'offer', count: _int(counts['offers']) ?? 0),
  (key: 'message', count: _int(counts['unread']) ?? 0),
  (key: 'statement', count: _int(counts['statements']) ?? 0),
  (key: 'milestone', count: _int(counts['milestones']) ?? 0),
  (key: 'invite', count: _int(counts['invites']) ?? 0),
  (key: 'review', count: toReview),
].where((job) => job.count > 0).toList();

/// When a draft is due, by the calendar in Dhaka: late, today, tomorrow, on or open.
String draftDue(DateTime? due, DateTime now) {
  if (due == null) return 'open';
  if (due.isBefore(now)) return 'late';
  if (_sameDay(inDhaka(due), inDhaka(now))) return 'today';
  return _sameDay(inDhaka(due), inDhaka(now.add(const Duration(days: 1))))
      ? 'tomorrow'
      : 'on';
}

/// Bar heights, 0–1 of the tallest; an empty period draws flat bars.
List<double> barHeights(List<int> orders) {
  final top = orders.fold<int>(0, (a, b) => a > b ? a : b);
  return <double>[for (final n in orders) top == 0 ? 0 : n / top];
}

enum MoneyStep { way, hold, due, paid }

/// Where a creator's money stands: orders and hires at each step.
@immutable
class PipelineStep {
  const PipelineStep(
    this.step, {
    required this.paisa,
    required this.count,
    this.hires = 0,
    this.safeInDays,
    this.held = false,
  });

  final MoneyStep step;
  final int paisa;
  final int count;
  final int hires;

  /// On hold: days until the next amount is safe from returns.
  final int? safeInDays;

  /// A sum of the creator's balance (escrow), not of single orders.
  final bool held;

  bool get hasMoney => held ? paisa > 0 : count + hires > 0;
}

List<PipelineStep> moneyPipeline(EarningsSummary earnings, DateTime now) {
  int paisa(List<String> keys) =>
      keys.fold(0, (sum, key) => sum + earnings.bucket(key).amountPaisa);
  int count(List<String> keys) =>
      keys.fold(0, (sum, key) => sum + earnings.bucket(key).count);
  final next = <DateTime>[
    for (final (at, _) in earnings.nextReleases)
      if (at.isAfter(now)) at,
  ]..sort();
  return <PipelineStep>[
    PipelineStep(
      MoneyStep.way,
      paisa: paisa(<String>['tracked', 'pending']),
      count: count(<String>['tracked', 'pending']),
    ),
    PipelineStep(
      MoneyStep.hold,
      paisa: paisa(<String>['on_hold']),
      count: count(<String>['on_hold']),
      safeInDays: next.isEmpty
          ? null
          : (next.first.difference(now).inMinutes / (24 * 60)).ceil().clamp(
              1,
              1 << 30,
            ),
    ),
    PipelineStep(
      MoneyStep.due,
      paisa: paisa(<String>['due', 'available']),
      count: count(<String>['due', 'available']),
    ),
    PipelineStep(
      MoneyStep.paid,
      paisa: paisa(<String>['paid']) + earnings.hiresPaid.amountPaisa,
      count: count(<String>['paid']),
      hires: earnings.hiresPaid.count,
    ),
  ];
}

/// Home's steps. With escrow the last two are the balance: what can be withdrawn and what
/// was, the same sums as on the Earnings page.
List<PipelineStep> homeSteps(EarningsSummary earnings, DateTime now) {
  final steps = moneyPipeline(earnings, now);
  final held = earnings.held;
  if (held == null) return steps;
  return <PipelineStep>[
    for (final step in steps)
      switch (step.step) {
        MoneyStep.due => PipelineStep(
          MoneyStep.due,
          paisa: held.available,
          count: 0,
          held: true,
        ),
        MoneyStep.paid => PipelineStep(
          MoneyStep.paid,
          paisa: held.withdrawn,
          count: 0,
          held: true,
        ),
        _ => step,
      },
  ];
}

/// The step to lead with: the money nearest to the creator; `null` while there is none.
PipelineStep? currentStep(List<PipelineStep> steps) {
  for (final wanted in const <MoneyStep>[
    MoneyStep.due,
    MoneyStep.hold,
    MoneyStep.way,
    MoneyStep.paid,
  ]) {
    for (final step in steps) {
      if (step.step == wanted && step.hasMoney) return step;
    }
  }
  return null;
}
