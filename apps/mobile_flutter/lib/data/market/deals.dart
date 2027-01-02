import 'package:dio/dio.dart' show MultipartFile;
import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../core/api/api_client.dart';
import '../../core/money.dart';

/// V5 Phase M2 on the phone: contracts, applications, invites, deal chat and
/// the interim feed (mirrors `backend/app/api/v1/market_deals.py`).
///
/// Both personas read the same shapes; the API returns the other side as
/// `counterpart` (a creator sees the seller's public name; a seller sees the
/// creator's name, handle and level). Nothing here is cached: a deal's state is
/// read fresh each time a screen opens.

List<Map<String, dynamic>> _items(Map<String, dynamic> json) =>
    <Map<String, dynamic>>[
      for (final row in (json['items'] as List<dynamic>? ?? const <dynamic>[]))
        row as Map<String, dynamic>,
    ];

String _title(Map<String, dynamic>? listing, {required bool bangla}) {
  if (listing == null) return '';
  final bn = listing['title_bn'] as String?;
  return (bangla && bn != null && bn.isNotEmpty)
      ? bn
      : (listing['title_en'] as String? ?? '');
}

/// Hundredths written out exactly: 1234 is "12.34", 1250 "12.5", 1000 "10".
String hundredths(int value) {
  final rest = '${value % 100}'
      .padLeft(2, '0')
      .replaceFirst(RegExp(r'0+$'), '');
  return '${value ~/ 100}${rest.isEmpty ? '' : '.$rest'}';
}

/// "12.34%" for percent terms, "৳50" for a fixed amount per unit: exactly what was agreed.
String rateLabel(Map<String, dynamic>? terms) {
  if (terms == null) return '—';
  if (terms['basis'] == 'FIXED') {
    return '৳${hundredths((terms['fixed_paisa_per_unit'] as num? ?? 0).toInt())}';
  }
  return '${hundredths((terms['rate_bps'] as num? ?? 0).toInt())}%';
}

/// What an offer or an invite brings besides its commission: the listing's own terms,
/// which the API puts into it. They are on the card before anyone accepts.
List<String> offerExtras(
  Map<String, dynamic>? terms,
  String Function(String key, [Map<String, Object?> values]) tr,
) {
  int whole(Object? value) => (value as num? ?? 0).toInt();
  if (terms == null) return const <String>[];
  final cap = terms['cap_paisa_per_order'];
  return <String>[
    if (terms['basis'] != 'FIXED')
      for (final tier in terms['tiers'] as List<dynamic>? ?? const <dynamic>[])
        tr('deal.inbox.with.tier', <String, Object?>{
          'rate': hundredths(whole((tier as Map)['rate_bps'])),
          'n': whole(tier['min_delivered_in_month']),
        }),
    if (whole(terms['customer_discount_bps']) > 0)
      tr('deal.inbox.with.discount', <String, Object?>{
        'rate': hundredths(whole(terms['customer_discount_bps'])),
      }),
    if (cap != null)
      tr('deal.inbox.with.cap', <String, Object?>{
        'amount': '৳${hundredths(whole(cap))}',
      }),
    if (whole(terms['new_customer_bonus_paisa']) > 0)
      tr('deal.inbox.with.bonus', <String, Object?>{
        'amount': '৳${hundredths(whole(terms['new_customer_bonus_paisa']))}',
      }),
  ];
}

/// The percents the marketplace takes when the API does not say (its own limits).
const ({int min, int max}) percentBounds = (min: 500, max: 5000);

/// A percent offer from "12", "12.5", "12,5" or "১২.৫" (QA-06). The whole text must be the
/// number, with at most two decimals and inside [bounds]; anything else is `null` and is
/// never sent.
Map<String, dynamic>? percentOffer(
  String text, {
  ({int min, int max}) bounds = percentBounds,
}) {
  final match = RegExp(
    r'^(\d{1,9})(?:[.,](\d{1,2}))?$',
  ).firstMatch(normalizeDigits(text).trim());
  if (match == null) return null;
  final bps =
      int.parse(match[1]!) * 100 + int.parse((match[2] ?? '').padRight(2, '0'));
  if (bps < bounds.min || bps > bounds.max) return null;
  return <String, dynamic>{'basis': 'PERCENT', 'rate_bps': bps};
}

/// Where a shared link sends shoppers.
String shareLink(String code) => 'https://ecomsbd.com/go/$code';

/// The words a creator posts with a deal: what it is, the link and the code.
String shareCaption(
  String title,
  String code, {
  required String? promo,
  required bool bangla,
}) {
  final link = shareLink(code);
  final tail = promo == null
      ? ''
      : (bangla ? ' · কোড: $promo' : ' · Code: $promo');
  return bangla
      ? '$title — অর্ডার করুন এখানে: $link$tail'
      : '$title — order here: $link$tail';
}

