import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../core/device/kom_effect.dart';
import '../../data/account/models.dart';
import '../../data/billing/billing_providers.dart';
import '../../data/market/market_v2.dart' show jsonMap;
import '../../data/network/network_access.dart';
import '../../data/network/seller_home.dart';
import '../../data/seller/settings.dart';
import '../../data/team/models.dart';
import '../../data/team/team_providers.dart';
import '../../l10n/app_locale.dart';
import '../billing/workstation_screen.dart' show openTopUp;
import '../hire/hire_page.dart' show errorText;
import '../market_v2/mv_ui.dart';
import '../market_v2/profile_parts.dart' show MvWhenNear;
import '../settings/account_security_screen.dart';
import '../settings/data_privacy_screen.dart';
import '../settings/delivery_rules_screen.dart';
import '../settings/settings_screen.dart';
import '../settings/team_screen.dart';
import 'plans_page.dart';
import 'seller_ui.dart';

/// Settings (`PhoneSettings`, D22): one page for the shop's app and its Workstation, in six
/// groups. Every line is a setting that exists.
class SellerSettingsPage extends StatelessWidget {
  const SellerSettingsPage({super.key});

  @override
  Widget build(BuildContext context) => SellerPage(
    key: const ValueKey<String>('seller-settings'),
    title: context.mv('settings.title'),
    children: const <Widget>[
      _Work(),
      _PlanGroup(),
      _Orders(),
      MvWhenNear(height: 420, child: _Alerts()),
      MvWhenNear(height: 180, child: _People()),
      _Account(),
    ],
  );
}

/// One setting: what it is, what it does, and its switch or button.
class _Set extends StatelessWidget {
  const _Set({required this.title, this.hint, this.action});

  /// A switch over the whole line.
  static Widget toggle({
    required String title,
    required bool on,
    required ValueChanged<bool>? onChanged,
    String? hint,
    Key? key,
  }) => MergeSemantics(
    key: key,
    child: _Set(
      title: title,
      hint: hint,
      action: Switch(
        value: on,
        onChanged: onChanged,
        activeThumbColor: Colors.white,
        activeTrackColor: slMain,
      ),
    ),
  );

  final String title;
  final String? hint;
  final Widget? action;

  @override
  Widget build(BuildContext context) =>
      SlLine(title: title, sub: hint, action: action);
}

/// What a setting of this shop is now; one save at a time.
mixin _Saves<T extends ConsumerStatefulWidget> on ConsumerState<T> {
  bool busy = false;
  String? wrong;

  Future<bool> save(Future<void> Function() action) async {
    setState(() {
      busy = true;
      wrong = null;
    });
    var done = false;
    try {
      await action();
      done = true;
      if (mounted) mvToast(context, context.mv('s.set.saved'));
    } on Object catch (error) {
      if (mounted) setState(() => wrong = errorText(error));
    }
    if (mounted) setState(() => busy = false);
    return done;
  }

  Future<bool> saveShop(Json changes) => save(() async {
    await ref.read(sellerNetworkRepositoryProvider).saveShopProfile(changes);
    ref.invalidate(shopProfileProvider);
    await ref.read(shopProfileProvider.future);
  });

  Widget? get said =>
      wrong == null ? null : SlNote(wrong!, tone: SlNoteTone.bad);
}

/// One line of text on a sheet; `null`: closed without a change.
Future<String?> askText(
  BuildContext context, {
  required String title,
  String value = '',
  String? hint,
  String? example,
  int? maxLength,
  int lines = 1,
  TextInputType keyboard = TextInputType.text,
  bool Function(String text)? check,
}) => openSheet<String>(
  context,
  _TextSheet(
    title: title,
    value: value,
    hint: hint,
    example: example,
    maxLength: maxLength,
    lines: lines,
    keyboard: keyboard,
    check: check,
  ),
);

class _TextSheet extends StatefulWidget {
  const _TextSheet({
    required this.title,
    required this.value,
    required this.lines,
    required this.keyboard,
    this.hint,
    this.example,
    this.maxLength,
    this.check,
  });

  final String title;
  final String value;
  final String? hint;
  final String? example;
  final int? maxLength;
  final int lines;
  final TextInputType keyboard;
  final bool Function(String text)? check;

  @override
  State<_TextSheet> createState() => _TextSheetState();
}

