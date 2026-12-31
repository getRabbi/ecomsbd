import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../hire/work.dart' show HireRow;
import '../market/deals.dart';
import '../market/market_v2.dart' show Json, jsonMap, jsonRows;
import 'jobs.dart';

/// Messages, the rules of the web's `lib/seller-chat.ts`.

/// `GET /market/threads/{id}/work`: what the two do together now.
@immutable
class ChatWork {
  const ChatWork(this.json);

  final Json json;

  List<HireRow> get jobs => <HireRow>[
    for (final row in jsonRows(json['jobs'])) HireRow(row),
  ];
  int get products => _n('products');
  int get days => _n('days');
  int get delivered => _n('delivered');

  /// The next money for this creator; `null` when nothing waits.
  ({int amountPaisa, DateTime? dueAt, int daysLate})? get payment {
    if (json['payment'] == null) return null;
    final row = jsonMap(json['payment']);
    return (
      amountPaisa: (row['amount_paisa'] as num?)?.toInt() ?? 0,
      dueAt: DateTime.tryParse('${row['due_at']}'),
      daysLate: (row['days_late'] as num?)?.toInt() ?? 0,
    );
  }

  int _n(String key) => (json[key] as num?)?.toInt() ?? 0;

  /// The video that waits for this shop's answer.
  HireRow? draft(DateTime now) =>
      jobs.where((job) => jobNow(job, now).line == 'review').firstOrNull;
}

final chatWorkProvider = FutureProvider.autoDispose.family<ChatWork, String>(
  (ref, id) async => ChatWork(
    await ref.watch(apiClientProvider).get('/market/threads/$id/work'),
  ),
);

/// How many short answers each set has.
const int quickAnswers = 3;

/// The short answers that fit a chat, by what the two do together now.
String quickFor(JobNow? stand, {required bool sells}) {
  if (stand?.line == 'review') return 'watch';
  final at = stand?.at;
  if (at != null && at < 4) return 'making';
  return sells ? 'sells' : 'new';
}

/// Chats by a creator's name, handle, what it is about or the last words.
List<ThreadSummary> findChats(List<ThreadSummary> rows, String text) {
  final want = text.trim().toLowerCase().replaceFirst(RegExp('^@'), '');
  if (want.isEmpty) return rows;
  return <ThreadSummary>[
    for (final row in rows)
      if (<String?>[
        row.counterpart.name,
        row.counterpart.handle,
        row.subject,
        row.listing['title_en'] as String?,
        row.listing['title_bn'] as String?,
        row.lastBody,
      ].any((part) => part?.toLowerCase().contains(want) ?? false))
        row,
  ];
}

/// The newest chat with this creator; the list comes newest first.
String? chatWith(List<ThreadSummary> rows, String handle) {
  final want = handle.replaceFirst(RegExp('^@'), '').toLowerCase();
  return rows
      .where((row) => row.counterpart.handle?.toLowerCase() == want)
      .firstOrNull
      ?.id;
}

/// The last message of an offer comes as `OFFER PERCENT 1200`.
Json? offerTermsOf(String? body) {
  final match = RegExp(r'^OFFER (PERCENT|FIXED) (\d+)$').firstMatch(body ?? '');
  if (match == null) return null;
  final amount = int.parse(match.group(2)!);
  return <String, dynamic>{
    'basis': match.group(1),
    if (match.group(1) == 'FIXED')
      'fixed_paisa_per_unit': amount
    else
      'rate_bps': amount,
  };
}