@immutable
class Counterpart {
  const Counterpart({required this.name, this.handle, this.level, this.photo});

  factory Counterpart.fromJson(Map<String, dynamic>? json) => Counterpart(
    name: json?['name'] as String? ?? '',
    handle: json?['handle'] as String?,
    level: (json?['level'] as num?)?.toInt(),
    photo: json?['avatar_url'] as String?,
  );

  final String name;
  final String? handle;
  final int? level;
  final String? photo;

  String get label => handle == null ? name : '$name (@$handle)';
}

@immutable
class FeedDeal {
  const FeedDeal({
    required this.id,
    required this.slug,
    required this.titleEn,
    required this.sellerName,
    required this.pricePaisa,
    required this.perDeliveredPaisa,
    required this.dealMode,
    this.titleBn,
    this.myStatus,
    this.posterUrl,
    this.videoSeconds,
  });

  factory FeedDeal.fromJson(Map<String, dynamic> json) => FeedDeal(
    id: json['id'] as String,
    slug: json['slug'] as String? ?? '',
    titleEn: json['title_en'] as String? ?? '',
    titleBn: json['title_bn'] as String?,
    sellerName: json['seller_name'] as String? ?? '',
    pricePaisa: (json['display_price_paisa'] as num?)?.toInt() ?? 0,
    perDeliveredPaisa: (json['per_delivered_paisa'] as num?)?.toInt() ?? 0,
    dealMode: json['deal_mode'] as String? ?? 'OPEN',
    myStatus: json['my_contract_status'] as String?,
    posterUrl:
        (json['image_urls'] as List<dynamic>? ?? const <dynamic>[]).firstOrNull
            as String?,
    videoSeconds: (json['video_seconds'] as num?)?.toInt(),
  );

  final String id;
  final String slug;
  final String titleEn;
  final String? titleBn;
  final String sellerName;
  final int pricePaisa;
  final int perDeliveredPaisa;
  final String dealMode;
  final String? myStatus;

  /// The first photo; it stands for the video until somebody plays it.
  final String? posterUrl;

  /// Set when the deal has a video ([DealsRepository.videoUrl]).
  final int? videoSeconds;

  String title({required bool bangla}) =>
      (bangla && titleBn != null && titleBn!.isNotEmpty) ? titleBn! : titleEn;
}

@immutable
class Contract {
  const Contract({
    required this.id,
    required this.listingId,
    required this.listing,
    required this.counterpart,
    required this.status,
    required this.terms,
    required this.perDeliveredPaisa,
    required this.humanClicks,
    this.linkCode,
    this.promoCode,
    this.pausedBy,
    this.pendingTerms,
    this.orders,
    this.delivered,
    this.promoActive = true,
  });

  factory Contract.fromJson(Map<String, dynamic> json) {
    final links = json['links'] as List<dynamic>? ?? const <dynamic>[];
    // The running link first; an ended one is still better than none.
    final link =
        links.where((row) => (row as Map)['active'] == true).firstOrNull ??
        links.firstOrNull;
    final promo = json['promo_code'] as Map<String, dynamic>?;
    final clicks = json['clicks'] as Map<String, dynamic>?;
    return Contract(
      id: json['id'] as String,
      listingId: json['listing_id'] as String? ?? '',
      listing:
          json['listing'] as Map<String, dynamic>? ?? const <String, dynamic>{},
      counterpart: Counterpart.fromJson(
        json['counterpart'] as Map<String, dynamic>?,
      ),
      status: json['status'] as String? ?? 'ACTIVE',
      terms:
          json['terms'] as Map<String, dynamic>? ?? const <String, dynamic>{},
      perDeliveredPaisa: (json['per_delivered_paisa'] as num?)?.toInt() ?? 0,
      humanClicks: (clicks?['human'] as num?)?.toInt() ?? 0,
      linkCode: (link as Map<String, dynamic>?)?['code'] as String?,
      promoCode: promo?['code'] as String?,
      pausedBy: json['paused_by'] as String?,
      pendingTerms: json['pending_terms'] as Map<String, dynamic>?,
      orders: (json['orders'] as num?)?.toInt(),
      delivered: (json['delivered'] as num?)?.toInt(),
      promoActive: promo?['active'] as bool? ?? true,
    );
  }

  /// Since the deal was taken; `null` from an older API.
  final int? orders;
  final int? delivered;
  final bool promoActive;