class _TextSheetState extends State<_TextSheet> {
  late final TextEditingController _text = TextEditingController(
    text: widget.value,
  );

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final text = _text.text.trim();
    final ok = widget.check?.call(text) ?? text.isNotEmpty;
    return SlSheet(
      title: widget.title,
      foot: SlButton.main(
        context.mv('s.shop.save'),
        key: const ValueKey<String>('sheet-save'),
        big: true,
        onPressed: ok ? () => Navigator.of(context).pop(text) : null,
      ),
      children: <Widget>[
        SlField(
          key: const ValueKey<String>('sheet-text'),
          controller: _text,
          hint: widget.hint,
          example: widget.example,
          maxLength: widget.maxLength,
          lines: widget.lines,
          keyboard: widget.keyboard,
          onChanged: (_) => setState(() {}),
        ),
      ],
    );
  }
}

bool _mayEdit(WidgetRef ref) {
  final profile = ref.watch(authControllerProvider).profile;
  return (profile?.can('market.manage') ?? false) ||
      (profile?.can('settings.manage') ?? false);
}

/// The usual commission: 5 to 50, with at most two decimals.
int? _percentBps(String text) {
  final value = num.tryParse(plain(text));
  if (value == null) return null;
  final bps = (value * 100).round();
  return bps >= 500 && bps <= 5000 ? bps : null;
}

/// The digits a phone keyboard writes in either language.
String plain(String text) {
  const bn = '০১২৩৪৫৬৭৮৯';
  return text
      .split('')
      .map((one) => bn.contains(one) ? '${bn.indexOf(one)}' : one)
      .join()
      .replaceAll(',', '.')
      .trim();
}

class _Work extends ConsumerStatefulWidget {
  const _Work();

  @override
  ConsumerState<_Work> createState() => _WorkState();
}

class _WorkState extends ConsumerState<_Work> with _Saves<_Work> {
  @override
  Widget build(BuildContext context) {
    final answer = ref.watch(shopProfileProvider);
    final data = answer.valueOrNull;
    final may = _mayEdit(ref);
    if (data == null) {
      return answer.hasError
          ? MvError(
              answer.error!,
              onRetry: () => ref.invalidate(shopProfileProvider),
            )
          : const MvWait(height: 230);
    }
    final bps =
        (jsonMap(data['default_terms'])['rate_bps'] as num?)?.toInt() ?? 1000;
    final rate = context.percent(bps);
    final note = data['payout_note'] as String? ?? '';
    return SlCard(
      title: context.mv('s.set.g.work'),
      children: <Widget>[
        SlRows(
          children: <Widget>[
            _Set(
              title: context.mv('s.set.usual'),
              hint: context.mv('s.set.usualHint'),
              action: SlButton(
                rate,
                key: const ValueKey<String>('set-usual'),
                onPressed: !may || busy
                    ? null
                    : () async {
                        final text = await askText(
                          context,
                          title: context.mv('s.set.usual'),
                          value: '${bps % 100 == 0 ? bps ~/ 100 : bps / 100}',
                          hint: context.mv('s.post.rate'),
                          keyboard: const TextInputType.numberWithOptions(
                            decimal: true,
                          ),
                          check: (text) => _percentBps(text) != null,
                        );
                        if (text == null) return;
                        await saveShop(<String, dynamic>{
                          'default_terms': <String, dynamic>{
                            'basis': 'PERCENT',
                            'rate_bps': _percentBps(text),
                          },
                        });
                      },
              ),
            ),
            _Set.toggle(
              key: const ValueKey<String>('set-start'),
              title: context.mv('s.set.start'),
              hint: context.mv('s.set.startHint'),
              on: data['default_deal_mode'] != 'APPROVAL',
              onChanged: !may || busy
                  ? null
                  : (on) => unawaited(
                      saveShop(<String, dynamic>{
                        'default_deal_mode': on ? 'OPEN' : 'APPROVAL',
                      }),
                    ),
            ),
            _Set(
              title: context.mv('s.set.note'),
              hint: note.isEmpty ? context.mv('s.set.noteHint') : note,
              action: SlButton(
                context.mv('s.set.edit'),
                key: const ValueKey<String>('set-note'),
                onPressed: !may || busy
                    ? null
                    : () async {
                        final text = await askText(
                          context,
                          title: context.mv('s.set.note'),
                          value: note,
                          hint: context.mv('s.set.noteHint'),
                          example: context.mv('s.set.noteExample'),
                          maxLength: 300,
                          lines: 3,
                          check: (_) => true,
                        );
                        if (text != null) {
                          await saveShop(<String, dynamic>{
                            'payout_note': text,
                          });
                        }
                      },
              ),
            ),
          ],
        ),
        if (!may) Text(context.mv('s.set.ask'), style: slHint),
        ?said,
      ],
    );
  }
}

