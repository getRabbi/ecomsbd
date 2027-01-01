import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../data/hire/studio_work.dart';
import '../../data/hire/work.dart';
import '../../data/market/deals.dart';
import '../../l10n/app_strings.dart';
import '../hire/hire_screens.dart' show HireScreen;
import '../market_v2/mv_ui.dart';
import 'studio_page.dart';

/// The end of `ms.d.*` for a line of the work, when the header has a short form of it.
const Map<String, String> _short = <String, String>{
  'draft': 'draft',
  'draftLate': 'draftLate',
  'change': 'draft',
  'watching': 'watching',
  'post': 'post',
  'postLate': 'postLate',
  'files': 'files',
  'offer': 'offer',
  'fund': 'fund',
};

/// What a creator's chat is about and where that stands (`PhoneMessages`).
class ChatHead extends ConsumerWidget {
  const ChatHead(this.thread, {super.key});

  final ThreadSummary thread;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final id = thread.hireId;
    final hire = id == null
        ? null
        : ref.watch(chatHireProvider(id)).valueOrNull;
    final now = DateTime.now();
    final next = hire == null ? null : workNow(hire, now);
    final at = hire == null ? null : workAt(hire.state);
    final short = _short[next?.line];
    final due = next?.due;
    final under = hire != null
        ? short != null && (due != null || short == 'watching')
              ? context.mv('ms.d.$short', <String, Object?>{
                  'date': due == null
                      ? ''
                      : context.dueDate(due, dueDay(due, now)),
                })
              : ''
        : id != null
        ? ''
        : context.tr(thread.contractId == null ? 'ms.dealNone' : 'ms.dealOn');
    final name = hire?.title ?? thread.title(bangla: context.bangla);
    final image = (thread.listing['image_urls'] as List<dynamic>?)?.firstOrNull;
    return MvSideScope(
      side: MvSide.creator,
      child: MvPanel(
        key: const ValueKey<String>('chat-head'),
        gap: 8,
        children: <Widget>[
          MvLine(
            lead: MvThumb(name: name, url: image as String?, size: 44),
            title: hire == null || hire.netMaxPaisa == 0
                ? name
                : '$name, ${context.taka(hire.netMaxPaisa)}',
            sub: <String>[
              thread.counterpart.label,
              under,
            ].where((part) => part.isNotEmpty).join(' · '),
          ),
          if (hire != null)
            Wrap(
              spacing: 10,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: <Widget>[
                StudioPill(
                  context.tr(
                    at != null
                        ? 'wk.step.${workSteps[at.clamp(0, 4)]}'
                        : hire.state == 'OFFERED'
                        ? 'ms.p.offer'
                        : 'ms.p.ended',
                  ),
                  tone: at == null
                      ? hire.state == 'OFFERED'
                            ? PillTone.wait
                            : PillTone.plain
                      : at == 5
                      ? PillTone.good
                      : PillTone.brand,
                ),
                MvLink(
                  context.tr('wk.do.open'),
                  onPressed: opens(context, () => HireScreen(hireId: hire.id)),
                ),
              ],
            ),
        ],
      ),
    );
  }
}

/// Short answers that fit. One only fills the box; the last button leads to what to do.
class QuickAnswers extends ConsumerWidget {
  const QuickAnswers(this.thread, {required this.onPick, super.key});

  final ThreadSummary thread;
  final ValueChanged<String> onPick;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final id = thread.hireId;
    final HireRow? hire = id == null
        ? null
        : ref.watch(chatHireProvider(id)).valueOrNull;
    final set = id != null && hire == null
        ? null
        : answersFor(hire?.state, contract: thread.contractId != null);
    if (set == null) return const SizedBox.shrink();
    final next = hire == null ? null : workNow(hire, DateTime.now());
    return MvSideScope(
      side: MvSide.creator,
      child: Builder(
        builder: (context) => Semantics(
          label: context.tr('ms.quick'),
          container: true,
          explicitChildNodes: true,
          child: Wrap(
            key: const ValueKey<String>('quick-answers'),
            spacing: 8,
            runSpacing: 8,
            children: <Widget>[
              for (var i = 1; i <= quickAnswers[set]!; i++)
                MvChip(
                  context.tr('ms.q.$set$i'),
                  on: false,
                  onTap: () => onPick(context.tr('ms.q.$set$i')),
                ),
              if (hire != null && next!.mine)
                MvChip(
                  context.tr('wk.do.${next.act}'),
                  on: true,
                  onTap: () => unawaited(
                    openMv<void>(context, HireScreen(hireId: hire.id)),
                  ),
                ),
            ],
          ),
        ),
      ),
    );
  }
}