  final String id;
  final String listingId;
  final Map<String, dynamic> listing;
  final Counterpart counterpart;
  final String status;
  final Map<String, dynamic> terms;
  final int perDeliveredPaisa;
  final int humanClicks;
  final String? linkCode;
  final String? promoCode;
  final String? pausedBy;
  final Map<String, dynamic>? pendingTerms;

  /// Running, but the shop's deal is not live now: new clicks do not count.
  bool get offAir =>
      status == 'ACTIVE' &&
      listing['status'] != null &&
      listing['status'] != 'ACTIVE';

  String title({required bool bangla}) => _title(listing, bangla: bangla);
}

/// An application, an invite or a sample request: a deal waiting on someone.
@immutable
class DealRequest {
  const DealRequest({
    required this.id,
    required this.listing,
    required this.counterpart,
    required this.state,
    this.note,
    this.terms,
    this.perDeliveredPaisa,
    this.dealFull = false,
    this.district,
    this.orderNumber,
  });

  factory DealRequest.fromJson(Map<String, dynamic> json) => DealRequest(
    id: json['id'] as String,
    listing:
        json['listing'] as Map<String, dynamic>? ?? const <String, dynamic>{},
    counterpart: Counterpart.fromJson(
      json['counterpart'] as Map<String, dynamic>?,
    ),
    state: json['state'] as String? ?? 'PENDING',
    note: json['note'] as String?,
    terms: json['terms'] as Map<String, dynamic>?,
    perDeliveredPaisa: (json['per_delivered_paisa'] as num?)?.toInt(),
    dealFull: json['deal_full'] as bool? ?? false,
    district: json['district'] as String?,
    orderNumber: json['order_number'] as String?,
  );

  final String id;
  final Map<String, dynamic> listing;
  final Counterpart counterpart;
  final String state;
  final String? note;
  final Map<String, dynamic>? terms;

  /// Invites: what one delivered order pays under the offered terms.
  final int? perDeliveredPaisa;

  /// Invites: no place left now; the invite works again when one opens.
  final bool dealFull;
  final String? district;
  final String? orderNumber;

  String title({required bool bangla}) => _title(listing, bangla: bangla);

  /// The deal this is about, to open its page; `null` while it is not live.
  FeedDeal? get deal => listing['status'] == 'ACTIVE' && listing['id'] is String
      ? FeedDeal.fromJson(<String, dynamic>{
          ...listing,
          'seller_name': counterpart.name,
          'per_delivered_paisa': perDeliveredPaisa,
        })
      : null;
}

@immutable
class ThreadSummary {
  const ThreadSummary({
    required this.id,
    required this.listing,
    required this.counterpart,
    required this.unread,
    this.lastBody,
    this.lastKind,
    this.lastAt,
    this.subject,
    this.hireId,
    this.contractId,
  });

  factory ThreadSummary.fromJson(Map<String, dynamic> json) => ThreadSummary(
    id: json['id'] as String,
    listing:
        json['listing'] as Map<String, dynamic>? ?? const <String, dynamic>{},
    counterpart: Counterpart.fromJson(
      json['counterpart'] as Map<String, dynamic>?,
    ),
    unread: (json['unread'] as num?)?.toInt() ?? 0,
    lastBody:
        (json['last_message'] as Map<String, dynamic>?)?['body'] as String?,
    lastKind:
        (json['last_message'] as Map<String, dynamic>?)?['kind'] as String?,
    lastAt: DateTime.tryParse('${json['last_message_at']}'),
    subject: json['subject'] as String?,
    hireId: json['hire_id'] as String?,
    contractId: json['contract_id'] as String?,
  );

  final String id;
  final Map<String, dynamic> listing;

  /// V6: what a hire's chat is about (it has no deal).
  final String? subject;
  final Counterpart counterpart;
  final int unread;
  final String? lastBody;
  final String? lastKind;
  final DateTime? lastAt;

  /// What the chat is about: a hire, or a deal the creator took. An older server says none.
  final String? hireId;
  final String? contractId;

  String title({required bool bangla}) {
    final deal = _title(listing, bangla: bangla);
    return deal.isEmpty ? (subject ?? '') : deal;
  }
}

@immutable
class DealMessage {
  const DealMessage({
    required this.id,
    required this.kind,
    required this.from,
    required this.mine,
    this.body,
    this.offerTerms,
    this.offerState,
    this.sponsorship,
    this.at,
    this.pictures = const <String>[],
  });

