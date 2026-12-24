import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../data/hire/deliver.dart';
import '../../data/hire/work.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import 'hire_page.dart';

/// V6 WP-H3.5: the hire's dispute: its status, or open one about the post
/// (seller) or the readings (either side). The money stays held meanwhile.
class HireDisputeCard extends StatefulWidget {
  const HireDisputeCard({
    required this.hire,
    required this.busy,
    required this.onStep,
    super.key,
  });

  final HireRow hire;
  final bool busy;
  final Future<bool> Function(String path, Json body) onStep;

  @override
  State<HireDisputeCard> createState() => _HireDisputeCardState();
}

class _HireDisputeCardState extends State<HireDisputeCard> {
  final _summary = TextEditingController();
  String? _kind;

  @override
  void dispose() {
    _summary.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final hire = widget.hire;
    final dispute = hire.dispute;
    final state = dispute?['state'] as String?;
    final open = dispute != null && state != 'RESOLVED' && state != 'WITHDRAWN';
    final kinds = disputeKinds(hire.state, seller: hire.seller, open: open);
    if (dispute == null && kinds.isEmpty) return const SizedBox.shrink();
    final text = Theme.of(context).textTheme;
    return GlassCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Text(context.tr('hire.d.dispute'), style: text.titleMedium),
          if (dispute != null) ...<Widget>[
            HireLine(
              context.tr('dispute.kind.${dispute['kind']}'),
              context.tr('dispute.state.$state'),
            ),
            Text(dispute['summary'] as String? ?? '', style: text.bodySmall),
            if (open)
              Text(
                context.tr('hire.d.disputeBy', <String, Object?>{
                  'date': dhakaDay(dispute['respond_by'] as String),
                }),
                style: text.bodySmall,
              ),
            if (dispute['outcome'] != null)
              Text(
                context.tr('hire.d.disputeOutcome', <String, Object?>{
                  'outcome': dispute['outcome'],
                }),
              ),
          ],
          if (kinds.isNotEmpty) ...<Widget>[
            Text(
              context.tr(
                hire.held ? 'hire.d.disputeHint' : 'hire.d.disputeHintDirect',
              ),
              style: text.bodySmall,
            ),
            const SizedBox(height: EcomsbdSpacing.sm),
            Wrap(
              spacing: EcomsbdSpacing.sm,
              runSpacing: EcomsbdSpacing.sm,
              children: <Widget>[
                for (final kind in kinds)
                  ChoiceChip(
                    key: ValueKey<String>('dispute-$kind'),
                    label: Text(context.tr('dispute.kind.$kind')),
                    selected: _kind == kind,
                    onSelected: (_) => setState(() => _kind = kind),
                  ),
              ],
            ),
            TextField(
              key: const ValueKey<String>('dispute-summary'),
              controller: _summary,
              maxLength: 1000,
              onChanged: (_) => setState(() {}),
              decoration: InputDecoration(
                labelText: context.tr('hire.d.disputeWhat'),
              ),
            ),
            OutlinedButton(
              key: const ValueKey<String>('dispute-send'),
              onPressed:
                  widget.busy ||
                      _kind == null ||
                      _summary.text.trim().length < 10
                  ? null
                  : () => unawaited(
                      widget.onStep('disputes', <String, dynamic>{
                        'kind': _kind,
                        'summary': _summary.text.trim(),
                      }),
                    ),
              child: Text(context.tr('hire.d.disputeSend')),
            ),
          ],
        ],
      ),
    );
  }
}

final _dashboardProvider = FutureProvider.autoDispose.family<Json, String>((
  ref,
  campaignId,
) {
  return ref.watch(hireWorkRepositoryProvider).dashboard(campaignId);
});

/// V6 WP-H3.5: a campaign's results per hire (verified views, human clicks,
/// orders, spend) and their total.
class CampaignResultsCard extends ConsumerWidget {
  const CampaignResultsCard({required this.campaignId, super.key});

  final String campaignId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final board = ref.watch(_dashboardProvider(campaignId));
    final text = Theme.of(context).textTheme;
    return board.when(
      loading: () => const SizedBox.shrink(),
      error: (error, _) => GlassCard(child: Text(errorText(error))),
      data: (data) {
        final items = <Json>[
          for (final item
              in data['items'] as List<dynamic>? ?? const <dynamic>[])
            item as Json,
        ];
        final totals = data['totals'] as Json? ?? const <String, dynamic>{};
        int n(Json row, String key) => (row[key] as num?)?.toInt() ?? 0;
        String line(Json row) =>
            '${n(row, 'views')} · ${n(row, 'clicks_human')} · ${n(row, 'orders')}';
        return GlassCard(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: <Widget>[
              Text(context.tr('hire.d.dash.title'), style: text.titleMedium),
              Text(context.tr('hire.d.dash.hint'), style: text.bodySmall),
              if (items.isEmpty)
                Text(context.tr('hire.d.dash.none'))
              else ...<Widget>[
                HireLine(
                  '${context.tr('hire.d.dash.views')} · ${context.tr('hire.d.dash.clicks')} · ${context.tr('hire.d.dash.orders')}',
                  context.tr('hire.d.dash.spent'),
                ),
                for (final row in items)
                  HireLine(
                    '${((row['creator'] as Json?)?['display_name'] ?? '') as String}: ${line(row)}',
                    taka(n(row, 'spent_paisa') + n(row, 'committed_paisa')),
                  ),
                HireLine(
                  '${context.tr('hire.d.dash.total')}: ${line(totals)}',
                  taka(n(totals, 'spent_paisa') + n(totals, 'committed_paisa')),
                ),
              ],
            ],
          ),
        );
      },
    );
  }
}
