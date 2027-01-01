import 'package:flutter/foundation.dart';

import 'market_v2.dart' show inDhaka, inDigits;

/// Taking money out (Creator Studio final): what the card says, what the amount box takes
/// and where a withdrawal is. The rules are the web's (`apps/web/lib/withdraw.ts`); the API
/// decides every state and every sum it moves, this only turns its answer into words.

int _paisa(Object? raw) => (raw as num?)?.toInt() ?? 0;
DateTime? _at(Object? raw) => raw is String ? DateTime.tryParse(raw) : null;

/// The API's `fee_of`: amount × bps / 10000, half up, in whole paisa.
int feeOf(int amountPaisa, int bps) =>
    ((amountPaisa < 0 ? 0 : amountPaisa) * (bps < 0 ? 0 : bps) + 5000) ~/ 10000;

/// What the creator may take out, as `/market/money/summary` says it. Every field after the
/// first four is newer than the installed apps' server may be: absent means unknown.
@immutable
class CreatorBalance {
  const CreatorBalance({
    this.availablePaisa = 0,
    this.pendingPaisa = 0,
    this.owedPaisa = 0,
    this.minPaisa = 0,
    this.feeBps = 0,
    this.state,
    this.cooldownDays = 0,
    this.nextAt,
    this.methodReadyAt,
    this.paused = false,
    this.current,
  });

  factory CreatorBalance.fromJson(Map<String, dynamic> json) => CreatorBalance(
    availablePaisa: _paisa(json['available_paisa']),
    pendingPaisa: _paisa(json['payout_pending_paisa']),
    owedPaisa: _paisa(json['owed_paisa']),
    minPaisa: _paisa(json['min_payout_paisa']),
    feeBps: _paisa(json['payout_fee_bps']),
    state: json['state'] as String?,
    cooldownDays: _paisa(json['cooldown_days']),
    nextAt: _at(json['next_payout_at']),
    methodReadyAt: _at(json['method_ready_at']),
    paused: json['paused'] == true,
    current: json['current'] is Map<String, dynamic>
        ? RailOperation.fromJson(json['current'] as Map<String, dynamic>)
        : null,
  );

  final int availablePaisa;
  final int pendingPaisa;
  final int owedPaisa;
  final int minPaisa;
  final int feeBps;
  final String? state;
  final int cooldownDays;
  final DateTime? nextAt;
  final DateTime? methodReadyAt;
  final bool paused;

  /// The one on its way, or the one that failed.
  final RailOperation? current;

  bool get enough => availablePaisa > 0 && availablePaisa >= minPaisa;
}

/// One movement over the payment rail; here always a withdrawal.
@immutable
class RailOperation {
  const RailOperation({
    required this.id,
    required this.status,
    required this.amountPaisa,
    required this.createdAt,
    this.kind = 'PAYOUT',
    this.feePaisa = 0,
    this.feeBps = 0,
    int? netPaisa,
    this.destination,
    this.trxRef,
    this.note,
    this.completedAt,
  }) : netPaisa = netPaisa ?? amountPaisa - feePaisa;

  factory RailOperation.fromJson(Map<String, dynamic> json) => RailOperation(
    id: '${json['id']}',
    kind: json['kind'] as String? ?? 'PAYOUT',
    status: json['status'] as String? ?? 'REQUESTED',
    amountPaisa: _paisa(json['amount_paisa']),
    feePaisa: _paisa(json['fee_paisa']),
    feeBps: _paisa(json['fee_bps']),
    netPaisa: (json['net_paisa'] as num?)?.toInt(),
    destination: json['destination'] as String?,
    trxRef: json['trx_ref'] as String?,
    note: json['note'] as String?,
    createdAt: _at(json['created_at']) ?? DateTime.now(),
    completedAt: _at(json['completed_at']),
  );

  final String id;
  final String kind;
  final String status;
  final int amountPaisa;
  final int feePaisa;
  final int feeBps;
  final int netPaisa;
  final String? destination;
  final String? trxRef;
  final String? note;
  final DateTime createdAt;
  final DateTime? completedAt;

  bool get open => status == 'REQUESTED' || status == 'PROCESSING';
  bool get failed => status == 'FAILED';

  /// The end of `wd.state.*`.
  String get said => status == 'REQUESTED' ? 'PROCESSING' : status;
}

/// The withdrawals of `/market/rail-operations`, newest first.
List<RailOperation> withdrawalsOf(List<RailOperation> all) => <RailOperation>[
  for (final op in all)
    if (op.kind == 'PAYOUT') op,
];

const List<String> payoutStates = <String>[
  'READY',
  'BELOW_MIN',
  'COOLDOWN',
  'IN_PROGRESS',
  'NO_METHOD',
  'METHOD_WAIT',
  'FAILED',
  'NOT_VERIFIED',
];