  factory DealMessage.fromJson(Map<String, dynamic> json) {
    final sponsorship = json['sponsorship'] as Map<String, dynamic>?;
    return DealMessage(
      id: json['id'] as String,
      kind: json['kind'] as String? ?? 'TEXT',
      from: json['from'] as String? ?? 'SYSTEM',
      mine: json['mine'] as bool? ?? false,
      body: json['body'] as String?,
      offerTerms: json['offer_terms'] as Map<String, dynamic>?,
      offerState: json['offer_state'] as String?,
      sponsorship: sponsorship == null
          ? null
          : Sponsorship.fromJson(sponsorship),
      at: DateTime.tryParse('${json['created_at']}'),
      pictures: <String>[
        for (final url
            in json['attachment_urls'] as List<dynamic>? ?? const <dynamic>[])
          '$url',
      ],
    );
  }

  final DateTime? at;

  /// Signed links to the pictures the two sent each other.
  final List<String> pictures;
  final String id;
  final String kind;
  final String from;
  final bool mine;
  final String? body;
  final Map<String, dynamic>? offerTerms;
  final String? offerState;

  /// WP-M6.4: set on SPONSORED messages.
  final Sponsorship? sponsorship;

  bool get openOffer => kind == 'OFFER' && offerState == 'OPEN';
}

/// A sponsored post (WP-M6.4, ESCROW): a flat fee the seller reserved for one
/// post of the creator. Only the seller's view carries the platform fee.
@immutable
class Sponsorship {
  const Sponsorship({
    required this.id,
    required this.state,
    required this.side,
    required this.feePaisa,
    required this.creatorNetPaisa,
    required this.brief,
    required this.changeRequests,
    this.platformFeePaisa = 0,
    this.feeDiscountPaisa = 0,
    this.promotionId,
    this.offerExpiresAt,
    this.postDueAt,
    this.reviewDueAt,
    this.postUrl,
    this.changeNote,
  });

  factory Sponsorship.fromJson(Map<String, dynamic> json) => Sponsorship(
    id: json['id'] as String,
    state: json['state'] as String? ?? 'CLOSED',
    side: json['side'] as String? ?? 'CREATOR',
    feePaisa: (json['fee_paisa'] as num?)?.toInt() ?? 0,
    creatorNetPaisa: (json['creator_net_paisa'] as num?)?.toInt() ?? 0,
    platformFeePaisa: (json['platform_fee_paisa'] as num?)?.toInt() ?? 0,
    feeDiscountPaisa: (json['fee_discount_paisa'] as num?)?.toInt() ?? 0,
    promotionId: json['promotion_id'] as String?,
    brief: json['brief'] as String? ?? '',
    changeRequests: (json['change_requests'] as num?)?.toInt() ?? 0,
    offerExpiresAt: DateTime.tryParse(
      json['offer_expires_at'] as String? ?? '',
    ),
    postDueAt: DateTime.tryParse(json['post_due_at'] as String? ?? ''),
    reviewDueAt: DateTime.tryParse(json['review_due_at'] as String? ?? ''),
    postUrl: (json['post'] as Map<String, dynamic>?)?['url'] as String?,
    changeNote: json['change_note'] as String?,
  );

  final String id;
  final String state;
  final String side;
  final int feePaisa;
  final int creatorNetPaisa;

  /// The seller's side only: what is paid, after [feeDiscountPaisa].
  final int platformFeePaisa;
  final int feeDiscountPaisa;
  final String? promotionId;
  final String brief;
  final int changeRequests;
  final DateTime? offerExpiresAt;
  final DateTime? postDueAt;
  final DateTime? reviewDueAt;
  final String? postUrl;
  final String? changeNote;

  bool get seller => side == 'SELLER';
}

/// The seller asks for changes at most this often, then approves or disputes.
const int sponsorMaxChanges = 2;

/// What this side may do now (the API refuses everything else); the same
/// rules as the web's `sponsorActions`.
List<String> sponsorActions(Sponsorship view) {
  switch (view.state) {
    case 'OFFERED':
      return view.seller ? <String>['withdraw'] : <String>['accept', 'decline'];
    case 'FUNDED':
      return view.seller ? const <String>[] : <String>['post', 'cancel'];
    case 'POST_SUBMITTED':
      if (!view.seller) return const <String>[];
      return view.changeRequests < sponsorMaxChanges
          ? <String>['approve', 'changes']
          : <String>['approve'];
    default:
      return const <String>[];
  }
}

@immutable
class ThreadPage {
  const ThreadPage({
    required this.thread,
    required this.masking,
    required this.notice,
    required this.messages,
    this.smartReplies = false,
    this.sponsoredOffers = false,
    this.offerBounds = percentBounds,
  });

