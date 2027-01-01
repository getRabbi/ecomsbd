import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/device/kom_effect.dart';
import '../../core/env.dart';
import '../../data/account/models.dart';
import '../../data/billing/billing_providers.dart';
import '../../data/hire/studio_work.dart' show hireSettingsProvider;
import '../../data/market/money.dart';
import '../../data/market/setup_line.dart';
import '../../data/market/withdraw.dart' show methodText;
import '../../data/network/network_access.dart';
import '../../design/tokens.dart';
import '../../l10n/app_locale.dart';
import '../../l10n/app_strings.dart';
import '../market_money/payout_method_screen.dart';
import '../market_v2/mv_ui.dart';
import '../market_v2/profile_parts.dart' show openLink;
import '../settings/account_security_screen.dart';
import '../settings/data_privacy_screen.dart';
import '../settings/notification_settings_screen.dart';
import 'studio_page.dart';
import 'verify_screen.dart';

/// The Studio's Settings (`PhoneSettings`): four groups over the pages that exist. What the
/// app has no page for opens on the website.
class StudioSettingsScreen extends ConsumerWidget {
  const StudioSettingsScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final access = ref.watch(networkAccessProvider).valueOrNull;
    final method = ref.watch(receiveMethodProvider).valueOrNull;
    final devices = ref.watch(devicesProvider).valueOrNull?.length;
    final held = ref.watch(moneySummaryProvider).valueOrNull?.held ?? false;
    final state = access == null ? null : verificationState(access);
    final left = access == null ? 0 : verificationMissing(access).length;
    final taking = ref.watch(hireSettingsProvider).valueOrNull;
    void open(Widget page) => unawaited(openStudio<void>(context, page));
    Future<void> web(String path) async {
      final url = 'https://${Env.webDashboardHost}$path';
      if (!await openLink(url) && context.mounted) mvToast(context, url);
    }

    return StudioPage(
      title: context.tr('settings.title'),
      children: <Widget>[
        MvPanel(
          gap: 6,
          children: <Widget>[
            MvHead(context.tr('sg.money')),
            StudioRows(
              children: <Widget>[
                _Line(
                  key: const ValueKey<String>('set-verify'),
                  icon: Icons.verified_outlined,
                  name: context.tr('sg.verify'),
                  now: switch (state) {
                    null => '',
                    'NOT_SUBMITTED' when left == 0 => context.tr(
                      'sg.verify.ready',
                    ),
                    'NOT_SUBMITTED' => context.mv(
                      'sg.verify.NOT_SUBMITTED',
                      <String, Object?>{'n': left},
                    ),
                    _ => context.maybe('sg.verify.$state') ?? '',
                  },
                  onTap: () => open(const VerifyScreen()),
                ),
                _Line(
                  key: const ValueKey<String>('set-method'),
                  icon: Icons.credit_card_rounded,
                  name: context.tr('sg.method'),
                  now: method == null
                      ? ''
                      : methodText(method.masked, bangla: context.bangla) ??
                            context.tr('sg.none'),
                  onTap: () => open(const PayoutMethodScreen()),
                ),
                _Line(
                  icon: Icons.lock_outline_rounded,
                  name: context.tr('sg.signin'),
                  now: devices == null || devices == 0
                      ? context.tr('sg.signinHint')
                      : context.mv('sg.devices', <String, Object?>{
                          'n': devices,
                        }),
                  onTap: () => open(const AccountSecurityScreen()),
                ),
                const _Language(),
              ],
            ),
          ],
        ),
        MvPanel(
          gap: 6,
          children: <Widget>[
            MvHead(context.tr('sg.work')),
            StudioRows(
              children: <Widget>[
                _Line(
                  icon: Icons.schedule_rounded,
                  name: context.tr('sg.taking'),
                  now: taking == null
                      ? null
                      : context.mv(
                          'sg.taking.${taking['availability_status']}',
                          <String, Object?>{'n': taking['max_active_hires']},
                        ),
                  web: true,
                  onTap: () => unawaited(web('/studio/rate-card')),
                ),
                _Line(
                  icon: Icons.person_outline_rounded,
                  name: context.tr('sg.visible'),
                  now: context.tr('sg.visibleHint'),
                  web: true,
                  onTap: () => unawaited(web('/studio/settings?s=visibility')),
                ),
                _Line(
                  icon: Icons.tune_rounded,
                  name: context.tr('sg.suggest'),
                  now: context.tr('sg.suggestHint'),
                  web: true,
                  onTap: () => unawaited(web('/studio/settings?s=dealprefs')),
                ),
              ],
            ),
          ],
        ),
        _TellMe(held: held),
        MvPanel(
          gap: 6,
          children: <Widget>[
            MvHead(context.tr('sg.privacy')),
            StudioRows(
              children: <Widget>[
                _Line(
                  icon: Icons.download_rounded,
                  name: context.tr('sg.data'),
                  now: context.tr('sg.dataHint'),
                  onTap: () => open(const DataPrivacyScreen()),
                ),
                _Line(
                  icon: Icons.close_rounded,
                  name: context.tr('sg.close'),
                  now: context.tr(held ? 'sg.closeHint' : 'sg.closeHintDue'),
                  onTap: () => open(const DataPrivacyScreen()),
                ),
              ],
            ),
            const Material(
              type: MaterialType.transparency,
              child: KomEffectSwitch(),
            ),
          ],
        ),
      ],
    );
  }
}

