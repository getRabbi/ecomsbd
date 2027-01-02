/// Fees, offers, codes and SMS / call credit (fees program P6), as the API says them.
///
/// Nothing here computes a price or decides what a shop may have: every figure is a
/// server answer (`GET /promotions/quote`, `/promotions/mine`, `/billing/packs`).
library;

import 'package:meta/meta.dart';

import 'plans.dart';

int _int(Object? value) => (value as num?)?.toInt() ?? 0;

List<T> _list<T>(Object? rows, T Function(Map<String, dynamic>) read) => <T>[
  for (final row in rows as List<dynamic>? ?? const <dynamic>[])
    read(row as Map<String, dynamic>),
];

/// A promotion in both languages.
@immutable
class Offer {
  const Offer({
    required this.id,
    required this.nameEn,
    required this.nameBn,
    required this.ruleEn,
    required this.ruleBn,
    this.endsAt,
  });

  factory Offer.fromJson(Map<String, dynamic> json) => Offer(
    id: json['id'] as String? ?? '',
    nameEn: json['name_en'] as String? ?? '',
    nameBn: json['name_bn'] as String? ?? '',
    ruleEn: json['rule_en'] as String? ?? '',
    ruleBn: json['rule_bn'] as String? ?? '',
    endsAt: DateTime.tryParse(json['ends_at'] as String? ?? '')?.toLocal(),
  );

  static Offer? maybe(Object? json) =>
      json == null ? null : Offer.fromJson(json as Map<String, dynamic>);

  final String id;
  final String nameEn;
  final String nameBn;
  final String ruleEn;
  final String ruleBn;
  final DateTime? endsAt;

  String name({required bool bangla}) => bangla ? nameBn : nameEn;
  String rule({required bool bangla}) => bangla ? ruleBn : ruleEn;
}

/// What a deal costs the seller; [discountPaisa] is already off [feePaisa].
@immutable
class FeeView {
  const FeeView({
    required this.creatorPaisa,
    required this.grossPaisa,
    required this.discountPaisa,
    required this.feePaisa,
    required this.totalPaisa,
    this.feeBps,
    this.offer,
  });

  /// A deal already made: the fee it stores has its discount taken off.
  const FeeView.made({
    required this.creatorPaisa,
    required this.feePaisa,
    this.discountPaisa = 0,
    this.offer,
  }) : grossPaisa = feePaisa + discountPaisa,
       totalPaisa = creatorPaisa + feePaisa,
       feeBps = null;

  /// `GET /hire/bids/{id}/quote` and `POST /hires/quote`.
  factory FeeView.fromHireQuote(Map<String, dynamic> json) => FeeView(
    creatorPaisa: _int(json['funding_paisa']),
    grossPaisa: _int(json['fee_gross_paisa'] ?? json['fee_paisa']),
    discountPaisa: _int(json['discount_paisa']),
    feePaisa: _int(json['fee_paisa']),
    totalPaisa: _int(json['total_paisa']),
    feeBps: (json['fee_bps'] as num?)?.toInt(),
    offer: Offer.maybe(json['promotion']),
  );

  final int creatorPaisa;
  final int grossPaisa;
  final int discountPaisa;
  final int feePaisa;
  final int totalPaisa;
  final int? feeBps;
  final Offer? offer;
}

/// `GET /promotions/quote`.
@immutable
class DealQuote {
  const DealQuote({required this.view, this.upToPaisa = 0, this.locked});

  factory DealQuote.fromJson(Map<String, dynamic> json) => DealQuote(
    view: FeeView(
      creatorPaisa: _int(json['creator_paisa']),
      grossPaisa: _int(json['fee_gross_paisa']),
      discountPaisa: _int(json['discount_paisa']),
      feePaisa: _int(json['fee_paisa']),
      totalPaisa: _int(json['seller_total_paisa']),
      feeBps: _int(json['seller_fee_bps']),
      offer: Offer.maybe(json['promotion']),
    ),
    upToPaisa: _int(
      (json['promotion'] as Map<String, dynamic>?)?['up_to_paisa'],
    ),
    locked: Offer.maybe(json['locked']),
  );

  final FeeView view;

  /// The most the offer saves on one deal (a commission deal has many orders).
  final int upToPaisa;

  /// An offer that waits for a proved phone.
  final Offer? locked;
}

@immutable
class MyOffer {
  const MyOffer({
    required this.offer,
    required this.useAt,
    required this.needsPhone,
    required this.usesLeft,
    this.leftPaisa,
  });

  factory MyOffer.fromJson(Map<String, dynamic> json) => MyOffer(
    offer: Offer.fromJson(json),
    useAt: json['use_at'] as String? ?? 'DEAL',
    needsPhone: json['needs_phone'] == true,
    usesLeft: _int(json['uses_left']),
    leftPaisa: (json['left_paisa'] as num?)?.toInt(),
  );

