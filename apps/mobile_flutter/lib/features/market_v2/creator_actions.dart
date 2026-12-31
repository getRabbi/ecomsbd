import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../data/hire/explore.dart';
import '../../data/market/analytics.dart';
import '../../data/market/deals.dart';
import '../../data/market/discovery.dart';
import '../../data/market/market_v2.dart';
import '../../data/market/market_v2_api.dart';
import '../../data/network/features.dart';
import '../../l10n/app_strings.dart';
import '../hire/hire_page.dart' show showNotDone;
import '../seller/chats_screen.dart' show ChatScreen;
import '../seller/seller_go.dart' show openPost;
import '../seller/seller_ui.dart' show openSeller;
import '../network/network_widgets.dart' show askForAccess;
import 'mv_ui.dart';

/// The creator an action is about, and where the shop saw them.
@immutable
class Subject {
  const Subject(
    this.creator, {
    this.where,
    this.listingId,
    this.saved = false,
    this.invited = false,
  });

  final CreatorModel creator;

  /// Set for creators the matching served: their actions teach it (M8).
  final FeedPosition? where;

  /// The listing the match is for; without one the shop picks it.
  final String? listingId;
  final bool saved;
  final bool invited;

  String get handle => creator.handle;
}

@immutable
class ActionsState {
  const ActionsState({
    this.saved = const <String, bool>{},
    this.invited = const <String>{},
    this.problems = const <String, Object>{},
  });

  final Map<String, bool> saved;
  final Set<String> invited;

  /// What the API refused about a creator last, to show on their card.
  final Map<String, Object> problems;

  bool isSaved(Subject subject) => saved[subject.handle] ?? subject.saved;

  bool isInvited(Subject subject) =>
      subject.invited || invited.contains(subject.handle);
}

/// Save and invite for every creator card, shared by the open pages: a creator invited from
/// the matches is "Invited" in the list below and on their own page too. Matched creators go
/// through `/discovery/seller/actions`, the ones from the search through shortlists and
/// invites, as on the web.
class CreatorActions extends AutoDisposeNotifier<ActionsState> {
  bool _alive = true;

  /// The shop's live listings, read at the first invite or message.
  List<Json>? _live;

  @override
  ActionsState build() {
    ref.onDispose(() => _alive = false);
    return const ActionsState();
  }

  Future<bool> _run(String handle, Future<bool> Function() work) async {
    _set(problems: <String, Object>{...state.problems}..remove(handle));
    try {
      return await work();
    } on Object catch (error) {
      _set(problems: <String, Object>{...state.problems, handle: error});
      return false;
    }
  }

  void _set({
    Map<String, bool>? saved,
    Set<String>? invited,
    Map<String, Object>? problems,
  }) {
    if (!_alive) return;
    state = ActionsState(
      saved: saved ?? state.saved,
      invited: invited ?? state.invited,
      problems: problems ?? state.problems,
    );
  }

  Future<void> _post(
    Subject subject,
    String action, {
    String? listingId,
    String? reason,
  }) => ref
      .read(analyticsRepositoryProvider)
      .sellerAction(
        action,
        subject.creator.tenantId ?? '',
        listingId: listingId,
        reason: reason,
        surface: subject.where?.surface,
        requestId: subject.where?.requestId,
        position: subject.where?.position,
      );

  /// Any other action of the matching: `follow`, `hide`, `undo` …
  Future<bool> act(Subject subject, String action, {String? reason}) =>
      _run(subject.handle, () async {
        await _post(subject, action, reason: reason);
        return true;
      });

  /// Saved on or off. Outside the matching "off" takes the creator out of one shortlist
  /// (QA-10): of several, the one [pick] answers; the others keep the creator and the
  /// notes. [onRemoved] gets the list and the note, to offer putting them back.
  Future<bool> toggleSave(
    Subject subject, {
    required String listName,
    required Future<Shortlist?> Function(List<Shortlist> lists) pick,
    void Function(Shortlist from, String? note)? onRemoved,
  }) => _run(subject.handle, () async {
    final now = state.isSaved(subject);
    if (subject.where != null && subject.creator.tenantId != null) {
      await _post(subject, now ? 'unsave' : 'save');
      _set(saved: <String, bool>{...state.saved, subject.handle: !now});
      return true;
    }
    final repository = ref.read(marketV2RepositoryProvider);
    final lists = await repository.shortlists();
    final held = <Shortlist>[
      for (final list in lists)
        if (list.itemOf(subject.handle) != null) list,
    ];
    if (!now) {
      if (held.isEmpty) {
        await repository.saveToShortlist(
          subject.handle,
          lists: lists,
          listName: listName,
        );
      }
      _listed(subject.handle, true);
      return true;
    }
    final from = held.length > 1 ? await pick(held) : held.firstOrNull;
    if (from == null) {
      // Not picked: nothing changes. Taken out elsewhere already: only show it.
      if (held.isEmpty) _listed(subject.handle, false);
      return false;
    }
    final item = from.itemOf(subject.handle)!;
    await repository.removeFromList(from.id, '${item['id']}');
    _listed(subject.handle, held.length > 1);
    onRemoved?.call(from, item['note'] as String?);
    return true;
  });