class _PlanGroup extends ConsumerWidget {
  const _PlanGroup();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final owner =
        ref.watch(authControllerProvider).profile?.can('billing.manage') ??
        false;
    final options = owner ? ref.watch(planOptionsProvider).valueOrNull : null;
    final credits = owner ? ref.watch(creditsProvider).valueOrNull : null;
    final mine = options?.plans
        .where((plan) => plan.code == options.current)
        .firstOrNull;
    return SlCard(
      title: context.mv('s.set.g.plan'),
      children: <Widget>[
        if (!owner) Text(context.mv('s.plan.owner'), style: slHint),
        if (owner && options == null) const MvWait(height: 60),
        SlRows(
          children: <Widget>[
            if (mine != null)
              _Set(
                title: context.mv('s.set.plan', <String, Object?>{
                  'plan': planName(context, mine.code),
                }),
                hint: context.mv('s.set.fee', <String, Object?>{
                  'rate': context.percent(mine.feeBps),
                }),
                action: SlButton.main(
                  context.mv('s.set.compare'),
                  key: const ValueKey<String>('set-plan'),
                  onPressed: () =>
                      unawaited(openSeller<void>(context, const PlansPage())),
                ),
              ),
            if (credits != null)
              _Set(
                title: context.mv('s.set.credits'),
                hint: <String>[
                  for (final row in credits.rows)
                    row.metered
                        ? context.mv(
                            's.set.left.${row.sms ? 'sms' : 'calls'}',
                            <String, Object?>{
                              'n': context.digits(row.totalLeft ?? 0),
                            },
                          )
                        : context.mv('s.set.free.${row.sms ? 'sms' : 'calls'}'),
                ].join(', '),
                action: SlButton(
                  context.mv('s.set.buyMore'),
                  onPressed: () => openTopUp(context),
                ),
              ),
          ],
        ),
      ],
    );
  }
}

class _Orders extends ConsumerStatefulWidget {
  const _Orders();

  @override
  ConsumerState<_Orders> createState() => _OrdersState();
}

class _OrdersState extends ConsumerState<_Orders> with _Saves<_Orders> {
  static const List<String> _ways = <String>['FORM', 'MESSENGER', 'WHATSAPP'];

  /// A choice that needs a page or a number is saved together with it.
  Future<void> _goTo(String way, Json data) async {
    final known =
        way == 'FORM' ||
        (way == 'MESSENGER' && data['messenger_page_ref'] != null) ||
        (way == 'WHATSAPP' && data['whatsapp_set'] == true);
    if (known) {
      await saveShop(<String, dynamic>{'default_destination': way});
    } else {
      await _contact(way, data);
    }
  }

  Future<void> _contact(String way, Json data) async {
    final page = way == 'MESSENGER';
    final text = await askText(
      context,
      title: context.mv(page ? 's.set.pageName' : 's.set.newNumber'),
      value: page ? data['messenger_page_ref'] as String? ?? '' : '',
      maxLength: page ? 80 : 20,
      keyboard: page ? TextInputType.text : TextInputType.phone,
    );
    if (text == null) return;
    await saveShop(<String, dynamic>{
      if (page) 'messenger_page_ref': text else 'whatsapp_number': plain(text),
      'default_destination': way,
    });
  }

  @override
  Widget build(BuildContext context) {
    final data = ref.watch(shopProfileProvider).valueOrNull;
    final may = _mayEdit(ref);
    final now = data?['default_destination'] as String? ?? 'FORM';
    final way = _ways.contains(now) ? now : 'FORM';
    return SlCard(
      title: context.mv('s.set.g.orders'),
      children: <Widget>[
        if (data != null) ...<Widget>[
          Text(context.mv('s.set.links'), style: slStrong),
          for (final one in _ways)
            SlPick(
              key: ValueKey<String>('goes-$one'),
              title: context.mv('s.set.goes.$one'),
              sub: context.mv('s.set.goes.$one.hint'),
              on: one == way,
              onTap: !may || busy ? () {} : () => unawaited(_goTo(one, data)),
            ),
          if (way != 'FORM' && may)
            SlLink(
              context.mv(
                way == 'MESSENGER' ? 's.set.pageName' : 's.set.newNumber',
              ),
              onPressed: () => unawaited(_contact(way, data)),
            ),
        ],
        ?said,
        SlRows(
          children: <Widget>[
            SlLine(
              title: context.mv('s.set.delivery'),
              onTap: () => unawaited(
                openSeller<void>(context, const DeliveryRulesScreen()),
              ),
            ),
            SlLine(
              key: const ValueKey<String>('set-tools'),
              title: context.mv('s.set.tools'),
              sub: context.mv('s.set.toolsHint'),
              onTap: () =>
                  unawaited(openSeller<void>(context, const SettingsScreen())),
            ),
          ],
        ),
      ],
    );
  }
}