  final Offer offer;

  /// `DEAL`, `WORKSTATION` or `PACK`.
  final String useAt;
  final bool needsPhone;
  final int usesLeft;
  final int? leftPaisa;
}

/// `GET /promotions/mine`.
@immutable
class MyOffers {
  const MyOffers({
    this.items = const <MyOffer>[],
    this.used = const <Offer>[],
    this.held = const <String>{},
    this.savedPaisa = 0,
    this.phoneLast2,
  });

  factory MyOffers.fromJson(Map<String, dynamic> json) {
    final phone =
        json['phone'] as Map<String, dynamic>? ?? const <String, dynamic>{};
    return MyOffers(
      items: _list(json['items'], MyOffer.fromJson),
      used: _list(json['used'], Offer.fromJson),
      held: <String>{
        for (final id in json['held'] as List<dynamic>? ?? const <dynamic>[])
          id as String,
      },
      savedPaisa: _int(json['saved_paisa']),
      phoneLast2: phone['verified'] == true ? phone['last2'] as String? : null,
    );
  }

  final List<MyOffer> items;
  final List<Offer> used;

  /// The deals whose discount an admin still checks.
  final Set<String> held;
  final int savedPaisa;

  /// Set once the shop proved a phone.
  final String? phoneLast2;

  Offer? usedOffer(String? id) {
    for (final offer in used) {
      if (offer.id == id) return offer;
    }
    return null;
  }

  /// The first offer that still takes something off a deal.
  MyOffer? get banner {
    for (final item in items) {
      if (item.useAt == 'DEAL' &&
          item.usesLeft > 0 &&
          (item.leftPaisa ?? 1) > 0) {
        return item;
      }
    }
    return null;
  }
}

/// `POST /promotions/code/check` and `/apply`: the sentence is the server's.
@immutable
class CodeAnswer {
  const CodeAnswer({
    required this.valid,
    required this.result,
    required this.messageEn,
    required this.messageBn,
  });

  factory CodeAnswer.fromJson(Map<String, dynamic> json) => CodeAnswer(
    valid: json['valid'] == true,
    result: json['result'] as String? ?? '',
    messageEn: json['message_en'] as String? ?? '',
    messageBn: json['message_bn'] as String? ?? '',
  );

  final bool valid;
  final String result;
  final String messageEn;
  final String messageBn;
}

@immutable
class ReceivingAccount {
  const ReceivingAccount({
    required this.method,
    required this.number,
    required this.label,
  });

  factory ReceivingAccount.fromJson(Map<String, dynamic> json) =>
      ReceivingAccount(
        method: json['method'] as String,
        number: json['number'] as String,
        label: json['label'] as String? ?? '',
      );

  final String method;
  final String number;
  final String label;
}

@immutable
class CreditPack {
  const CreditPack({
    required this.code,
    required this.nameEn,
    required this.nameBn,
    required this.pricePaisa,
    required this.discountPaisa,
    required this.playProductId,
    this.kind = 'SMS',
    this.switchedOff = false,
  });

  factory CreditPack.fromJson(Map<String, dynamic> json) => CreditPack(
    code: json['code'] as String,
    nameEn: json['name_en'] as String? ?? '',
    nameBn: json['name_bn'] as String? ?? '',
    pricePaisa: _int((json['price'] as Map<String, dynamic>?)?['amount_paisa']),
    discountPaisa: _int(json['discount_paisa']),
    playProductId: json['play_product_id'] as String? ?? '',
    kind: json['kind'] as String? ?? 'SMS',
    switchedOff: json['switched_off'] == true,
  );

  final String code;
  final String nameEn;
  final String nameBn;
  final int pricePaisa;
  final int discountPaisa;
  final String playProductId;

  /// `SMS` or `CALLS`.
  final String kind;

  /// The shop turned automatic calls off itself: calls it buys wait until they are on.
  final bool switchedOff;

  int get payPaisa => pricePaisa - discountPaisa;
}

/// Extra SMS or calls, until a day.
@immutable
class CreditGrant {
  const CreditGrant({
    required this.source,
    required this.units,
    required this.remaining,
    this.expiresAt,
  });

  factory CreditGrant.fromJson(Map<String, dynamic> json) => CreditGrant(
    source: json['source'] as String? ?? '',
    units: _int(json['units']),
    remaining: _int(json['remaining']),
    expiresAt: DateTime.tryParse(
      json['expires_at'] as String? ?? '',
    )?.toLocal(),
  );

  final String source;
  final int units;
  final int remaining;
  final DateTime? expiresAt;
}

/// This month's SMS or calls.
@immutable
class CreditLine {
  const CreditLine({
    required this.sms,
    required this.metered,
    required this.used,
    required this.extra,
    required this.grants,
    this.included,
    this.remaining,
  });