  factory ThreadPage.fromJson(Map<String, dynamic> json) {
    final notice = json['mask_notice'] as Map<String, dynamic>?;
    final bounds = json['offer_bounds'] as Map<String, dynamic>?;
    return ThreadPage(
      offerBounds: (
        min: (bounds?['min_bps'] as num?)?.toInt() ?? percentBounds.min,
        max: (bounds?['max_bps'] as num?)?.toInt() ?? percentBounds.max,
      ),
      thread: ThreadSummary.fromJson(json['thread'] as Map<String, dynamic>),
      masking: json['masking'] as bool? ?? false,
      smartReplies: json['smart_replies'] as bool? ?? false,
      sponsoredOffers: json['sponsored_offers'] as bool? ?? false,
      notice: <String, String>{
        'en': notice?['en'] as String? ?? '',
        'bn': notice?['bn'] as String? ?? '',
      },
      messages: <DealMessage>[
        for (final row in _items(json)) DealMessage.fromJson(row),
      ],
    );
  }

  final ThreadSummary thread;
  final bool masking;
  final Map<String, String> notice;
  final List<DealMessage> messages;

  /// WP-M6.3: "Suggest replies" is offered (flag on, allowed to send).
  final bool smartReplies;

  /// WP-M6.4: the seller may offer a sponsored post (ESCROW + market.money).
  final bool sponsoredOffers;

  /// The percents an offer here may ask for, in basis points.
  final ({int min, int max}) offerBounds;
}

/// Where the creator stands on one deal (`/market/listings/{id}/me`).
@immutable
class Standing {
  const Standing({
    required this.dealMode,
    required this.ready,
    this.eligibilityProblem,
    this.contract,
    this.applicationState,
    this.inviteId,
    this.inviteFull = false,
    this.terms,
    this.qualify = const <QualifyCheck>[],
    this.holdDays = 10,
    this.briefPoints = const <String>[],
  });

  factory Standing.fromJson(Map<String, dynamic> json) {
    final contract = json['contract'] as Map<String, dynamic>?;
    return Standing(
      dealMode: json['deal_mode'] as String? ?? 'OPEN',
      ready: json['ready'] as bool? ?? false,
      eligibilityProblem: json['eligibility_problem'] as String?,
      contract: contract == null ? null : Contract.fromJson(contract),
      applicationState:
          (json['application'] as Map<String, dynamic>?)?['state'] as String?,
      inviteId: (json['invite'] as Map<String, dynamic>?)?['id'] as String?,
      inviteFull:
          (json['invite'] as Map<String, dynamic>?)?['deal_full'] as bool? ??
          false,
      terms: json['terms'] as Map<String, dynamic>?,
      qualify: <QualifyCheck>[
        for (final row in (json['qualify'] as List<dynamic>? ?? const []))
          QualifyCheck.fromJson(row as Map<String, dynamic>),
      ],
      holdDays: (json['hold_days'] as num?)?.toInt() ?? 10,
      briefPoints: <String>[
        for (final point
            in ((json['brief'] as Map<String, dynamic>?)?['points']
                    as List<dynamic>? ??
                const <dynamic>[]))
          '$point',
      ],
    );
  }

  /// Listings (L9): the deal's terms, its requirement checks (B3), the hold
  /// before a commission is paid, and the brief's key points.
  final Map<String, dynamic>? terms;
  final List<QualifyCheck> qualify;
  final int holdDays;
  final List<String> briefPoints;

  bool get qualifies => qualify.every((check) => check.ok);

  final String dealMode;
  final bool ready;
  final String? eligibilityProblem;
  final Contract? contract;
  final String? applicationState;
  final String? inviteId;
  final bool inviteFull;

  /// A contract that still counts (ACTIVE or PAUSED).
  Contract? get live =>
      contract != null && contract!.status != 'ENDED' ? contract : null;
}

/// One "You qualify" row: a listing requirement against this creator (B3).
@immutable
class QualifyCheck {
  const QualifyCheck({
    required this.key,
    required this.ok,
    required this.need,
    required this.have,
  });

  factory QualifyCheck.fromJson(Map<String, dynamic> json) {
    String text(Object? value) => value is List
        ? value
              .map((item) => '$item'.replaceAll('-', ' ').toLowerCase())
              .join(', ')
        : '${value ?? ''}';
    return QualifyCheck(
      key: json['key'] as String? ?? '',
      ok: json['ok'] as bool? ?? false,
      need: text(json['need']),
      have: text(json['have']),
    );
  }

  final String key;
  final bool ok;
  final String need;
  final String have;
}

class DealsRepository {
  const DealsRepository(this._api);

  final ApiClient _api;

  Future<List<FeedDeal>> feed({String? category}) async => <FeedDeal>[
    for (final row in _items(
      await _api.get(
        '/market/deals',
        query: <String, dynamic>{
          if (category != null && category.isNotEmpty) 'category': category,
        },
      ),
    ))
      FeedDeal.fromJson(row),
  ];

