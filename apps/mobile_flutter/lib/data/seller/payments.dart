import 'package:dio/dio.dart' show MultipartFile;
import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../core/api/api_client.dart';
import '../market/market_v2.dart';
import '../market/money.dart' show payMethods;

/// Payments to creators as the shop sees them (`GET /market/seller-payments`), by the web's
/// rules (`apps/web/lib/seller-pay.ts`). Every field is optional.

int _int(Object? value) => (value as num?)?.toInt() ?? 0;
DateTime? _at(Object? value) =>
    value is String ? DateTime.tryParse(value) : null;

/// One payment: a week's commission or a part of a paid job.
@immutable
class PayRow {
  const PayRow({
    required this.id,
    this.week = true,
    this.hireId,
    this.title,
    this.part,
    this.orders = 0,
    this.name = '',
    this.handle,
    this.photo,
    this.payKind,
    this.amountPaisa = 0,
    this.takenOffPaisa = 0,
    this.allPaisa = 0,
    this.state = 'DUE',
    this.dueAt,
    this.daysLate = 0,
    this.trxRef,
    this.sentAt,
    this.checkUntil,
    this.confirmedAt,
    this.autoConfirmed = false,
    this.refused = false,
    this.disputeId,
    this.answerBy,
  });

  factory PayRow.fromJson(Json json) {
    final creator = jsonMap(json['creator']);
    return PayRow(
      id: '${json['id']}',
      week: json['kind'] != 'JOB',
      hireId: json['hire_id'] as String?,
      title: json['title'] as String?,
      part: json['part'] as String?,
      orders: _int(json['orders']),
      name: creator['name'] as String? ?? '',
      handle: creator['handle'] as String?,
      photo: creator['avatar_url'] as String?,
      payKind: creator['pay_to_kind'] as String?,
      amountPaisa: _int(json['amount_paisa']),
      takenOffPaisa: _int(json['taken_off_paisa']),
      allPaisa: _int(json['gross_paisa']) + _int(json['credit_paisa']),
      state: json['state'] as String? ?? 'DUE',
      dueAt: _at(json['due_at']),
      daysLate: _int(json['days_late']),
      trxRef: json['trx_ref'] as String?,
      sentAt: _at(json['sent_at']),
      checkUntil: _at(json['check_until']),
      confirmedAt: _at(json['confirmed_at']),
      autoConfirmed: json['auto_confirmed'] == true,
      refused: json['refused'] == true,
      disputeId: json['dispute_id'] as String?,
      answerBy: _at(json['answer_by']),
    );
  }

  final String id;

  /// A week's commission; else a part of a job ([hireId], [title], [part]).
  final bool week;
  final String? hireId;
  final String? title;
  final String? part;
  final int orders;
  final String name;
  final String? handle;
  final String? photo;

  /// `BKASH`, `NAGAD` or `BANK`; `null`: no number yet.
  final String? payKind;
  final int amountPaisa;
  final int takenOffPaisa;
  final int allPaisa;
  final String state;
  final DateTime? dueAt;
  final int daysLate;
  final String? trxRef;
  final DateTime? sentAt;
  final DateTime? checkUntil;
  final DateTime? confirmedAt;
  final bool autoConfirmed;
  final bool refused;

  /// They say it did not come: where both sides write, and until when the shop answers.
  final String? disputeId;
  final DateTime? answerBy;

  String get firstName => firstNameOf(name);
}

/// Where one payment stands.
enum PayState { due, late, sent, got, refused, noNumber, cameBack }

PayState payState(PayRow row) {
  if (row.state == 'GOT') return PayState.got;
  if (row.state == 'SENT') return PayState.sent;
  // A job's payment that did not come is to pay again.
  if (row.state == 'REFUSED' || row.refused) return PayState.refused;
  if (row.payKind == null) return PayState.noNumber;
  if (row.daysLate > 0) return PayState.late;
  return row.takenOffPaisa > 0 ? PayState.cameBack : PayState.due;
}

@immutable
class PaySay {
  const PaySay({required this.t, required this.money, required this.day});

  final Tr t;
  final String Function(int paisa) money;

  /// "2 January".
  final String Function(DateTime at) day;
}

typedef PayWords = ({PayState state, String title, String line});