/// The state from the API; an older server without it still gets the right button.
String stateOf(CreatorBalance balance, {required bool hasMethod}) {
  if (payoutStates.contains(balance.state)) return balance.state!;
  if (!hasMethod) return 'NO_METHOD';
  return balance.enough ? 'READY' : 'BELOW_MIN';
}

enum CardAct { withdraw, follow, method, verify }

@immutable
class CardView {
  const CardView({
    required this.state,
    required this.line,
    this.button = 'withdraw',
    this.n = 0,
    this.act,
    this.again = false,
    this.strip,
  });

  final String state;

  /// The sentence under the sum: the end of `wd.line.*`.
  final String line;

  /// The end of `wd.act.*`, and the number in "Opens in …".
  final String button;
  final int n;

  /// What the button does; `null`: it cannot be pressed.
  final CardAct? act;

  /// After a failed one the next can be asked at once.
  final bool again;

  /// Waiting days that are over, of how many.
  final ({int done, int of})? strip;
}

const int _hour = Duration.millisecondsPerHour;
const int _day = Duration.millisecondsPerDay;

/// Hours and days until a time, at least 1.
({int hours, int days}) _until(DateTime? at, DateTime now) {
  final left = at == null ? 0 : at.difference(now).inMilliseconds;
  int up(int unit) => left <= 0 ? 1 : (left / unit).ceil();
  return (hours: up(_hour), days: up(_day));
}

CardView cardView(
  CreatorBalance balance, {
  required bool hasMethod,
  required DateTime now,
}) {
  final state = stateOf(balance, hasMethod: hasMethod);
  final of = balance.cooldownDays;
  final drawn = of > 1 && of <= 14;
  switch (state) {
    case 'READY':
      // Staff stopped new withdrawals: the button stays shut, the money stays put.
      if (balance.paused) return CardView(state: state, line: 'paused');
      return CardView(
        state: state,
        line: state,
        act: CardAct.withdraw,
        strip: drawn ? (done: of, of: of) : null,
      );
    case 'COOLDOWN':
      final left = _until(balance.nextAt, now);
      final hours = left.hours <= 24;
      return CardView(
        state: state,
        line: state,
        button: hours ? 'opensHours' : 'opensDays',
        n: hours ? left.hours : left.days,
        strip: drawn ? (done: (of - left.days).clamp(0, of), of: of) : null,
      );
    case 'METHOD_WAIT':
      final left = _until(balance.methodReadyAt, now);
      final hours = left.hours <= 48;
      return CardView(
        state: state,
        line: state,
        button: hours ? 'opensHours' : 'opensDays',
        n: hours ? left.hours : left.days,
      );
    case 'IN_PROGRESS':
      return CardView(
        state: state,
        line: state,
        button: 'follow',
        act: CardAct.follow,
      );
    case 'NO_METHOD':
      return CardView(
        state: state,
        line: state,
        button: 'addMethod',
        act: CardAct.method,
      );
    case 'FAILED':
      return CardView(
        state: state,
        line: state,
        button: 'checkNumber',
        act: CardAct.method,
        again: balance.enough && !balance.paused,
      );
    case 'NOT_VERIFIED':
      return CardView(
        state: state,
        line: state,
        button: 'verify',
        act: CardAct.verify,
      );
    default:
      return CardView(state: state, line: state);
  }
}

/// "Bkash 01700••••98" (as saved) the way people write it: "bKash …", "বিকাশ …".
String? methodText(String? masked, {required bool bangla}) {
  if (masked == null || masked.isEmpty) return null;
  final named = masked.replaceFirstMapped(
    RegExp(r'^(bkash|nagad)\b', caseSensitive: false),
    (m) => m[0]!.toLowerCase() == 'bkash'
        ? (bangla ? 'বিকাশ' : 'bKash')
        : (bangla ? 'নগদ' : 'Nagad'),
  );
  return inDigits(named, bangla: bangla);
}

/// Bangla digits as plain ones; everything else as it is.
String plainDigits(String raw) => raw.replaceAllMapped(
  RegExp('[০-৯]'),
  (m) => '${'০১২৩৪৫৬৭৮৯'.indexOf(m[0]!)}',
);

/// What was typed, as plain digits: no separators, at most two decimals.
String cleanAmount(String raw) {
  final plain = plainDigits(raw).replaceAll(RegExp(r'[^\d.]'), '');
  final parts = plain.split('.');
  var taka = parts.first.replaceFirst(RegExp(r'^0+(?=\d)'), '');
  if (taka.length > 9) taka = taka.substring(0, 9);
  if (parts.length == 1) return taka;
  final rest = parts.skip(1).join();
  return '${taka.isEmpty ? '0' : taka}.${rest.length > 2 ? rest.substring(0, 2) : rest}';
}

/// Taka for the amount box: no separators, decimals only when there are some.
String amountText(int paisa) {
  final rest = paisa % 100;
  return '${paisa ~/ 100}${rest == 0 ? '' : '.${'$rest'.padLeft(2, '0')}'}';
}