/// One setting: its name, what it is now, and the page behind it.
class _Line extends StatelessWidget {
  const _Line({
    required this.icon,
    required this.name,
    required this.onTap,
    this.now,
    this.web = false,
    super.key,
  });

  final IconData icon;
  final String name;
  final String? now;
  final VoidCallback onTap;

  /// Opens on the website.
  final bool web;

  @override
  Widget build(BuildContext context) => Semantics(
    button: true,
    child: InkWell(
      onTap: onTap,
      child: ConstrainedBox(
        constraints: const BoxConstraints(minHeight: EcomsbdTouch.minTarget),
        child: Row(
          children: <Widget>[
            Icon(icon, size: 22, color: EcomsbdColors.studio),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Text(name, style: mvStrong),
                  if (now != null && now!.isNotEmpty) Text(now!, style: mvSoft),
                ],
              ),
            ),
            Icon(
              web ? Icons.open_in_new_rounded : Icons.chevron_right_rounded,
              size: web ? 18 : 22,
              color: EcomsbdColors.soft,
            ),
          ],
        ),
      ),
    ),
  );
}

/// The language, chosen right here: two words need no page of their own.
class _Language extends ConsumerWidget {
  const _Language();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final now = ref.watch(localeProvider);
    return Row(
      children: <Widget>[
        const Icon(
          Icons.translate_rounded,
          size: 22,
          color: EcomsbdColors.studio,
        ),
        const SizedBox(width: 12),
        Expanded(
          child: Wrap(
            alignment: WrapAlignment.spaceBetween,
            crossAxisAlignment: WrapCrossAlignment.center,
            spacing: 8,
            children: <Widget>[
              Text(context.tr('language.title'), style: mvStrong),
              Row(
                mainAxisSize: MainAxisSize.min,
                children: <Widget>[
                  for (final (i, option)
                      in AppLocale.values.indexed) ...<Widget>[
                    if (i > 0) const SizedBox(width: 8),
                    MvChip(
                      option.nativeLabel,
                      key: ValueKey<String>('language-${option.name}'),
                      on: option == now,
                      onTap: () => unawaited(
                        ref.read(localeProvider.notifier).select(option),
                      ),
                    ),
                  ],
                ],
              ),
            ],
          ),
        ),
      ],
    );
  }
}

/// The topics a creator can switch off, in the order of the design.
const List<String> _topics = <String>[
  'MONEY_AVAILABLE',
  'WITHDRAWAL',
  'WITHDRAW_AGAIN',
  'BRAND',
  'DRAFT_DUE',
  'NEW_WORK',
];

class _TellMe extends ConsumerStatefulWidget {
  const _TellMe({required this.held});

  final bool held;

  @override
  ConsumerState<_TellMe> createState() => _TellMeState();
}

class _TellMeState extends ConsumerState<_TellMe> {
  /// What was switched, before the API has said yes.
  List<String>? _chosen;
  bool _busy = false;
  Object? _error;

  Future<void> _flip(String topic, List<String> muted) async {
    final next = muted.contains(topic)
        ? muted.where((item) => item != topic).toList()
        : <String>[...muted, topic];
    setState(() {
      _chosen = next;
      _busy = true;
      _error = null;
    });
    try {
      await ref
          .read(accountRepositoryProvider)
          .updateNotificationPreferences(mutedTopics: next);
      ref.invalidate(notificationPreferencesProvider);
    } on Object catch (error) {
      if (mounted) {
        setState(() {
          _chosen = null;
          _error = error;
        });
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final NotificationPreferences? prefs = ref
        .watch(notificationPreferencesProvider)
        .valueOrNull;
    final muted = _chosen ?? prefs?.mutedTopics ?? const <String>[];
    final shown = _topics.where(
      (topic) =>
          (prefs?.topics.contains(topic) ?? false) &&
          // Shops pay straight: there is no withdrawal to hear about.
          (widget.held || !topic.startsWith('WITHDRAW')),
    );
    return MvPanel(
      key: const ValueKey<String>('tell-me'),
      gap: 6,
      children: <Widget>[
        MvHead(context.tr('sg.tell')),
        if (_error != null) MvError(_error!),
        if (shown.isNotEmpty) ...<Widget>[
          StudioRows(
            children: <Widget>[
              for (final topic in shown)
                MergeSemantics(
                  child: Row(
                    children: <Widget>[
                      Expanded(
                        child: Text(
                          context.tr(
                            topic == 'MONEY_AVAILABLE' && !widget.held
                                ? 'sg.t.MONEY_DUE'
                                : 'sg.t.$topic',
                          ),
                          style: mvBody,
                        ),
                      ),
                      const SizedBox(width: 8),
                      Switch(
                        key: ValueKey<String>('topic-$topic'),
                        value: !muted.contains(topic),
                        activeTrackColor: EcomsbdColors.studio,
                        onChanged: _busy
                            ? null
                            : (_) => unawaited(_flip(topic, muted)),
                      ),
                    ],
                  ),
                ),
            ],
          ),
          Text(context.tr('sg.tellHint'), style: mvSoft),
        ],
        MvLink(
          context.tr('sg.tellMore'),
          onPressed: () => unawaited(
            openStudio<void>(context, const NotificationSettingsScreen()),
          ),
        ),
      ],
    );
  }
}