/// Whose money this is and what happens next, for one payment.
PayWords payWords(PayRow row, PaySay say) {
  final t = say.t;
  final state = payState(row);
  final name = row.firstName;
  Map<String, Object?> on(DateTime at) => <String, Object?>{
    'name': name,
    'day': say.day(at),
  };
  final due = row.dueAt == null
      ? ''
      : t('s.pay.on.due', <String, Object?>{'day': say.day(row.dueAt!)});
  final late = t('s.pay.late', <String, Object?>{'n': row.daysLate});
  final line = switch (state) {
    PayState.due => due,
    // Only a week's commission stops new creators; a job's payment does not.
    PayState.late => '$late. ${row.week ? t('s.pay.on.lateStops') : ''}',
    PayState.sent =>
      row.checkUntil != null
          ? t('s.pay.on.sent', on(row.checkUntil!))
          : t('s.pay.on.sentJob', <String, Object?>{'name': name}),
    PayState.got =>
      row.confirmedAt == null
          ? ''
          : t(
              row.autoConfirmed ? 's.pay.on.gotAuto' : 's.pay.on.got',
              on(row.confirmedAt!),
            ),
    PayState.refused =>
      !row.week
          ? t('s.pay.on.refusedJob', <String, Object?>{'name': name})
          : row.answerBy == null
          ? t('s.pay.on.refusedLater')
          : t('s.pay.on.refused', on(row.answerBy!)),
    PayState.noNumber =>
      '${t('s.pay.on.nonumber', <String, Object?>{'name': name})} '
          '${row.daysLate > 0 ? '$late.' : due}',
    PayState.cameBack => '$due ${takenOff(row, say)}',
  };
  final is_ = switch (state) {
    PayState.sent => 'sent',
    PayState.got => 'got',
    PayState.refused => 'refused',
    _ => 'due',
  };
  return (
    state: state,
    title: t('s.pay.is.$is_', <String, Object?>{'name': name}),
    line: line.trim(),
  );
}

/// "৳600 minus ৳120 …", or nothing when nothing was taken off.
String takenOff(PayRow row, PaySay say) => row.takenOffPaisa <= 0
    ? ''
    : say.t('s.pay.takenOff', <String, Object?>{
        'all': say.money(row.allPaisa),
        'off': say.money(row.takenOffPaisa),
      });

@immutable
class OwedGroup {
  const OwedGroup({
    this.count = 0,
    this.amountPaisa = 0,
    this.dueAt,
    this.daysLate = 0,
  });

  factory OwedGroup.fromJson(Json json) => OwedGroup(
    count: _int(json['count']),
    amountPaisa: _int(json['amount_paisa']),
    dueAt: _at(json['due_at']),
    daysLate: _int(json['days_late']),
  );

  final int count;
  final int amountPaisa;
  final DateTime? dueAt;
  final int daysLate;
}

@immutable
class PaidWeeks {
  const PaidWeeks({
    this.weeks = const <int>[],
    this.monthPaisa = 0,
    this.totalPaisa = 0,
  });

  factory PaidWeeks.fromJson(Json json) => PaidWeeks(
    weeks: <int>[
      for (final row in jsonRows(json['weeks'])) _int(row['amount_paisa']),
    ],
    monthPaisa: _int(json['month_paisa']),
    totalPaisa: _int(json['total_paisa']),
  );

  final List<int> weeks;
  final int monthPaisa;
  final int totalPaisa;
}

@immutable
class SellerPayments {
  const SellerPayments({
    this.late = const OwedGroup(),
    this.due = const OwedGroup(),
    this.toPay = const <PayRow>[],
    this.problems = const <PayRow>[],
    this.billMonth,
    this.billPaisa = 0,
    this.billState = 'OPEN',
    this.billDueAt,
    this.billDaysLate = 0,
    this.runningMonth,
    this.runningPaisa = 0,
    this.runningComesAt,
    this.runningDueDays = 0,
    this.feeBps = 0,
    this.plan = '',
    this.nextListAt,
    this.paid = const PaidWeeks(),
    this.heldPaisa = 0,
  });