  /// A deal's video, as a link that works for an hour.
  Future<String?> videoUrl(String slug) async =>
      (await _api.get('/market/deals/$slug'))['video_url'] as String?;

  /// The deal's files to save and post: photos, and the video if it has one.
  Future<({List<String> photos, String? video})> files(
    String contractId,
  ) async {
    final json = await _api.get('/market/contracts/$contractId/media');
    return (
      photos: <String>[
        for (final url in json['photos'] as List<dynamic>? ?? const <dynamic>[])
          '$url',
      ],
      video: json['video'] as String?,
    );
  }

  Future<Standing> standing(String listingId) async =>
      Standing.fromJson(await _api.get('/market/listings/$listingId/me'));

  /// [where] is the feed position the deal was opened from (V5 §4.3), so the
  /// take counts for the ranker that showed it.
  Future<Contract> take(
    String listingId, {
    Map<String, dynamic>? where,
  }) async => Contract.fromJson(
    await _api.post('/market/listings/$listingId/take', body: where),
  );

  Future<void> apply(
    String listingId, {
    String? note,
    Map<String, dynamic>? where,
  }) async {
    await _api.post(
      '/market/listings/$listingId/apply',
      body: <String, dynamic>{'note': note, ...?where},
    );
  }

  Future<Contract> acceptInvite(String inviteId) async =>
      Contract.fromJson(await _api.post('/market/invites/$inviteId/accept'));

  Future<void> declineInvite(String inviteId) async {
    await _api.post('/market/invites/$inviteId/decline');
  }

  Future<List<Contract>> contracts() async =>
      contractsOf(await _api.get('/market/contracts'));

  Future<void> contractAction(
    String contractId,
    String action, {
    String? reason,
  }) async {
    await _api.post(
      '/market/contracts/$contractId/$action',
      body: reason == null ? null : <String, dynamic>{'reason': reason},
    );
  }

  Future<List<DealRequest>> requests(String kind, {String? state}) async =>
      <DealRequest>[
        for (final row in _items(
          await _api.get(
            '/market/$kind',
            query: <String, dynamic>{if (state != null) 'state': state},
          ),
        ))
          DealRequest.fromJson(row),
      ];

  Future<void> decide(String path, {Map<String, dynamic>? body}) async {
    await _api.post(path, body: body);
  }

  Future<List<ThreadSummary>> threads() async => <ThreadSummary>[
    for (final row in _items(await _api.get('/market/threads')))
      ThreadSummary.fromJson(row),
  ];

  /// The chat about a listing; a shop also says with which creator.
  Future<String> openThread(String listingId, {String? creatorHandle}) async {
    final json = await _api.post(
      '/market/threads',
      body: <String, dynamic>{
        'listing_id': listingId,
        if (creatorHandle != null) 'creator_handle': creatorHandle,
      },
    );
    return json['id'] as String;
  }

  Future<ThreadPage> messages(String threadId) async =>
      ThreadPage.fromJson(await _api.get('/market/threads/$threadId/messages'));

  Future<void> send(String threadId, String body) async {
    await _api.post(
      '/market/threads/$threadId/messages',
      body: <String, dynamic>{'body': body},
    );
  }

  Future<void> sendPicture(String threadId, List<int> photo) async {
    await _api.postForm(
      '/market/threads/$threadId/attachments',
      fields: <String, dynamic>{
        'image': MultipartFile.fromBytes(photo, filename: 'photo.jpg'),
      },
    );
  }

  /// WP-M6.3: three replies to pick from; empty = write your own. Never sends.
  Future<List<String>> smartReplies(String threadId) async {
    final json = await _api.post(
      '/market/threads/$threadId/smart-replies',
      body: const <String, dynamic>{},
    );
    return <String>[
      for (final reply
          in (json['replies'] as List<dynamic>? ?? const <dynamic>[]))
        if (reply is String && reply.trim().isNotEmpty) reply,
    ];
  }

  Future<void> offer(String threadId, Map<String, dynamic> terms) async {
    await _api.post(
      '/market/threads/$threadId/offers',
      body: <String, dynamic>{'terms': terms},
    );
  }

  /// WP-M6.4: reserves the fee + platform fee from the seller's wallet now.
  Future<void> sponsoredOffer(
    String threadId, {
    required int feePaisa,
    required int postDueDays,
    required String brief,
  }) async {
    await _api.post(
      '/market/threads/$threadId/sponsored-offers',
      body: <String, dynamic>{
        'fee_paisa': feePaisa,
        'post_due_days': postDueDays,
        'brief': brief,
      },
    );
  }