/// What this person is told, and where. There is no e-mail for notices, so none is shown.
class _Alerts extends ConsumerStatefulWidget {
  const _Alerts();

  @override
  ConsumerState<_Alerts> createState() => _AlertsState();
}

class _AlertsState extends ConsumerState<_Alerts> with _Saves<_Alerts> {
  /// What the last save answered; the list is read once.
  NotificationPreferences? _now;

  void _change({
    bool? push,
    bool? sms,
    List<String>? muted,
    ({int? from, int? to})? quiet,
  }) => unawaited(
    save(() async {
      final next = await ref
          .read(accountRepositoryProvider)
          .updateNotificationPreferences(
            pushEnabled: push,
            smsEnabled: sms,
            mutedCategories: muted,
            quiet: quiet,
          );
      _now = next;
      ref.invalidate(notificationPreferencesProvider);
    }),
  );

  String _hour(int hour) {
    final at = hourOf(hour);
    return context.mv('s.set.hour.${at.part}', <String, Object?>{
      'h': context.digits(at.hour),
    });
  }

  @override
  Widget build(BuildContext context) {
    final answer = ref.watch(notificationPreferencesProvider);
    final data = _now ?? answer.valueOrNull;
    if (data == null) {
      return answer.hasError
          ? MvError(
              answer.error!,
              onRetry: () => ref.invalidate(notificationPreferencesProvider),
            )
          : const MvWait(height: 420);
    }
    final from = data.quietHoursStart;
    final to = data.quietHoursEnd;
    final quiet = from != null && to != null;
    return SlCard(
      key: const ValueKey<String>('set-alerts'),
      title: context.mv('s.set.g.alerts'),
      children: <Widget>[
        SlRows(
          children: <Widget>[
            _Set.toggle(
              key: const ValueKey<String>('set-push'),
              title: context.mv('s.set.push'),
              hint: context.mv(
                data.pushTransportAvailable
                    ? 's.set.pushHint'
                    : 's.set.pushOff',
              ),
              on: data.pushEnabled && data.pushTransportAvailable,
              onChanged: busy || !data.pushTransportAvailable
                  ? null
                  : (on) => _change(push: on),
            ),
            _Set.toggle(
              key: const ValueKey<String>('set-sms'),
              title: context.mv('s.set.sms'),
              hint: context.mv('s.set.smsHint'),
              on: data.smsEnabled,
              onChanged: busy ? null : (on) => _change(sms: on),
            ),
            MvColumn(
              gap: 8,
              children: <Widget>[
                _Set.toggle(
                  key: const ValueKey<String>('set-quiet'),
                  title: context.mv('s.set.quiet'),
                  hint: quiet
                      ? context.mv('s.set.quietFrom', <String, Object?>{
                          'from': _hour(from),
                          'to': _hour(to),
                        })
                      : context.mv('s.set.quietHint'),
                  on: quiet,
                  onChanged: busy
                      ? null
                      : (on) =>
                            _change(quiet: on ? night : (from: null, to: null)),
                ),
                if (quiet)
                  for (final (name, hour, end) in <(String, int, bool)>[
                    ('s.set.from', from, false),
                    ('s.set.to', to, true),
                  ])
                    SlSelect(
                      name: context.mv(name),
                      value: '$hour',
                      items: <(String, String)>[
                        for (var h = 0; h < 24; h++) ('$h', _hour(h)),
                      ],
                      onChanged: (value) => _change(
                        quiet: end
                            ? (from: from, to: int.parse(value))
                            : (from: int.parse(value), to: to),
                      ),
                    ),
              ],
            ),
          ],
        ),
        Text(context.mv('s.set.tell'), style: slStrong),
        SlRows(
          children: <Widget>[
            for (final one in data.categories)
              _Set.toggle(
                key: ValueKey<String>('set-cat-$one'),
                title:
                    context.maybe('s.set.cat.$one') ??
                    context.mv('notif.cat.$one'),
                on: !data.mutedCategories.contains(one),
                onChanged: busy
                    ? null
                    : (on) => _change(
                        muted: mutedAfter(data.mutedCategories, one, on: on),
                      ),
              ),
          ],
        ),
        ?said,
      ],
    );
  }
}