  factory SellerPayments.fromJson(Json json) {
    final bill = jsonMap(json['fee_invoice']);
    final running = jsonMap(json['running']);
    final fee = jsonMap(json['fee']);
    List<PayRow> rows(String key) => <PayRow>[
      for (final row in jsonRows(json[key])) PayRow.fromJson(row),
    ];
    return SellerPayments(
      late: OwedGroup.fromJson(jsonMap(json['late'])),
      due: OwedGroup.fromJson(jsonMap(json['due'])),
      toPay: rows('to_pay'),
      problems: rows('problems'),
      billMonth: bill['month'] as String?,
      billPaisa: _int(bill['amount_paisa']),
      billState: bill['state'] as String? ?? 'OPEN',
      billDueAt: _at(bill['due_at']),
      billDaysLate: _int(bill['days_late']),
      runningMonth: running['month'] as String?,
      runningPaisa: _int(running['amount_paisa']),
      runningComesAt: _at(running['comes_at']),
      runningDueDays: _int(running['due_days']),
      feeBps: _int(fee['bps']),
      plan: fee['plan'] as String? ?? '',
      nextListAt: _at(json['next_list_at']),
      paid: PaidWeeks.fromJson(jsonMap(json['paid'])),
      heldPaisa: json['settlement_mode'] == 'ESCROW'
          ? _int(jsonMap(json['wallet'])['reserved_paisa'])
          : 0,
    );
  }

  final OwedGroup late;
  final OwedGroup due;
  final List<PayRow> toPay;
  final List<PayRow> problems;

  /// The ecomsbd bill that waits; `null`: none.
  final String? billMonth;
  final int billPaisa;
  final String billState;
  final DateTime? billDueAt;
  final int billDaysLate;

  /// The month that still runs.
  final String? runningMonth;
  final int runningPaisa;
  final DateTime? runningComesAt;
  final int runningDueDays;
  final int feeBps;
  final String plan;
  final DateTime? nextListAt;
  final PaidWeeks paid;

  /// Paid to ecomsbd first, for the shop's jobs.
  final int heldPaisa;

  int get owedPaisa => late.amountPaisa + due.amountPaisa;
}

/// Why new creators cannot join: late weekly payments, a late ecomsbd bill, or both.
typedef Block = ({List<PayRow> rows, int paisa, int billPaisa});

/// [without]: as it stands once that payment is marked as sent.
Block? blockedBy(SellerPayments data, {String? without}) {
  final rows = data.toPay
      .where((row) => row.week && row.daysLate > 0 && row.id != without)
      .toList();
  final bill = data.billMonth != null && data.billDaysLate > 0
      ? data.billPaisa
      : 0;
  if (rows.isEmpty && bill == 0) return null;
  return (
    rows: rows,
    paisa: rows.fold(0, (sum, row) => sum + row.amountPaisa),
    billPaisa: bill,
  );
}

String blockWords(Block block, PaySay say) {
  final t = say.t;
  final sum = say.money(block.paisa);
  final pay = switch (block.rows.length) {
    0 => null,
    1 => t('s.pay.until.one', <String, Object?>{
      'name': block.rows.first.firstName,
      'sum': sum,
    }),
    final n => t('s.pay.until.many', <String, Object?>{'n': n, 'sum': sum}),
  };
  final bill = block.billPaisa == 0
      ? null
      : t('s.pay.until.bill', <String, Object?>{
          'sum': say.money(block.billPaisa),
        });
  return t('s.pay.blocked', <String, Object?>{
    'until': pay != null && bill != null
        ? t('s.pay.until.both', <String, Object?>{'pay': pay, 'bill': bill})
        : pay ?? bill ?? '',
  });
}

/// The one to offer after "I sent it": the oldest that can be paid.
PayRow? nextToPay(List<PayRow> rows, String paid) =>
    rows.where((row) => row.id != paid && row.payKind != null).firstOrNull;

// ---------------------------------------------------------------- the reference ---

final RegExp _wallet = RegExp(r'^[A-Z0-9]{8,12}$');
final RegExp _bank = RegExp(r'^[A-Z0-9][A-Z0-9-]{3,29}$');

String plainDigits(String text) => text.replaceAllMapped(
  RegExp('[০-৯]'),
  (m) => '${'০১২৩৪৫৬৭৮৯'.indexOf(m[0]!)}',
);

/// What a person typed or pasted: Bangla digits, small letters and spaces are fine.
String trxText(String method, String raw) {
  final text = plainDigits(raw).toUpperCase();
  final (keep, most) = method == 'BANK'
      ? (RegExp('[^A-Z0-9-]'), 30)
      : (RegExp('[^A-Z0-9]'), 12);
  final clean = text.replaceAll(keep, '');
  return clean.length > most ? clean.substring(0, most) : clean;
}

/// Cash has no reference.
bool trxOk(String method, String text) =>
    method == 'CASH' || (method == 'BANK' ? _bank : _wallet).hasMatch(text);

