import 'package:flutter/foundation.dart';

/// Home's one line about the creator's own account: how far it is, the next thing to do and
/// up to three small ones after it. The API counts the points and knows each step
/// (`/network/access` `setup`); the order is the web's (`apps/web/lib/setup-line.ts`).

@immutable
class SetupStep {
  const SetupStep({
    required this.key,
    this.gain = 0,
    this.done = false,
    this.href = '',
    this.locked = false,
    this.waiting = false,
  });

  factory SetupStep.fromJson(Map<String, dynamic> json) => SetupStep(
    key: json['key'] as String? ?? '',
    gain: (json['gain'] as num?)?.toInt() ?? 0,
    done: json['done'] == true,
    href: json['href'] as String? ?? '',
    locked: json['locked'] == true,
    waiting: json['waiting'] == true,
  );

  final String key;
  final int gain;
  final bool done;

  /// The website's page for it: used for the steps this app has no screen for.
  final String href;

  /// Cannot be done yet: the blue tick before its list is complete, or while staff look.
  final bool locked;
  final bool waiting;
}

/// The steps this version of the app has words for.
const List<String> setupKeys = <String>[
  'channel',
  'payout_method',
  'blue_tick',
  'photo',
  'name',
  'bio',
  'rate_card',
  'intro_video',
  'videos',
  'media_kit',
];

@immutable
class Setup {
  const Setup({required this.score, required this.steps});

  final int score;
  final List<SetupStep> steps;

  /// `null` when the server does not send it yet.
  static Setup? of(Map<String, dynamic>? access) {
    final raw = access?['setup'];
    if (raw is! Map<String, dynamic>) return null;
    return Setup(
      score: ((raw['score'] as num?)?.toInt() ?? 0).clamp(0, 100),
      steps: <SetupStep>[
        for (final row in raw['steps'] as List<dynamic>? ?? const <dynamic>[])
          if (row is Map<String, dynamic> && setupKeys.contains(row['key']))
            SetupStep.fromJson(row),
      ],
    );
  }
}

enum SetupKind { todo, waiting, complete }

@immutable
class SetupLine {
  const SetupLine({
    required this.kind,
    required this.score,
    required this.left,
    required this.small,
    this.main,
  });

  final SetupKind kind;
  final int score;
  final int left;
  final SetupStep? main;
  final List<SetupStep> small;
}

SetupLine setupLine(Setup setup) {
  final open = setup.steps.where((step) => !step.done).toList();
  final doable = open.where((step) => !step.locked).toList();
  final main = doable.firstOrNull;
  return SetupLine(
    kind: open.isEmpty
        ? SetupKind.complete
        : main != null
        ? SetupKind.todo
        : SetupKind.waiting,
    score: setup.score,
    left: open.length,
    main: main,
    // The blue tick is named among the next ones even while it is locked: it says what for.
    small: open.where((step) => step != main && !step.waiting).take(3).toList(),
  );
}

/// Kept on this device: until when the line stays away, or that "complete" was said.
String setupPref(String tenantId) => 'ecomsbd.setup.$tenantId';
const String setupSaid = 'said';
String hideUntil(DateTime now) =>
    '${now.add(const Duration(days: 7)).millisecondsSinceEpoch}';

/// Hidden for 7 days by its ×, back at once when the account needs a change; "complete" is
/// said once and then never again.
bool showSetup(
  SetupLine line,
  String? pref, {
  required bool needsChange,
  required DateTime now,
}) {
  if (needsChange) return true;
  if (line.kind == SetupKind.complete) return pref != setupSaid;
  final until = int.tryParse(pref ?? '');
  return until == null || until <= now.millisecondsSinceEpoch;
}

// ------------------------------------------------------------------ blue tick ---

/// What the blue tick needs, in the order of the page.
const List<String> verifyItems = <String>[
  'channel',
  'receive_method',
  'photo',
  'name',
  'handle',
  'niche',
  'city',
];

/// `NOT_SUBMITTED`, `IN_REVIEW`, `NEEDS_CHANGES` or `VERIFIED`; an older server says it
/// with `status` alone.
String verificationState(Map<String, dynamic> access) {
  final said = (access['verification'] as Map<String, dynamic>?)?['state'];
  if (said is String) return said;
  return switch (access['status']) {
    'APPROVED' => 'VERIFIED',
    'REQUESTED' => 'IN_REVIEW',
    'DECLINED' => 'NEEDS_CHANGES',
    _ => 'NOT_SUBMITTED',
  };
}

List<String> verificationMissing(Map<String, dynamic> access) => <String>[
  for (final item
      in (access['verification'] as Map<String, dynamic>?)?['missing']
              as List<dynamic>? ??
          const <dynamic>[])
    if (verifyItems.contains(item)) item as String,
];

String? verificationReason(Map<String, dynamic> access) =>
    ((access['verification'] as Map<String, dynamic>?)?['reason'] ??
            access['reason'])
        as String?;
