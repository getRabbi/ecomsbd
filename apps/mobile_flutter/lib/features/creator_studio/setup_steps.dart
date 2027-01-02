import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../../app/providers.dart';
import '../../core/env.dart';
import '../../data/last_answers.dart';
import '../../data/market/market.dart' show creatorProfileProvider;
import '../../data/market/setup_line.dart';
import '../../data/network/network_access.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import '../market_money/payout_method_screen.dart';
import '../market_v2/mv_ui.dart';
import '../market_v2/profile_parts.dart' show openLink;
import '../market_v2/studio_home.dart' show PhotoCard;
import 'profile_card.dart';
import 'studio_page.dart';
import 'verify_screen.dart';

/// Opens where one step of the profile is done. The app has a page for some; the rest open
/// on the website, at [href]. What the page shows is read again afterwards.
Future<void> openSetupStep(
  BuildContext context,
  WidgetRef ref,
  String key, {
  String href = '',
}) async {
  switch (key) {
    case 'payout_method' || 'receive_method':
      await openStudio<void>(context, const PayoutMethodScreen());
    case 'blue_tick':
      await openStudio<void>(context, const VerifyScreen());
    case 'photo':
      await openStudio<void>(
        context,
        Builder(
          builder: (context) => StudioPage(
            title: context.tr('pf.row.photo'),
            children: const <Widget>[PhotoCard()],
          ),
        ),
      );
    case 'intro_video' || 'handle' || 'niche' || 'city':
      await openStudio<void>(
        context,
        Builder(
          builder: (context) => StudioPage(
            title: context.tr('mkt.tab.profile'),
            children: const <Widget>[CreatorProfileCard()],
          ),
        ),
      );
    default:
      final url = 'https://${Env.webDashboardHost}$href';
      if (!await openLink(url) && context.mounted) mvToast(context, url);
  }
  if (!context.mounted) return;
  ref
    ..invalidate(networkAccessProvider)
    ..invalidate(creatorProfileProvider);
}

/// The website's page for each thing the blue tick needs.
const Map<String, String> verifyHref = <String, String>{
  'channel': '/studio/channels',
  'name': '/studio/profile?edit=1',
};

/// Reads the account again when the app comes back: a step may have been done on the website.
class RefreshOnResume extends ConsumerStatefulWidget {
  const RefreshOnResume({required this.child, super.key});

  final Widget child;

  @override
  ConsumerState<RefreshOnResume> createState() => _RefreshOnResumeState();
}

class _RefreshOnResumeState extends ConsumerState<RefreshOnResume> {
  late final AppLifecycleListener _listener = AppLifecycleListener(
    onResume: () => ref.invalidate(networkAccessProvider),
  );

  @override
  void initState() {
    super.initState();
    // Made here, not at the first use: it has to listen from the start.
    _listener;
  }

  @override
  void dispose() {
    _listener.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => widget.child;
}

/// The one line on top of Home (`PhoneHome`): how far the creator's own account is and the
/// next thing to do. Its × hides it for a week on this phone; an account that needs a change
/// brings it back at once. When all is done it says so once.
class SetupLineCard extends ConsumerStatefulWidget {
  const SetupLineCard({super.key});

  @override
  ConsumerState<SetupLineCard> createState() => _SetupLineCardState();
}

class _SetupLineCardState extends ConsumerState<SetupLineCard> {
  /// `null` until the phone's own memory was read.
  ({String? pref})? _kept;
  bool _gone = false;
  bool _told = false;

  String get _key => setupPref(
    ref.read(authControllerProvider).profile?.activeTenant?.id ?? '',
  );

  @override
  void initState() {
    super.initState();
    unawaited(_read());
  }

  Future<void> _read() async {
    String? pref;
    try {
      pref = (await SharedPreferences.getInstance()).getString(_key);
    } on Object {
      // Without a memory the line is shown.
    }
    if (mounted) setState(() => _kept = (pref: pref));
  }

  Future<void> _keep(String value) async {
    try {
      await (await SharedPreferences.getInstance()).setString(_key, value);
    } on Object {
      // It comes back next time.
    }
  }