/// `hint`, `ok`, `wrong` or `wrongBank`: the sentence under the field.
String trxNote(String method, String text) {
  if (text.isEmpty) return 'hint';
  if (trxOk(method, text)) return 'ok';
  return method == 'BANK' ? 'wrongBank' : 'wrong';
}

/// "01800000412" as it is read out: "01800 000 412". Anything else stays as it is.
String phoneText(String number) => RegExp(r'^01\d{9}$').hasMatch(number)
    ? '${number.substring(0, 5)} ${number.substring(5, 8)} ${number.substring(8)}'
    : number;

/// Written for the creator: "bKash 72MX4K9P"; the column holds 40 characters.
String referenceOf(String method, String text) {
  final line = <String>[
    payMethods[method] ?? method,
    if (method != 'CASH' && text.isNotEmpty) text,
  ].join(' ');
  return line.length > 40 ? line.substring(0, 40) : line;
}

// --------------------------------------------------------------------- the reads ---

class SellerPayRepository {
  const SellerPayRepository(this._api);

  final ApiClient _api;

  Future<SellerPayments> first() async =>
      SellerPayments.fromJson(await _api.get('/market/seller-payments'));

  /// What was sent, the newest first.
  Future<({List<PayRow> rows, String? next})> sent({String? cursor}) async {
    final json = await _api.get(
      '/market/seller-payments/sent',
      query: <String, dynamic>{'cursor': ?cursor},
    );
    return (
      rows: <PayRow>[
        for (final row in jsonRows(json['items'])) PayRow.fromJson(row),
      ],
      next: json['next_cursor'] as String?,
    );
  }

  Future<PayRow> one(String id) async =>
      PayRow.fromJson(await _api.get('/market/seller-payments/$id'));

  /// The full number is asked only when it is needed to pay ([toPay]); the API logs each
  /// look (D17).
  Future<Json> detail(PayRow row, {required bool toPay}) => row.week
      ? _api.get(
          '/market/statements/${row.id}',
          query: <String, dynamic>{if (!toPay) 'number': false},
        )
      : _api.get('/hires/${row.hireId}');

  /// [change]: another TrxID for what was already marked as sent.
  Future<void> markPaid(PayRow row, String? reference, {bool change = false}) =>
      _api.post(
        row.week
            ? '/market/statements/${row.id}/mark-paid'
            : '/hires/${row.hireId}/milestones/${row.id}/paid',
        body: <String, dynamic>{
          'trx_ref': reference,
          if (change) 'change': true,
        },
      );

  /// What both sides wrote about a payment that did not come, the oldest first.
  Future<List<PayWord>> words(String disputeId) async => <PayWord>[
    for (final row in jsonRows(
      (await _api.get('/market/disputes/$disputeId'))['events'],
    ))
      if (row['body'] case final String body when body.isNotEmpty)
        (mine: row['mine'] == true, side: '${row['actor_side']}', body: body),
  ];

  Future<void> answer(String disputeId, String words) => _api.post(
    '/market/disputes/$disputeId/events',
    body: <String, dynamic>{'action': 'RESPOND', 'body': words},
  );

  /// The screenshot of the payment, for a week's commission.
  Future<void> proof(String id, List<int> bytes, String name) => _api.postForm(
    '/market/statements/$id/proof',
    fields: <String, dynamic>{
      'image': MultipartFile.fromBytes(bytes, filename: name),
    },
  );
}

typedef PayWord = ({bool mine, String side, String body});

final payWordsProvider = FutureProvider.autoDispose
    .family<List<PayWord>, String>(
      (ref, id) => ref.watch(sellerPayRepositoryProvider).words(id),
    );

final sellerPayRepositoryProvider = Provider<SellerPayRepository>(
  (ref) => SellerPayRepository(ref.watch(apiClientProvider)),
);

final sellerPaymentsProvider = FutureProvider.autoDispose<SellerPayments>(
  (ref) => ref.watch(sellerPayRepositoryProvider).first(),
);

/// One payment by its link, also one that is not on the first screen.
final payRowProvider = FutureProvider.autoDispose.family<PayRow, String>(
  (ref, id) => ref.watch(sellerPayRepositoryProvider).one(id),
);

typedef PayLook = ({String id, String? hireId, bool toPay});

final payDetailProvider = FutureProvider.autoDispose.family<Json, PayLook>(
  (ref, look) => ref
      .watch(sellerPayRepositoryProvider)
      .detail(
        PayRow(id: look.id, week: look.hireId == null, hireId: look.hireId),
        toPay: look.toPay,
      ),
);
