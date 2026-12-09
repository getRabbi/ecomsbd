import 'work.dart';

/// V6 WP-H3.1 on the phone: what a creator hands in for a hire (spec §2.4-§2.6,
/// §2.9, §2.10.6). The rules match the web's `lib/hire-deliver.ts`; the API decides.
/// Draft images and screenshots are uploaded on the web; the phone sends links.

const deliverableStates = <String>[
  'DRAFTING',
  'IN_REVIEW',
  'CHANGES_REQUESTED',
  'APPROVED',
  'FILES_DELIVERED',
  'PUBLISHED',
  'LIVE',
  'FIX_NEEDED',
  'FAILED',
  'REJECTED',
];

/// Formats whose proof needs timestamps (`formats.yaml`).
const timedFormats = <String>[
  'MIDROLL_SEGMENT',
  'OVERLAY_LOWER_THIRD',
  'OVERLAY_CORNER',
  'OVERLAY_TOP_BANNER',
  'END_CARD',
  'LIVE_SHOUTOUT',
];

/// Nothing to publish: the approved files are handed over.
const fileFormats = <String>['UGC_ASSET'];

/// Each platform's own help page on its paid-partnership label (§2.9;
/// web `DISCLOSURE_HELP`). WhatsApp has none.
const disclosureHelp = <String, String>{
  'youtube': 'https://support.google.com/youtube/answer/154235',
  'facebook_page': 'https://www.facebook.com/business/help/213764212711862',
  'facebook_profile': 'https://www.facebook.com/business/help/213764212711862',
  'facebook_group': 'https://www.facebook.com/business/help/213764212711862',
  'instagram': 'https://help.instagram.com/1109894795810258',
  'tiktok':
      'https://support.tiktok.com/en/business-and-creator/creator-and-business-accounts/promoting-a-brand-product-or-service',
};

/// Which how-to text a platform gets (`hire.d.disclosureSteps.*`): its own
/// label switch, or a line written into the post where it has none.
String disclosureSteps(String? platform) => switch (platform) {
  'facebook_page' || 'facebook_profile' => 'facebook',
  'youtube' || 'instagram' || 'tiktok' => platform!,
  _ => 'text',
};

const _firstDraft = <String>[
  'FUNDED',
  'CONFIRMED',
  'IN_PROGRESS',
  'REVISION_REQUESTED',
];

/// The deliverable buttons a side gets (the hire's own buttons are
/// `hireActions`).
List<String> deliverActions(
  String state, {
  required bool seller,
  required String format,
  Json? work,
  DateTime? now,
}) {
  final files = fileFormats.contains(format);
  final workState = work?['state'] as String?;
  if (!seller) {
    if (_firstDraft.contains(state)) return const <String>['draft'];
    if (state == 'DRAFT_APPROVED' && work != null) {
      if (files) {
        return workState == 'APPROVED' || workState == 'FILES_DELIVERED'
            ? const <String>['files']
            : const <String>[];
      }
      return workState == 'APPROVED'
          ? const <String>['publish']
          : const <String>[];
    }
    if (state == 'PUBLISHED' && workState == 'FIX_NEEDED') {
      return const <String>['publish'];
    }
    return const <String>[];
  }
  if (work == null) return const <String>[];
  final lateFrom = work['late_cancel_from'] as String?;
  final at = now ?? DateTime.now();
  return <String>[
    if (state == 'DRAFT_SUBMITTED' && workState == 'IN_REVIEW') ...<String>[
      'approve',
      // Every round used: reject and pay the kill fee instead (§2.6).
      if (((work['revisions_left'] as num?) ?? 0) > 0) 'revise' else 'reject',
    ],
    if (work['seller_confirm_due_at'] != null &&
        work['seller_confirmed_at'] == null &&
        (workState == 'PUBLISHED' || workState == 'LIVE'))
      'confirm',
    if (state == 'DRAFT_APPROVED' &&
        workState == 'APPROVED' &&
        lateFrom != null &&
        !DateTime.parse(lateFrom).isAfter(at))
      'lateCancel',
  ];
}

/// "1:05" → 65 seconds; nonsense → null.
int? parseClock(String text) {
  final parts = text.trim().split(':');
  if (parts.length > 3 || parts.any((p) => !RegExp(r'^\d+$').hasMatch(p))) {
    return null;
  }
  return parts.fold<int>(0, (total, part) => total * 60 + int.parse(part));
}

String clock(int seconds) =>
    '${seconds ~/ 60}:${(seconds % 60).toString().padLeft(2, '0')}';

/// Where the step posts to, below `/v1/hires/{id}/`.
String deliverPath(String action, String? deliverableId) => switch (action) {
  'draft' => 'drafts',
  'files' => 'files',
  'publish' => 'publish',
  'approve' => 'drafts/$deliverableId/approve',
  'revise' => 'drafts/$deliverableId/request-revision',
  'reject' => 'drafts/$deliverableId/reject',
  'confirm' => 'deliverables/$deliverableId/confirm',
  _ => 'cancel',
};

/// What a side may dispute from the hire now (`app/hires/disputes.py`).
List<String> disputeKinds(
  String state, {
  required bool seller,
  required bool open,
}) {
  if (open) return const <String>[];
  final measuring = state == 'MEASURING' || state == 'SETTLED';
  if (seller) {
    return <String>[
      if (measuring || state == 'PUBLISHED') 'DELIVERABLE_QUALITY',
      if (measuring) 'METRICS',
    ];
  }
  return measuring ? const <String>['METRICS'] : const <String>[];
}