  Future<bool> putBack(String handle, Shortlist list, String? note) =>
      _run(handle, () async {
        await ref
            .read(marketV2RepositoryProvider)
            .addToList(list.id, handle, note: note);
        _listed(handle, true);
        return true;
      });

  void _listed(String handle, bool on) {
    if (_alive) ref.invalidate(savedCreatorsProvider);
    _set(saved: <String, bool>{...state.saved, handle: on});
  }

  /// The only live listing without a question, else the one [pick] answers.
  Future<String?> _listing(
    Future<String?> Function(List<Json> listings) pick,
  ) async {
    final live =
        _live ?? await ref.read(marketV2RepositoryProvider).liveListings();
    // With none, the shop may post one now: read again the next time.
    _live = live.isEmpty ? null : live;
    return live.length == 1 ? live.first['id'] as String? : await pick(live);
  }

  /// The chat with this creator, a new one about a live listing when there is none yet.
  /// `null`: no listing was picked.
  Future<String?> thread(
    String handle, {
    required Future<String?> Function(List<Json> listings) pick,
  }) async {
    final deals = ref.read(dealsRepositoryProvider);
    // The newest chat first.
    for (final row in await deals.threads()) {
      if (row.counterpart.handle == handle) return row.id;
    }
    final listing = await _listing(pick);
    return listing == null
        ? null
        : await deals.openThread(listing, creatorHandle: handle);
  }

  /// `false`: nothing was sent (refused, or no listing was picked).
  Future<bool> invite(
    Subject subject, {
    required Future<String?> Function(List<Json> listings) pick,
  }) => _run(subject.handle, () async {
    final repository = ref.read(marketV2RepositoryProvider);
    final listing = subject.listingId ?? await _listing(pick);
    if (listing == null) return false;
    if (subject.where != null &&
        subject.listingId != null &&
        subject.creator.tenantId != null) {
      await _post(subject, 'invite', listingId: listing);
    } else {
      await repository.invite(listing, subject.handle);
    }
    _set(invited: <String>{...state.invited, subject.handle});
    return true;
  });
}

final creatorActionsProvider =
    NotifierProvider.autoDispose<CreatorActions, ActionsState>(
      CreatorActions.new,
    );

/// What "Invite" may do now for this shop.
Gate inviteGate(WidgetRef ref) => gateOfState(
  featureState(ref.watch(authControllerProvider).profile, 'deals'),
);

Future<bool> saveCreator(BuildContext context, WidgetRef ref, Subject subject) {
  final actions = ref.read(creatorActionsProvider.notifier);
  final name = subject.creator.name;
  return actions.toggleSave(
    subject,
    listName: context.tr('hire.ex.lists'),
    pick: (lists) async =>
        context.mounted ? _askShortlist(context, name, lists) : null,
    onRemoved: (from, note) {
      if (!context.mounted) return;
      mvToast(
        context,
        context.mv('mv.l.removed', <String, Object?>{
          'name': name,
          'list': from.name,
        }),
        action: SnackBarAction(
          label: context.mv('mv.l.undo'),
          onPressed: () =>
              unawaited(actions.putBack(subject.handle, from, note)),
        ),
      );
    },
  );
}

/// The creator is in several shortlists: only the picked one changes.
Future<Shortlist?> _askShortlist(
  BuildContext context,
  String name,
  List<Shortlist> lists,
) => showMvSheet<Shortlist>(
  context,
  title: context.mv('mv.l.which'),
  builder: (sheet) => MvColumn(
    key: const ValueKey<String>('which-shortlist'),
    gap: 10,
    children: <Widget>[
      Text(
        sheet.mv('mv.l.whichBody', <String, Object?>{
          'name': name,
          'n': lists.length,
        }),
        style: mvSoft,
      ),
      for (final list in lists)
        MvButton(
          sheet.mv('mv.l.removeFrom', <String, Object?>{'list': list.name}),
          key: ValueKey<String>('from-${list.id}'),
          onPressed: () => Navigator.of(sheet).pop(list),
        ),
    ],
  ),
);