  Future<void> sponsorAction(
    String sponsorshipId,
    String action, {
    Map<String, dynamic>? body,
  }) async {
    final path = action == 'changes' ? 'request-changes' : action;
    await _api.post('/market/sponsorships/$sponsorshipId/$path', body: body);
  }

  Future<void> answerOffer(
    String messageId,
    String action, {
    Map<String, dynamic>? terms,
  }) async {
    await _api.post(
      '/market/messages/$messageId/offer/$action',
      body: terms == null ? null : <String, dynamic>{'terms': terms},
    );
  }
}

final dealsRepositoryProvider = Provider<DealsRepository>((ref) {
  return DealsRepository(ref.watch(apiClientProvider));
});

final dealFeedProvider = FutureProvider.autoDispose
    .family<List<FeedDeal>, String?>((ref, category) {
      return ref.watch(dealsRepositoryProvider).feed(category: category);
    });

/// The answer of `/market/contracts`.
List<Contract> contractsOf(Map<String, dynamic> json) => <Contract>[
  for (final row in _items(json)) Contract.fromJson(row),
];

final contractsProvider = FutureProvider.autoDispose<List<Contract>>((ref) {
  return ref.watch(dealsRepositoryProvider).contracts();
});

final threadsProvider = FutureProvider.autoDispose<List<ThreadSummary>>((ref) {
  return ref.watch(dealsRepositoryProvider).threads();
});

final threadPageProvider = FutureProvider.autoDispose
    .family<ThreadPage, String>((ref, threadId) {
      return ref.watch(dealsRepositoryProvider).messages(threadId);
    });

final standingProvider = FutureProvider.autoDispose.family<Standing, String>((
  ref,
  listingId,
) {
  return ref.watch(dealsRepositoryProvider).standing(listingId);
});

/// `applications`, `invites` or `sample-requests`, with an optional state.
final dealRequestsProvider = FutureProvider.autoDispose
    .family<List<DealRequest>, String>((ref, kind) {
      return ref.watch(dealsRepositoryProvider).requests(kind);
    });

// ------------------------------------------------------ earnings (M3) ---

@immutable
class EarningsBucket {
  const EarningsBucket({required this.count, required this.amountPaisa});

  factory EarningsBucket.fromJson(Map<String, dynamic>? json) => EarningsBucket(
    count: (json?['count'] as num?)?.toInt() ?? 0,
    amountPaisa: (json?['amount_paisa'] as num?)?.toInt() ?? 0,
  );

  final int count;
  final int amountPaisa;
}

@immutable
class EarningsSummary {
  const EarningsSummary({
    required this.buckets,
    required this.months,
    required this.nextReleases,
    this.openClawbacksPaisa = 0,
    this.hiresPaid = const EarningsBucket(count: 0, amountPaisa: 0),
    this.escrow = false,
    this.held,
  });

  factory EarningsSummary.fromJson(Map<String, dynamic> json) {
    final raw = json['buckets'] as Map<String, dynamic>? ?? const {};
    return EarningsSummary(
      buckets: <String, EarningsBucket>{
        for (final entry in raw.entries)
          entry.key: EarningsBucket.fromJson(
            entry.value as Map<String, dynamic>?,
          ),
      },
      months: <(String, int)>[
        for (final row
            in (json['months'] as List<dynamic>? ?? const <dynamic>[]))
          (
            (row as Map<String, dynamic>)['month'] as String,
            (row['earned_paisa'] as num?)?.toInt() ?? 0,
          ),
      ],
      nextReleases: <(DateTime, int)>[
        for (final row
            in (json['next_releases'] as List<dynamic>? ?? const <dynamic>[]))
          (
            DateTime.parse(
              (row as Map<String, dynamic>)['hold_until'] as String,
            ),
            (row['amount_paisa'] as num?)?.toInt() ?? 0,
          ),
      ],
      openClawbacksPaisa: (json['open_clawbacks_paisa'] as num?)?.toInt() ?? 0,
      hiresPaid: EarningsBucket.fromJson(
        json['hires_paid'] as Map<String, dynamic>?,
      ),
      escrow: json['settlement_mode'] == 'ESCROW',
      held: switch (json['balance']) {
        final Map<String, dynamic> balance
            when json['settlement_mode'] == 'ESCROW' =>
          (
            available: (balance['available_paisa'] as num?)?.toInt() ?? 0,
            withdrawn: (balance['paid_total_paisa'] as num?)?.toInt() ?? 0,
          ),
        _ => null,
      },
    );
  }

  final Map<String, EarningsBucket> buckets;
  final List<(String, int)> months;
  final List<(DateTime, int)> nextReleases;
  final int openClawbacksPaisa;