  @override
  Widget build(BuildContext context) {
    final access = ref
        .orLast(
          ref.watch(networkAccessProvider),
          '/network/access',
          (json) => json,
        )
        .valueOrNull;
    final setup = Setup.of(access);
    final kept = _kept;
    if (access == null || setup == null || kept == null || _gone) {
      return const SizedBox.shrink();
    }
    final line = setupLine(setup);
    final change = verificationState(access) == 'NEEDS_CHANGES';
    final now = DateTime.now();
    if (!showSetup(line, kept.pref, needsChange: change, now: now)) {
      return const SizedBox.shrink();
    }
    final complete = !change && line.kind == SetupKind.complete;
    if (complete && !_told) {
      _told = true;
      unawaited(_keep(setupSaid));
    }
    final main = change ? null : line.main;
    return RefreshOnResume(
      child: Padding(
        padding: const EdgeInsets.only(bottom: mvBlockGap),
        child: MvPanel(
          key: const ValueKey<String>('setup-line'),
          gap: 10,
          children: <Widget>[
            Row(
              children: <Widget>[
                _Ring(line.score),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: <Widget>[
                      Text(
                        change
                            ? context.tr('su.changes')
                            : complete
                            ? context.tr('su.complete')
                            : context.mv('su.done', <String, Object?>{
                                'n': line.score,
                              }),
                        style: mvStrong,
                      ),
                      Text(
                        change
                            ? verificationReason(access) ?? ''
                            : complete
                            ? context.tr('su.completeLine')
                            : main == null
                            ? context.tr('su.waiting')
                            : context.mv('su.left', <String, Object?>{
                                'n': line.left,
                              }),
                        style: mvSoft,
                      ),
                    ],
                  ),
                ),
                if (!change && !complete)
                  IconButton(
                    key: const ValueKey<String>('setup-hide'),
                    tooltip: context.digits(context.tr('su.hide')),
                    constraints: const BoxConstraints(
                      minWidth: EcomsbdTouch.minTarget,
                      minHeight: EcomsbdTouch.minTarget,
                    ),
                    icon: const Icon(Icons.close_rounded, size: 20),
                    onPressed: () {
                      unawaited(_keep(hideUntil(DateTime.now())));
                      setState(() => _gone = true);
                    },
                  ),
              ],
            ),
            if (change)
              MvButton.main(
                context.tr('su.changesFix'),
                key: const ValueKey<String>('setup-go'),
                onPressed: () =>
                    unawaited(openSetupStep(context, ref, 'blue_tick')),
              )
            else if (main != null)
              MvButton.main(
                context.tr('su.go.${main.key}'),
                key: const ValueKey<String>('setup-go'),
                onPressed: () => unawaited(
                  openSetupStep(context, ref, main.key, href: main.href),
                ),
              )
            else if (complete)
              MvButton(
                context.tr('su.ok'),
                key: const ValueKey<String>('setup-ok'),
                onPressed: () => setState(() => _gone = true),
              ),
          ],
        ),
      ),
    );
  }
}

class _Ring extends StatelessWidget {
  const _Ring(this.score);

  final int score;

  @override
  Widget build(BuildContext context) => ExcludeSemantics(
    child: SizedBox.square(
      dimension: 38,
      child: CircularProgressIndicator(
        value: score / 100,
        strokeWidth: 5,
        color: EcomsbdColors.studio,
        backgroundColor: const Color(0xFFDFD9FB),
      ),
    ),
  );
}

/// Every step of the profile on the Profile tab: what is left first, then what is done
/// (`PhoneProfile`).
class ProfileScoreCard extends ConsumerWidget {
  const ProfileScoreCard({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final setup = Setup.of(ref.watch(networkAccessProvider).valueOrNull);
    if (setup == null) return const SizedBox.shrink();
    final left = setup.steps.where((step) => !step.done).toList();
    return MvPanel(
      key: const ValueKey<String>('profile-score'),
      gap: 10,
      children: <Widget>[
        MvHead(
          context.mv('su.done', <String, Object?>{'n': setup.score}),
          sub: left.isEmpty
              ? context.tr('pf.fullHint')
              : context.mv('su.left', <String, Object?>{'n': left.length}),
        ),
        ExcludeSemantics(
          child: ClipRRect(
            borderRadius: BorderRadius.circular(4),
            child: LinearProgressIndicator(
              value: setup.score / 100,
              minHeight: 8,
              color: EcomsbdColors.studio,
              backgroundColor: const Color(0xFFDFD9FB),
            ),
          ),
        ),
        StudioRows(
          children: <Widget>[
            for (final step in <SetupStep>[
              ...left,
              ...setup.steps.where((step) => step.done),
            ])
              Semantics(
                container: true,
                checked: step.done,
                child: MvLine(
                  lead: DoneMark(done: step.done),
                  title: context.tr('pf.row.${step.key}'),
                  sub: step.waiting
                      ? context.tr('pf.inReview')
                      : step.done || step.gain == 0
                      ? null
                      : context.digits('+${step.gain}%'),
                  action: step.done || step.waiting
                      ? null
                      : MvButton(
                          context.tr(
                            step.key == 'blue_tick'
                                ? 'pf.needs'
                                : step.key == 'channel'
                                ? 'pf.connect'
                                : 'pf.add',
                          ),
                          key: ValueKey<String>('score-${step.key}'),
                          onPressed: () => unawaited(
                            openSetupStep(
                              context,
                              ref,
                              step.key,
                              href: step.href,
                            ),
                          ),
                        ),
                ),
              ),
          ],
        ),
      ],
    );
  }
}