class _People extends ConsumerWidget {
  const _People();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final answer = ref.watch(teamMembersProvider);
    final people = answer.valueOrNull;
    final manage =
        ref.watch(authControllerProvider).profile?.can('team.manage') ?? false;
    void open() => unawaited(openSeller<void>(context, const TeamScreen()));
    return SlCard(
      title: context.mv('s.set.g.people'),
      children: <Widget>[
        if (people == null && answer.hasError)
          MvError(
            answer.error!,
            onRetry: () => ref.invalidate(teamMembersProvider),
          )
        else if (people == null)
          const MvWait(height: 100)
        else
          SlRows(
            children: <Widget>[
              for (final one in people)
                if (one.isActive)
                  _Set(
                    title:
                        one.displayName ??
                        context.digits(one.maskedPhone ?? ''),
                    hint: <String>[
                      if (one.isSelf) context.mv('s.set.you'),
                      one.role == TeamRole.owner
                          ? context.mv('s.set.owner')
                          : one.role.summary,
                    ].join(', '),
                    action: manage && !one.isSelf && one.role != TeamRole.owner
                        ? SlButton(context.mv('s.set.edit'), onPressed: open)
                        : null,
                  ),
            ],
          ),
        SlButton(
          context.mv(manage ? 's.set.addPerson' : 's.set.seeTeam'),
          key: const ValueKey<String>('set-team'),
          big: true,
          onPressed: open,
        ),
      ],
    );
  }
}

class _Account extends ConsumerWidget {
  const _Account();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final access = ref.watch(networkAccessProvider).valueOrNull;
    final state = switch (jsonMap(access?['verification'])['state'] ??
        access?['status']) {
      'APPROVED' || 'VERIFIED' => 'VERIFIED',
      'REQUESTED' || 'IN_REVIEW' => 'IN_REVIEW',
      'DECLINED' || 'NEEDS_CHANGES' => 'NEEDS_CHANGES',
      null => null,
      _ => 'NOT_SUBMITTED',
    };
    return SlCard(
      title: context.mv('s.set.g.account'),
      children: <Widget>[
        Text(context.mv('language.title'), style: slStrong),
        SlSegments(
          key: const ValueKey<String>('set-language'),
          items: <(String, String)>[
            for (final one in AppLocale.values)
              (one.name, one == AppLocale.bn ? 'বাংলা' : 'English'),
          ],
          at: ref.watch(localeProvider).name,
          onTap: (name) => unawaited(
            ref
                .read(localeProvider.notifier)
                .select(AppLocale.values.byName(name)),
          ),
        ),
        SlRows(
          children: <Widget>[
            if (state != null)
              _Set(
                title: context.mv('s.set.verify'),
                action: SlPill(
                  context.mv('net.v.$state'),
                  tone: switch (state) {
                    'VERIFIED' => SlPillTone.good,
                    'IN_REVIEW' => SlPillTone.wait,
                    'NEEDS_CHANGES' => SlPillTone.bad,
                    _ => SlPillTone.plain,
                  },
                ),
              ),
            SlLine(
              title: context.mv('s.set.security'),
              sub: context.mv('s.set.securityHint'),
              onTap: () => unawaited(
                openSeller<void>(context, const AccountSecurityScreen()),
              ),
            ),
            _Set.toggle(
              key: const ValueKey<String>('set-lite'),
              title: context.mv('s.set.lite'),
              hint: context.mv('s.set.liteHint'),
              on: ref.watch(komEffectProvider),
              onChanged: (on) => unawaited(setKomEffect(ref, on: on)),
            ),
            SlLine(
              title: context.mv('s.set.data'),
              sub: context.mv('s.set.dataHint'),
              onTap: () => unawaited(
                openSeller<void>(context, const DataPrivacyScreen()),
              ),
            ),
          ],
        ),
        SlButton(
          context.mv('common.signOut'),
          key: const ValueKey<String>('set-sign-out'),
          big: true,
          onPressed: () => unawaited(_signOut(context, ref)),
        ),
      ],
    );
  }

  /// Said plainly: orders entered offline are not lost.
  Future<void> _signOut(BuildContext context, WidgetRef ref) async {
    final auth = ref.read(authControllerProvider.notifier);
    final yes = await askSeller<bool>(
      context,
      title: context.mv('settings.signOutTitle'),
      builder: (sheet) => MvColumn(
        gap: 12,
        children: <Widget>[
          Text(sheet.mv('settings.signOutBody'), style: slText),
          SlButton.main(
            sheet.mv('common.signOut'),
            big: true,
            onPressed: () => Navigator.of(sheet).pop(true),
          ),
        ],
      ),
    );
    if (yes ?? false) await auth.signOut();
  }
}
