import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../hire/deliver.dart' show fileFormats;
import '../hire/work.dart';
import '../market/market_v2.dart' show jsonRows;

/// The shop's paid jobs, products and requests: the same rules as the web's
/// `lib/seller-jobs.ts` and `lib/seller-work.ts`.

const List<String> jobSteps = <String>[
  'offer',
  'making',
  'review',
  'posting',
  'pay',
];

/// The payment to the creator the shop makes itself; it waits for the shop (`due`), or for
/// their "it came".
typedef Owed = ({bool advance, int amountPaisa, bool due, DateTime? dueAt});

/// What the API's list says to a shop; the newer parts are absent on an older API.
extension SellerHire on HireRow {
  Owed? get owed {
    final row = json['owed'];
    return row is Json
        ? (
            advance: row['kind'] == 'ADVANCE',
            amountPaisa: (row['amount_paisa'] as num?)?.toInt() ?? 0,
            due: row['state'] == 'DUE',
            dueAt: _at(row['due_at']),
          )
        : null;
  }

  DateTime? _at(Object? value) =>
      value is String ? DateTime.tryParse(value) : null;
  DateTime? when(String key) => _at(json[key]);
  String? get threadId => json['thread_id'] as String?;
  Json get other => json['counterpart'] as Json? ?? const <String, dynamic>{};
  String? get photo => other['avatar_url'] as String?;
  String? get handle => other['handle'] as String?;
  String get firstName => counterpart.trim().split(RegExp(r'\s+')).first;
  String? get deliverableState => json['deliverable_state'] as String?;
}

@immutable
class JobNow {
  const JobNow(
    this.at,
    this.line, {
    this.due,
    this.act = 'message',
    this.mine = false,
  });

  /// The step it is on; 5: all done; `null`: it never became a job, or was called off.
  final int? at;
  final String line;

  /// The day in that sentence, when it has one.
  final DateTime? due;

  /// open, fund, message, watch, check or pay.
  final String act;

  /// The shop has to act: the strong button.
  final bool mine;

  bool get over => at == null || at == 5;
}

JobNow jobNow(HireRow hire, DateTime now) {
  bool late(DateTime? at) => at != null && at.isBefore(now);
  JobNow turn(int at, String line, DateTime? due, String act) =>
      JobNow(at, line, due: due, act: act, mine: true);
  final owed = hire.owed;
  // Money the shop owes comes before everything else, also on a job that was called off.
  if (owed != null && owed.due) {
    return owed.advance
        ? turn(0, 'advance', owed.dueAt, 'pay')
        : turn(4, late(owed.dueAt) ? 'payLate' : 'pay', owed.dueAt, 'pay');
  }
  final confirm = hire.when('seller_confirm_due_at');
  switch (hire.state) {
    case 'OFFERED':
      return JobNow(0, 'offer', due: hire.when('respond_by'), act: 'open');
    case 'ACCEPTED':
      if (hire.held) return turn(0, 'fund', hire.when('fund_by'), 'fund');
      return owed != null
          ? const JobNow(0, 'advanceSent')
          : const JobNow(1, 'start');
    case 'FUNDED' || 'CONFIRMED' || 'IN_PROGRESS':
      final due = hire.when('draft_due_at');
      return JobNow(1, late(due) ? 'draftLate' : 'draft', due: due);
    case 'REVISION_REQUESTED':
      return const JobNow(1, 'change');
    case 'DRAFT_SUBMITTED':
      return turn(2, 'review', hire.when('review_due_at'), 'watch');
    case 'DRAFT_APPROVED':
      if (hire.deliverableState == 'FILES_DELIVERED') {
        return const JobNow(3, 'filesIn', act: 'open');
      }
      final due = hire.when('publish_due_at') ?? hire.when('publish_by');
      return JobNow(
        3,
        fileFormats.contains(hire.format)
            ? 'files'
            : due == null
            ? 'postSoon'
            : late(due)
            ? 'postLate'
            : 'post',
        due: due,
      );
    case 'PUBLISHED':
      if (hire.deliverableState == 'FIX_NEEDED') return const JobNow(3, 'fix');
      return confirm != null
          ? turn(3, 'check', confirm, 'check')
          : const JobNow(3, 'live', act: 'open');
    case 'MEASURING':
      return confirm != null
          ? turn(4, 'check', confirm, 'check')
          : hire.when('settles_at') == null || hire.held
          ? const JobNow(4, 'count', act: 'open')
          // A shop that pays itself should know when.
          : JobNow(4, 'countTo', due: hire.when('settles_at'), act: 'open');
    case 'DISPUTED':
      return const JobNow(4, 'dispute', act: 'open');
    case 'SETTLED' || 'RESOLVED':
      return owed != null
          ? const JobNow(4, 'paySent', act: 'open')
          : const JobNow(5, 'done', act: 'open');
    case 'DECLINED':
      return const JobNow(null, 'declined', act: 'open');
    case 'EXPIRED':
      return const JobNow(null, 'expired', act: 'open');
    default:
      return owed != null
          ? const JobNow(4, 'paySent', act: 'open')
          : const JobNow(null, 'cancelled', act: 'open');
  }
}

