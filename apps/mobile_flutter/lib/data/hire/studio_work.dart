import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../market/market_v2.dart' show inDhaka;
import 'work.dart';

/// My work and the chat's header (Creator Studio final): where a hire stands on its five
/// steps, what is due, the one thing to do, and answers that fit. The rules are the web's
/// (`apps/web/lib/studio-work.ts`).

const List<String> workSteps = <String>[
  'hired',
  'draft',
  'check',
  'post',
  'paid',
];

/// The format a creator hands over as files instead of posting it.
const String _files = 'UGC_ASSET';
const Set<String> _ended = <String>{
  'SETTLED',
  'RESOLVED',
  'DECLINED',
  'EXPIRED',
  'CANCELLED',
};

/// How many steps are behind; the next one is where it stands (5: all done). `null`: no job
/// yet, or any more.
int? workAt(String state) => switch (state) {
  'ACCEPTED' => 0,
  'FUNDED' || 'CONFIRMED' || 'IN_PROGRESS' || 'REVISION_REQUESTED' => 1,
  'DRAFT_SUBMITTED' => 2,
  'DRAFT_APPROVED' => 3,
  'PUBLISHED' || 'MEASURING' || 'DISPUTED' => 4,
  'SETTLED' || 'RESOLVED' => 5,
  _ => null,
};

@immutable
class WorkNow {
  const WorkNow(this.line, {this.due, this.act = 'open', this.mine = false});

  /// The sentence under the steps: the end of `wk.l.*`.
  final String line;

  /// The day in that sentence, when it has one.
  final DateTime? due;

  /// The one button: the end of `wk.do.*`; [mine] when the creator has to act.
  final String act;
  final bool mine;
}

WorkNow workNow(HireRow hire, DateTime now) {
  DateTime? at(String key) => DateTime.tryParse('${hire.json[key]}');
  final files = hire.format == _files;
  final delivered = hire.json['deliverable_state'];
  switch (hire.state) {
    case 'OFFERED':
      return WorkNow('offer', due: at('respond_by'), act: 'offer', mine: true);
    case 'ACCEPTED':
      return hire.held && at('fund_by') != null
          ? WorkNow('fund', due: at('fund_by'))
          : const WorkNow('start');
    case 'FUNDED' || 'CONFIRMED' || 'IN_PROGRESS':
      final due = at('draft_due_at');
      return WorkNow(
        due != null && due.isBefore(now) ? 'draftLate' : 'draft',
        due: due,
        act: 'draft',
        mine: true,
      );
    case 'REVISION_REQUESTED':
      return const WorkNow('change', act: 'draft', mine: true);
    case 'DRAFT_SUBMITTED':
      return WorkNow('watching', due: at('review_due_at'), act: 'seeDraft');
    case 'DRAFT_APPROVED':
      if (files && delivered == 'FILES_DELIVERED') {
        return const WorkNow('filesDone');
      }
      final due = at('publish_due_at') ?? at('publish_by');
      if (files) return WorkNow('files', due: due, act: 'files', mine: true);
      return WorkNow(
        due != null && due.isBefore(now) ? 'postLate' : 'post',
        due: due,
        act: 'post',
        mine: true,
      );
    case 'PUBLISHED' when delivered == 'FIX_NEEDED':
      return const WorkNow('fix', act: 'fix', mine: true);
    case 'PUBLISHED' || 'MEASURING':
      return const WorkNow('live');
    case 'DISPUTED':
      return const WorkNow('dispute');
    case 'SETTLED' || 'RESOLVED':
      return const WorkNow('done');
    default:
      return const WorkNow('ended');
  }
}

/// A new offer, a running job, an ended one. The creator's turn first, then the nearest day.
({List<HireRow> offers, List<HireRow> running, List<HireRow> ended}) sortHires(
  List<HireRow> hires,
  DateTime now,
) {
  (int, int) rank(HireRow hire) {
    final next = workNow(hire, now);
    return (
      next.mine ? 0 : 1,
      next.due?.millisecondsSinceEpoch ?? 8640000000000000,
    );
  }

  final running = <HireRow>[
    for (final hire in hires)
      if (hire.state != 'OFFERED' && !_ended.contains(hire.state)) hire,
  ];
  running.sort((a, b) {
    final (one, other) = (rank(a), rank(b));
    return one.$1 != other.$1
        ? one.$1.compareTo(other.$1)
        : one.$2.compareTo(other.$2);
  });
  return (
    offers: <HireRow>[
      for (final hire in hires)
        if (hire.state == 'OFFERED') hire,
    ],
    running: running,
    ended: <HireRow>[
      for (final hire in hires)
        if (_ended.contains(hire.state)) hire,
    ],
  );
}

/// A day as people say it, by the calendar in Dhaka: late, today, tomorrow, on.
String dueDay(DateTime at, DateTime now) {
  DateTime day(DateTime time) {
    final there = inDhaka(time);
    return DateTime.utc(there.year, there.month, there.day);
  }

  final days = day(at).difference(day(now)).inDays;
  if (days == 0) return 'today';
  if (days < 0) return 'late';
  return days == 1 ? 'tomorrow' : 'on';
}

/// How many short answers fit a chat, and which. They only fill the box: nothing is sent
/// before Send.
const Map<String, int> quickAnswers = <String, int>{
  'offer': 2,
  'start': 2,
  'draft': 2,
  'change': 2,
  'check': 2,
  'post': 2,
  'paid': 2,
  'deal': 2,
  'ask': 3,
};

/// The set for a hire's [state] (`null`: the chat is about a deal, or about none).
String? answersFor(String? state, {required bool contract}) {
  if (state == null) return contract ? 'deal' : 'ask';
  if (state == 'OFFERED') return 'offer';
  if (state == 'REVISION_REQUESTED') return 'change';
  return switch (workAt(state)) {
    0 => 'start',
    1 => 'draft',
    2 => 'check',
    3 => 'post',
    4 => 'paid',
    _ => null,
  };
}

/// What this creator offered on paid campaigns (`/opportunities/bids/mine`).
final myBidsProvider = FutureProvider.autoDispose<List<Json>>((ref) async {
  final answer = await ref
      .watch(apiClientProvider)
      .get('/opportunities/bids/mine');
  return <Json>[
    for (final row in answer['items'] as List<dynamic>? ?? const <dynamic>[])
      row as Json,
  ];
});

/// Whether the creator takes new work, and how many jobs at once.
final hireSettingsProvider = FutureProvider.autoDispose<Json>(
  (ref) => ref.watch(apiClientProvider).get('/hire-settings'),
);

/// One hire, for the chat that is about it.
final chatHireProvider = FutureProvider.autoDispose.family<HireRow, String>(
  (ref, id) => ref.watch(hireWorkRepositoryProvider).hire(id),
);
