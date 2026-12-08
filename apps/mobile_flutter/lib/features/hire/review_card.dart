import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../data/hire/review.dart';
import '../../data/hire/work.dart';
import '../../data/market/trust.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import '../market_trust/trust_views.dart';

/// V6 WP-H6.1: both sides review a settled hire; neither reads the other's first.
class HireReviewCard extends ConsumerWidget {
  const HireReviewCard({
    required this.hireId,
    required this.side,
    required this.review,
    required this.onChanged,
    super.key,
  });

  final String hireId;
  final String side;
  final Json? review;
  final VoidCallback onChanged;

  Future<void> _write(BuildContext context, WidgetRef ref) async {
    final sent = await showModalBottomSheet<bool>(
      context: context,
      isScrollControlled: true,
      builder: (_) => ReviewSheet(
        tags: hireReviewTags[side] ?? const <String>[],
        send: ({required stars, required tags, text}) => ref
            .read(hireReviewRepositoryProvider)
            .write(hireId, stars: stars, tags: tags, text: text),
      ),
    );
    if (sent ?? false) onChanged();
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final line = reviewLine(review);
    if (review == null || line == null) return const SizedBox.shrink();
    return GlassCard(
      key: const ValueKey<String>('hire-review'),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Text(
            context.tr('hire.rv.title'),
            style: Theme.of(context).textTheme.titleMedium,
          ),
          Text(
            context.tr(line.key, <String, Object?>{'n': line.n}),
            style: Theme.of(context).textTheme.bodySmall,
          ),
          for (final (whose, label) in const <(String, String)>[
            ('mine', 'hire.rv.mine'),
            ('theirs', 'hire.rv.received'),
          ])
            if (review![whose] case final Json row) ...<Widget>[
              const SizedBox(height: EcomsbdSpacing.sm),
              Text(context.tr(label), style: EcomsbdType.label),
              ReviewBody(review: TrustReview.fromJson(row)),
            ],
          if (review!['enabled'] == true && review!['can_write'] == true)
            FilledButton(
              key: const ValueKey<String>('hire-review-write'),
              onPressed: () => unawaited(_write(context, ref)),
              child: Text(context.tr('trust.reviews.write')),
            ),
        ],
      ),
    );
  }
}