typedef SellerJob = ({HireRow hire, JobNow now});

/// Running jobs, the shop's turn first and then by the day; what is over by itself.
({List<SellerJob> running, List<SellerJob> finished}) sortJobs(
  List<HireRow> hires,
  DateTime now,
) {
  final jobs = <SellerJob>[
    for (final hire in hires) (hire: hire, now: jobNow(hire, now)),
  ];
  final running = <SellerJob>[
    for (final job in jobs)
      if (!job.now.over) job,
  ];
  final order = <SellerJob, int>{
    for (final (i, job) in running.indexed) job: i,
  };
  int rank(SellerJob job) => job.now.mine ? 0 : 1;
  final last = DateTime(9999);
  running.sort((a, b) {
    final byRank = rank(a).compareTo(rank(b));
    if (byRank != 0) return byRank;
    final byDay = (a.now.due ?? last).compareTo(b.now.due ?? last);
    return byDay != 0 ? byDay : order[a]!.compareTo(order[b]!);
  });
  return (
    running: running,
    finished: <SellerJob>[
      for (final job in jobs)
        if (job.now.over) job,
    ],
  );
}

// ------------------------------------------------------------------- the draft ---

@immutable
class DraftNote {
  const DraftNote({
    required this.id,
    required this.round,
    required this.body,
    required this.mine,
    required this.at,
    this.seconds,
  });

  factory DraftNote.fromJson(Json json) => DraftNote(
    id: '${json['id']}',
    round: (json['round'] as num?)?.toInt() ?? 1,
    seconds: (json['at_seconds'] as num?)?.toInt(),
    body: json['body'] as String? ?? '',
    mine: json['side'] == 'SELLER',
    at: '${json['created_at'] ?? ''}',
  );

  final String id;
  final int round;
  final int? seconds;
  final String body;

  /// Written by the shop.
  final bool mine;
  final String at;
}

/// The notes of the draft on screen, in the order of the video.
List<DraftNote> notesOf(List<DraftNote> notes, int round) =>
    notes.where((note) => note.round == round).toList()..sort((a, b) {
      final byTime = (a.seconds ?? 1 << 30).compareTo(b.seconds ?? 1 << 30);
      return byTime != 0 ? byTime : a.at.compareTo(b.at);
    });

/// "0:12".
String clockText(int seconds) =>
    '${seconds ~/ 60}:${(seconds % 60).toString().padLeft(2, '0')}';

/// Seconds from "0:12", "12" or "১:০৫"; `null` for anything else.
int? secondsOf(String text) {
  final match = RegExp(r'^(?:(\d{1,2}):)?(\d{1,3})$').firstMatch(text.trim());
  if (match == null) return null;
  final seconds = int.parse(match[2]!);
  if (match[1] != null && seconds > 59) return null;
  return int.parse(match[1] ?? '0') * 60 + seconds;
}

