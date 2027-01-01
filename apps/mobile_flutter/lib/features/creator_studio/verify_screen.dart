import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../data/market/money.dart' show moneySummaryProvider;
import '../../data/market/setup_line.dart';
import '../../data/network/network_access.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import '../market_v2/mv_ui.dart';
import 'setup_steps.dart';
import 'studio_page.dart';

/// Get verified (`PhoneVerify`): the list the API checks, one button when it is complete,
/// then staff look by hand. It promises no time, and no ID card is asked for.
class VerifyScreen extends ConsumerStatefulWidget {
  const VerifyScreen({super.key});

  @override
  ConsumerState<VerifyScreen> createState() => _VerifyScreenState();
}

class _VerifyScreenState extends ConsumerState<VerifyScreen> {
  bool _busy = false;
  Object? _error;

  Future<void> _send() async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await ref.read(networkRepositoryProvider).submitVerification();
      ref.invalidate(networkAccessProvider);
    } on Object catch (error) {
      if (mounted) setState(() => _error = error);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final answer = ref.watch(networkAccessProvider);
    final access = answer.valueOrNull;
    if (access == null) {
      return StudioPage(
        title: context.tr('gv.title'),
        children: <Widget>[
          if (answer.hasError)
            MvError(
              answer.error!,
              onRetry: () => ref.invalidate(networkAccessProvider),
            )
          else
            const MvWait(height: 420),
        ],
      );
    }
    final state = verificationState(access);
    final settled = state == 'VERIFIED' || state == 'IN_REVIEW';
    final missing = verificationMissing(access);
    final reason = verificationReason(access);
    return RefreshOnResume(
      child: StudioPage(
        title: context.tr('gv.title'),
        foot: settled
            ? null
            : MvColumn(
                gap: 6,
                children: <Widget>[
                  MvButton.main(
                    context.tr(_busy ? 'gv.sending' : 'gv.send'),
                    key: const ValueKey<String>('verify-send'),
                    onPressed: missing.isEmpty && !_busy
                        ? () => unawaited(_send())
                        : null,
                  ),
                  Text(
                    missing.isEmpty
                        ? context.tr('gv.ready')
                        : context.mv(
                            'sg.verify.NOT_SUBMITTED',
                            <String, Object?>{'n': missing.length},
                          ),
                    style: mvSoft,
                    textAlign: TextAlign.center,
                  ),
                ],
              ),
        children: <Widget>[
          if (state == 'NEEDS_CHANGES')
            MvNote(
              <String>[
                context.tr('gv.changes'),
                ?reason,
                context.tr('gv.changesBody'),
              ].join('\n'),
              key: const ValueKey<String>('verify-reason'),
              bad: true,
            ),
          if (settled)
            MvPanel(
              key: ValueKey<String>('verify-$state'),
              children: <Widget>[
                MvHead(
                  context.tr(
                    state == 'VERIFIED' ? 'gv.verified' : 'gv.checking',
                  ),
                  sub: context.tr(
                    state == 'VERIFIED' ? 'gv.verifiedBody' : 'gv.checkingBody',
                  ),
                ),
              ],
            )
          else
            MvPanel(
              gap: 6,
              children: <Widget>[
                Text(context.tr('gv.sub'), style: mvBody),
                StudioRows(
                  children: <Widget>[
                    for (final item in <String>[
                      ...verifyItems.where(missing.contains),
                      ...verifyItems.where((item) => !missing.contains(item)),
                    ])
                      _Item(item, done: !missing.contains(item)),
                  ],
                ),
              ],
            ),
          if (_error != null) MvError(_error!),
          if (state != 'VERIFIED')
            MvPanel(
              gap: 8,
              children: <Widget>[
                MvHead(context.tr('gv.with')),
                for (final key in <String>[
                  'apply',
                  'links',
                  'search',
                  'message',
                  if (ref.watch(moneySummaryProvider).valueOrNull?.held ??
                      false)
                    'withdraw',
                ])
                  Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: <Widget>[
                      const Icon(
                        Icons.check_rounded,
                        size: 20,
                        color: EcomsbdColors.goodInk,
                      ),
                      const SizedBox(width: 10),
                      Expanded(
                        child: Text(context.tr('gv.can.$key'), style: mvBody),
                      ),
                    ],
                  ),
              ],
            ),
        ],
      ),
    );
  }
}

class _Item extends ConsumerWidget {
  const _Item(this.item, {required this.done});

  final String item;
  final bool done;

  @override
  Widget build(BuildContext context, WidgetRef ref) => Semantics(
    container: true,
    checked: done,
    child: MvLine(
      lead: DoneMark(done: done),
      title: context.tr('gv.$item'),
      sub: done ? null : context.tr('gv.todo.$item'),
      action: done
          ? null
          : MvButton(
              context.tr(item == 'channel' ? 'gv.connect' : 'gv.add'),
              key: ValueKey<String>('verify-$item'),
              onPressed: () => unawaited(
                openSetupStep(context, ref, item, href: verifyHref[item] ?? ''),
              ),
            ),
    ),
  );
}