  /// Received straight from shops for hires, less what was given back.
  final EarningsBucket hiresPaid;

  /// A licensed partner holds and pays the money (`settlement_mode`); else the shop does.
  final bool escrow;

  /// Escrow only: what the creator can withdraw, and what they have.
  final ({int available, int withdrawn})? held;

  EarningsBucket bucket(String name) =>
      buckets[name] ?? const EarningsBucket(count: 0, amountPaisa: 0);

  /// A bucket's money; "paid" counts the hires too.
  int amountOf(String name) =>
      bucket(name).amountPaisa + (name == 'paid' ? hiresPaid.amountPaisa : 0);
}

@immutable
class AttributedOrder {
  const AttributedOrder({
    required this.id,
    required this.orderNumber,
    required this.items,
    required this.state,
    required this.netPaisa,
    required this.estimate,
    this.district,
    this.holdUntil,
    this.voidReason,
    this.commissionId,
  });

  factory AttributedOrder.fromJson(Map<String, dynamic> json) {
    final commissions =
        json['commissions'] as List<dynamic>? ?? const <dynamic>[];
    final last = commissions.isEmpty
        ? const <String, dynamic>{}
        : commissions.last as Map<String, dynamic>;
    final hold = last['hold_until'] as String?;
    return AttributedOrder(
      id: json['id'] as String,
      orderNumber: json['order_number'] as String? ?? '',
      district: json['district'] as String?,
      items: <String>[
        for (final item
            in (json['items'] as List<dynamic>? ?? const <dynamic>[]))
          '${(item as Map<String, dynamic>)['name']} × ${item['qty']}',
      ],
      state: last['state'] as String? ?? 'TRACKED',
      netPaisa: (last['net_to_creator_paisa'] as num?)?.toInt() ?? 0,
      estimate: last['estimate'] as bool? ?? false,
      holdUntil: hold == null ? null : DateTime.parse(hold),
      voidReason: last['void_reason'] as String?,
      commissionId: last['id'] as String?,
    );
  }

  final String id;
  final String orderNumber;
  final String? district;
  final List<String> items;
  final String state;
  final int netPaisa;
  final bool estimate;
  final DateTime? holdUntil;
  final String? voidReason;

  /// WP-M4.5: the commission a dispute is about.
  final String? commissionId;
}

/// Whole days until ``at`` (0 once it has passed): the hold countdown.
int daysUntil(DateTime? at, {DateTime? now}) {
  if (at == null) return 0;
  final left = at.difference(now ?? DateTime.now().toUtc());
  if (left.isNegative) return 0;
  return (left.inMinutes / (24 * 60)).ceil();
}

class EarningsRepository {
  const EarningsRepository(this._api);

  final ApiClient _api;

  Future<EarningsSummary> summary() async =>
      EarningsSummary.fromJson(await _api.get('/market/earnings/summary'));

  Future<List<AttributedOrder>> attributions() async => <AttributedOrder>[
    for (final row in _items(await _api.get('/market/attributions')))
      AttributedOrder.fromJson(row),
  ];

  Future<List<Map<String, dynamic>>> claims({String? state}) async => _items(
    await _api.get(
      '/market/attribution-claims',
      query: <String, dynamic>{if (state != null) 'state': state},
    ),
  );

  Future<void> claim({
    required String contractId,
    required String orderNumber,
    String? note,
  }) async {
    await _api.post(
      '/market/attribution-claims',
      body: <String, dynamic>{
        'contract_id': contractId,
        'order_number': orderNumber,
        'note': note,
      },
    );
  }

  Future<void> decideClaim(String id, {required bool approve}) async {
    await _api.post(
      '/market/attribution-claims/$id/decide',
      body: <String, dynamic>{'approve': approve},
    );
  }

  Future<Map<String, dynamic>> orderAttribution(String orderId) async =>
      _api.get('/market/orders/$orderId/attribution');
}

final earningsRepositoryProvider = Provider<EarningsRepository>((ref) {
  return EarningsRepository(ref.watch(apiClientProvider));
});

final earningsSummaryProvider = FutureProvider.autoDispose<EarningsSummary>((
  ref,
) {
  return ref.watch(earningsRepositoryProvider).summary();
});

final attributedOrdersProvider =
    FutureProvider.autoDispose<List<AttributedOrder>>((ref) {
      return ref.watch(earningsRepositoryProvider).attributions();
    });

final orderAttributionProvider = FutureProvider.autoDispose
    .family<Map<String, dynamic>, String>((ref, orderId) {
      return ref.watch(earningsRepositoryProvider).orderAttribution(orderId);
    });