/// The words that go with "Ask for changes": the notes, then what was typed.
String changeText(List<DraftNote> notes, String typed) {
  final text = <String>[
    for (final note in notes)
      if (note.mine)
        note.seconds == null
            ? note.body
            : '${clockText(note.seconds!)} ${note.body}',
    if (typed.trim().isNotEmpty) typed.trim(),
  ].join('\n');
  return text.length > 1000 ? text.substring(0, 1000) : text;
}

/// What the shop asked for, one line each; it only helps to remember (D13).
List<String> askedFor(
  Object? brief, {
  required String Function(String what) not,
  String? paid,
}) {
  final text = briefText(brief);
  return <String>{
    ...?text?.lines,
    ...?text?.dos,
    ...?text?.donts.map(not),
    ?paid,
  }.take(12).toList();
}

/// A draft's link as something a phone can play: YouTube's own picture and app, or the file.
({String? youtube, bool file}) playable(String? url) {
  final at = url == null ? null : Uri.tryParse(url);
  if (at == null || at.scheme != 'https') return (youtube: null, file: false);
  final host = at.host.replaceFirst(RegExp(r'^(www|m)\.'), '');
  final parts = at.pathSegments;
  final id = switch (host) {
    'youtu.be' => parts.firstOrNull,
    'youtube.com' =>
      at.queryParameters['v'] ??
          (parts.length > 1 &&
                  const <String>{'shorts', 'embed', 'live'}.contains(parts[0])
              ? parts[1]
              : null),
    _ => null,
  };
  return (
    youtube: id != null && RegExp(r'^[A-Za-z0-9_-]{11}$').hasMatch(id)
        ? id
        : null,
    file: RegExp(r'\.(mp4|webm|mov)$', caseSensitive: false).hasMatch(at.path),
  );
}

// -------------------------------------------------------------------- products ---

/// Few enough left that creators may sell what the shop no longer has.
const int lowStock = 5;

/// One word for a product in the list: a live one that runs out says that first.
String productState(Json listing) {
  final status = listing['status'] as String? ?? 'DRAFT';
  if (status != 'ACTIVE') {
    return const <String, String>{
          'PAUSED': 'paused',
          'PENDING_REVIEW': 'review',
          'REJECTED': 'rejected',
          'ENDED': 'ended',
        }[status] ??
        'draft';
  }
  final left = ((listing['results'] as Json?)?['stock'] as num?)?.toInt();
  if (left == null || left > lowStock) return 'on';
  return left > 0 ? 'low' : 'out';
}

/// Live products first, then the ones that need a hand, the ended ones last.
List<Json> sortProducts(List<Json> listings) {
  const order = <String>[
    'ACTIVE',
    'REJECTED',
    'PENDING_REVIEW',
    'DRAFT',
    'PAUSED',
    'ENDED',
  ];
  return <Json>[
    for (final status in order)
      for (final row in listings)
        if (row['status'] == status) row,
  ];
}

final sellerProductsProvider = FutureProvider.autoDispose<List<Json>>(
  (ref) async => sortProducts(
    jsonRows(
      (await ref
          .watch(apiClientProvider)
          .get(
            '/market/listings',
            query: <String, dynamic>{'results': true},
          ))['items'],
    ),
  ),
);

/// Who wants to sell, a sample, or an order somebody says they brought.
final sellerAsksProvider = FutureProvider.autoDispose
    .family<List<Json>, String>((ref, path) async {
      final parts = path.split('?state=');
      return jsonRows(
        (await ref
            .watch(apiClientProvider)
            .get(
              '/market/${parts.first}',
              query: <String, dynamic>{'state': ?parts.elementAtOrNull(1)},
            ))['items'],
      );
    });

const String openRequests = 'applications?state=PENDING';
const String openSamples = 'sample-requests?state=PENDING';
const String openClaims = 'attribution-claims?state=PENDING';
