import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../data/hire/work.dart';
import '../../data/last_answers.dart';
import '../../data/market/market_v2.dart' show jsonMap, jsonStrings;
import '../../l10n/app_strings.dart';
import '../hire/opportunity_screens.dart';
import '../market_v2/mv_ui.dart';
import 'studio_page.dart';

/// Paid campaigns on Home that fit and still take answers: a fixed fee for content
/// (`PhoneHome`). Only for a Studio where paid work is open.
class PaidCampaigns extends ConsumerWidget {
  const PaidCampaigns({super.key});

  static const int _few = 3;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    if (!ref.watch(creatorHireProvider)) return const SizedBox.shrink();
    final answer = ref.orLast(
      ref.watch(opportunitiesProvider),
      '/opportunities',
      opportunitiesOf,
    );
    final open = <Json>[
      for (final item in answer.valueOrNull ?? const <Json>[])
        if (item['accepting'] == true &&
            item['answered'] != true &&
            jsonStrings(item['reasons']).isEmpty)
          item,
    ];
    return MvColumn(
      key: const ValueKey<String>('home-campaigns'),
      children: <Widget>[
        MvHead(
          context.tr('sh2.campaigns'),
          sub: context.tr('sh2.campaignsHint'),
          trailing: MvLink(
            open.length > _few
                ? context.mv('sh2.viewAllN', <String, Object?>{
                    'n': open.length,
                  })
                : context.tr('sh2.viewAll'),
            end: true,
            onPressed: opens(context, () => const OpportunitiesScreen()),
          ),
        ),
        if (!answer.hasValue)
          answer.hasError
              ? MvError(
                  answer.error!,
                  onRetry: () => ref.invalidate(opportunitiesProvider),
                )
              : const MvWait(height: 190)
        else if (open.isEmpty)
          MvPanel(
            children: <Widget>[
              StudioNothing(
                context.tr('sh2.noCampaigns'),
                hint: context.tr('sh2.noCampaignsHint'),
              ),
            ],
          )
        else
          for (final item in open.take(_few)) _Campaign(item),
      ],
    );
  }
}

class _Campaign extends StatelessWidget {
  const _Campaign(this.item);

  final Json item;

  @override
  Widget build(BuildContext context) {
    final brief = jsonMap(item['brief']);
    // The list has what is asked for in the brief, one campaign's page also beside it.
    final first =
        ((brief['items'] ?? item['items']) as List<dynamic>?)?.firstOrNull;
    final max = (brief['per_creator_max_paisa'] as num?)?.toInt();
    final until = jsonMap(brief['timeline'])['apply_until'] as String?;
    // A plain day is open until it ends in Dhaka.
    final end = until == null
        ? null
        : DateTime.tryParse(
            until.length == 10 ? '${until}T23:59:59+06:00' : until,
          );
    final left = end == null
        ? null
        : (end.difference(DateTime.now()).inMinutes / (24 * 60)).ceil();
    final format = jsonMap(first)['format'];
    return MvPanel(
      children: <Widget>[
        MvLine(
          lead: const MvMark(Icons.campaign_outlined),
          title: '${brief['title'] ?? ''}',
          sub: format is String ? context.format(format) : null,
        ),
        Wrap(
          spacing: 10,
          crossAxisAlignment: WrapCrossAlignment.center,
          children: <Widget>[
            if (max != null)
              Text(
                context.mv('sh2.upTo', <String, Object?>{
                  'amount': context.taka(max),
                }),
                style: mvPrice,
              ),
            if (left != null && left >= 0)
              Text(
                left <= 1
                    ? context.tr('sh2.lastDay')
                    : context.mv('sh2.daysLeft', <String, Object?>{'n': left}),
                style: mvSoft,
              ),
          ],
        ),
        MvButton.main(
          context.tr('sh2.brief'),
          key: ValueKey<String>('campaign-${item['id']}'),
          onPressed: opens(
            context,
            () => OpportunityScreen(campaignId: '${item['id']}'),
          ),
        ),
      ],
    );
  }
}