/// Typed taka → paisa; `null` when it is not a sum above zero.
int? takaToPaisa(String raw) {
  final text = plainDigits(raw).replaceAll(RegExp(r'[,\s৳]'), '');
  final found = RegExp(r'^(\d{1,12})(?:\.(\d{1,2}))?$').firstMatch(text);
  if (found == null) return null;
  final paisa =
      int.parse(found[1]!) * 100 + int.parse((found[2] ?? '').padRight(2, '0'));
  return paisa > 0 ? paisa : null;
}

enum AmountCheck { ok, empty, low, high }

AmountCheck checkAmount(int? paisa, CreatorBalance balance) {
  if (paisa == null) return AmountCheck.empty;
  if (paisa > balance.availablePaisa) return AmountCheck.high;
  return paisa < balance.minPaisa ? AmountCheck.low : AmountCheck.ok;
}

/// ৳1,000 and ৳5,000 where they can be taken, then everything.
List<({int paisa, bool all})> quickPicks(CreatorBalance balance) =>
    <({int paisa, bool all})>[
      for (final paisa in const <int>[100000, 500000])
        if (paisa >= balance.minPaisa && paisa < balance.availablePaisa)
          (paisa: paisa, all: false),
      (paisa: balance.availablePaisa, all: true),
    ];

/// The sums of a `fee_changed` refusal; `null` for any other answer.
int? changedFeeBps(Map<String, dynamic>? details) =>
    details?['reason'] == 'fee_changed'
    ? (details?['fee_bps'] as num?)?.toInt()
    : null;

enum TrackState { done, now, next, failed }

/// Requested, Checked, Sending, Received; a failed one stops at Sending. The time only
/// where the API knows it.
List<({String key, TrackState state, DateTime? at})> trackSteps(
  RailOperation op,
) {
  final reached = switch (op.status) {
    'SUCCEEDED' => 4,
    'PROCESSING' || 'FAILED' => 2,
    _ => 1,
  };
  return <({String key, TrackState state, DateTime? at})>[
    for (final (i, key) in const <String>[
      'requested',
      'checked',
      'sending',
      'received',
    ].indexed)
      (
        key: key,
        state: i < reached
            ? TrackState.done
            : i > reached
            ? TrackState.next
            : op.failed
            ? TrackState.failed
            : TrackState.now,
        at: key == 'requested'
            ? op.createdAt
            : key == 'received' && op.status == 'SUCCEEDED'
            ? op.completedAt
            : null,
      ),
  ];
}

// ------------------------------------------------------------ payout method ---

const List<String> payKinds = <String>['BKASH', 'NAGAD', 'BANK'];

/// A Bangladeshi mobile number as 01XXXXXXXXX, however it was typed; `null` when it is none.
String? mobileOf(String text) {
  final digits = plainDigits(text)
      .replaceAll(RegExp(r'[\s().-]'), '')
      .replaceFirst(RegExp(r'^\+?88(?=01)'), '');
  return RegExp(r'^01[3-9]\d{8}$').hasMatch(digits) ? digits : null;
}

/// A bank account's number: 6 to 20 digits, spaces and dashes do not count.
String? accountOf(String text) {
  final digits = plainDigits(text).replaceAll(RegExp(r'[\s-]'), '');
  return RegExp(r'^\d{6,20}$').hasMatch(digits) ? digits : null;
}

/// The fields that are not right yet, in the order they stand on the page.
List<String> payProblems(String kind, Map<String, String> form) {
  String of(String key) => (form[key] ?? '').trim();
  return <String>[
    if (kind != 'BANK' && mobileOf(of('number')) == null) 'number',
    if (kind == 'BANK' && of('bank_name').isEmpty) 'bank_name',
    if (kind == 'BANK' && accountOf(of('account_number')) == null)
      'account_number',
    if (of('account_name').isEmpty) 'account_name',
  ];
}

/// What is sent: only the fields of the chosen kind, numbers in plain digits.
Map<String, dynamic> payBody(String kind, Map<String, String> form) {
  String of(String key) => (form[key] ?? '').trim();
  return kind == 'BANK'
      ? <String, dynamic>{
          'kind': kind,
          'bank_name': of('bank_name'),
          'branch': of('branch').isEmpty ? null : of('branch'),
          'account_name': of('account_name'),
          'account_number': accountOf(of('account_number')),
        }
      : <String, dynamic>{
          'kind': kind,
          'number': mobileOf(of('number')),
          'account_name': of('account_name'),
        };
}

/// Two names of one person: capitals, spaces and dots do not count.
bool sameName(String one, String other) {
  String plain(String name) =>
      name.toLowerCase().replaceAll(RegExp(r'[\s.]'), '');
  return plain(one).isNotEmpty && plain(one) == plain(other);
}

/// The Dhaka day of [at], for grouping.
String dayKey(DateTime at) => inDhaka(at).toIso8601String().substring(0, 10);