/// Sends the invite, asking "Which listing?" when the shop has several.
Future<bool> inviteCreator(
  BuildContext context,
  WidgetRef ref,
  Subject subject,
) async {
  final sent = await ref
      .read(creatorActionsProvider.notifier)
      .invite(
        subject,
        pick: (listings) async => context.mounted
            ? _askListing(context, subject.creator.firstName, listings)
            : null,
      );
  if (sent && context.mounted) {
    mvToast(
      context,
      context.mv('mv.i.sent', <String, Object?>{'name': subject.creator.name}),
    );
  }
  return sent;
}

/// Opens the chat with a creator, asking "Which listing?" for a new one when the shop has
/// several.
Future<void> openCreatorChat(
  BuildContext context,
  WidgetRef ref, {
  required String handle,
  required String name,
}) async {
  try {
    final thread = await ref
        .read(creatorActionsProvider.notifier)
        .thread(
          handle,
          pick: (listings) async => context.mounted
              ? _askListing(context, name, listings, why: 'msg')
              : null,
        );
    if (thread != null && context.mounted) {
      await openSeller<void>(context, ChatScreen(threadId: thread));
    }
  } on Object catch (error) {
    if (context.mounted) showNotDone(context, error);
  }
}

/// [why]: `i` for an invite, `msg` for a message.
Future<String?> _askListing(
  BuildContext context,
  String name,
  List<Json> listings, {
  String why = 'i',
}) => showMvSheet<String>(
  context,
  title: context.mv('mv.i.title'),
  builder: (sheet) => MvColumn(
    key: ValueKey<String>(why == 'i' ? 'invite-listing' : 'message-listing'),
    gap: 10,
    children: <Widget>[
      Text(
        sheet.mv(
          listings.isEmpty ? 'mv.$why.none' : 'mv.$why.body',
          <String, Object?>{'name': name},
        ),
        style: mvSoft,
      ),
      for (final listing in listings)
        MvButton(
          listingTitle(listing, bangla: sheet.bangla),
          key: ValueKey<String>('pick-${listing['id']}'),
          onPressed: () => Navigator.of(sheet).pop(listing['id'] as String?),
        ),
      if (listings.isEmpty)
        MvButton.main(
          sheet.mv('mv.x.post'),
          onPressed: () {
            Navigator.of(sheet).pop();
            openPost(context);
          },
        ),
    ],
  ),
);

/// "Invite", in the shop's real state: verify first, in review, not open yet, invited.
class InviteButton extends ConsumerStatefulWidget {
  const InviteButton(
    this.subject, {
    this.onSent,
    this.name,
    this.quiet = false,
    super.key,
  });

  final Subject subject;
  final VoidCallback? onSent;

  /// For the key, when a page has more than one for a creator.
  final String? name;

  /// Beside "Hire", which is the main one.
  final bool quiet;

  @override
  ConsumerState<InviteButton> createState() => _InviteButtonState();
}

class _InviteButtonState extends ConsumerState<InviteButton> {
  bool _busy = false;

  Future<void> _send() async {
    setState(() => _busy = true);
    final sent = await inviteCreator(context, ref, widget.subject);
    if (!mounted) return;
    setState(() => _busy = false);
    if (sent) widget.onSent?.call();
  }

  @override
  Widget build(BuildContext context) {
    final gate = inviteGate(ref);
    final key = ValueKey<String>('${widget.name ?? 'invite'}-button');
    if (gate == Gate.pending || gate == Gate.closed) {
      return MvButton.main(
        context.tr(gate == Gate.pending ? 'net.pending' : 'net.closed'),
        key: key,
        onPressed: null,
      );
    }
    if (gate != Gate.open) {
      return MvButton.main(
        context.mv('mv.verifyFirst'),
        key: key,
        onPressed: () => unawaited(askForAccess(context, ref)),
      );
    }
    if (ref.watch(creatorActionsProvider).isInvited(widget.subject)) {
      return MvButton(
        context.mv('mv.invited'),
        key: key,
        look: MvLook.done,
        onPressed: null,
      );
    }
    return MvButton(
      context.mv(_busy ? 'mv.inviting' : 'mv.invite'),
      key: key,
      look: widget.quiet ? MvLook.plain : MvLook.main,
      onPressed: _busy ? null : () => unawaited(_send()),
    );
  }
}