  factory CreditLine.fromJson(Map<String, dynamic> json) => CreditLine(
    sms: json['kind'] == 'SMS',
    metered: json['metered'] == true,
    used: _int(json['used']),
    extra: _int(json['extra_remaining']),
    included: (json['included'] as num?)?.toInt(),
    remaining: (json['remaining'] as num?)?.toInt(),
    grants: _list(json['packs'], CreditGrant.fromJson),
  );

  final bool sms;

  /// False while SMS and calls are free: then there is nothing left to count.
  final bool metered;
  final int used;
  final int extra;
  final int? included;
  final int? remaining;
  final List<CreditGrant> grants;
}

/// `GET /billing/packs`: the credit, and what may be bought in this build.
@immutable
class PackShelf {
  const PackShelf({
    required this.available,
    required this.payWithPlay,
    required this.accounts,
    required this.packs,
    required this.credit,
    this.unavailableReason,
    this.freeUntil,
    this.notUsable = const <CreditPack>[],
  });

  factory PackShelf.fromJson(Map<String, dynamic> json) => PackShelf(
    available: json['available'] == true,
    unavailableReason: json['unavailable_reason'] as String?,
    freeUntil: DateTime.tryParse(
      json['free_until'] as String? ?? '',
    )?.toLocal(),
    payWithPlay: json['pay_with'] == 'PLAY',
    accounts: _list(json['accounts'], ReceivingAccount.fromJson),
    packs: _list(json['packs'], CreditPack.fromJson),
    notUsable: _list(json['not_usable'], CreditPack.fromJson),
    credit: _list(json['credit'], CreditLine.fromJson),
  );

  final bool available;
  final String? unavailableReason;

  /// SMS and calls are free until this day; a pack bought before it lasts from it.
  final DateTime? freeUntil;

  /// The server decides how this build may take money (master spec §27.1).
  final bool payWithPlay;
  final List<ReceivingAccount> accounts;

  /// What this shop can buy.
  final List<CreditPack> packs;

  /// Packs of a service that does not run for this shop: explained, never sold.
  final List<CreditPack> notUsable;
  final List<CreditLine> credit;

  bool get freeNow => unavailableReason == 'FREE_NOW';

  /// Why each kind of pack is not sold to this shop, as copy keys.
  List<String> get notUsableKeys => <String>{
    for (final pack in notUsable)
      pack.kind == 'CALLS' ? 'fee.noCalls' : 'fee.noSms',
  }.toList();

  List<String> get methods =>
      <String>{for (final account in accounts) account.method}.toList();
}

/// The Pricing Book's public part (`GET /public/site-config` → `pricing`).
@immutable
class PublicPricing {
  const PublicPricing({
    required this.sellerFeeBps,
    required this.sms,
    required this.calls,
    required this.bonusSms,
    required this.bonusCalls,
    required this.bonusSmsCap,
    required this.bonusCallsCap,
    this.payoutFeeBps = 0,
    this.plans = const <Plan>[],
    this.next,
  });

  static PublicPricing? fromConfig(Map<String, dynamic> config) {
    final pricing = config['pricing'] as Map<String, dynamic>?;
    final benefits = pricing?['benefits'] as Map<String, dynamic>?;
    final bonus = pricing?['ad_bonus'] as Map<String, dynamic>?;
    if (pricing == null || benefits == null || bonus == null) return null;
    return PublicPricing(
      sellerFeeBps: _int(pricing['seller_fee_bps']),
      sms: _int(benefits['sms_segments']),
      calls: _int(benefits['auto_calls']),
      bonusSms: _int(bonus['sms_per_1000']),
      bonusCalls: _int(bonus['calls_per_1000']),
      bonusSmsCap: _int(bonus['sms_cap']),
      bonusCallsCap: _int(bonus['calls_cap']),
      payoutFeeBps: _int(pricing['payout_fee_bps']),
      plans: Plan.list(pricing['plans']),
      next: PlanNext.maybe(pricing['next']),
    );
  }

  final int sellerFeeBps;
  final int sms;
  final int calls;
  final int bonusSms;
  final int bonusCalls;
  final int bonusSmsCap;
  final int bonusCallsCap;

  /// Kept from what a creator withdraws from the ecomsbd balance; 0 from an older API.
  final int payoutFeeBps;

  /// Plans (Q3): Free and the plans on sale; empty from an older API.
  final List<Plan> plans;

  /// The version that waits for its day, for the "From {date}" banner.
  final PlanNext? next;

  /// Free's fee today: its plan's, or the top-level one.
  int get freeFeeBps =>
      plans.where((plan) => plan.free).firstOrNull?.feeBps ?? sellerFeeBps;
}

/// `1000` → `10%`, `1250` → `12.5%`.
String percentOfBps(int bps) {
  final value = bps / 100;
  return '${value == value.roundToDouble() ? value.toInt() : value}%';
}
