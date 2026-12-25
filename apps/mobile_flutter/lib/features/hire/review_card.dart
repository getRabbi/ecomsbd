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

/// The two reviews of one hire or deal: neither side reads the other's first.
class _Reviews extends StatelessWidget {
  const _Reviews({
    required this.review,
    required this.tags,
    required this.send,
    required this.onChanged,
  });

  final Json review;
  final List<String> tags;
  final SendReview send;
  final VoidCallback onChanged;

  Future<void> _write(BuildContext context) async {
    final sent = await showModalBottomSheet<bool>(
      context: context,
      isScrollControlled: true,
      builder: (_) => ReviewSheet(tags: tags, send: send),
    );
    if (sent ?? false) onChanged();
  }

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: <Widget>[
      for (final (whose, label) in const <(String, String)>[
        ('mine', 'hire.rv.mine'),
        ('theirs', 'hire.rv.received'),
      ])
        if (review[whose] case final Json row) ...<Widget>[
          const SizedBox(height: EcomsbdSpacing.sm),
          Text(context.tr(label), style: EcomsbdType.label),
          ReviewBody(review: TrustReview.fromJson(row), onChanged: onChanged),
        ],
      if (review['enabled'] == true && review['can_write'] == true)
        FilledButton(
          key: const ValueKey<String>('hire-review-write'),
          onPressed: () => unawaited(_write(context)),
          child: Text(context.tr('trust.reviews.write')),
        ),
    ],
  );
}

/// V6 WP-H6.1: both sides review a hire once its money is settled, or it was
/// called off after the start.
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

  /// It stands first on the hire's screen while it can be written.
  static bool waits(Json? review) =>
      review?['enabled'] == true && review?['can_write'] == true;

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
            context.tr(line.key, <String, Object?>{'n': localDigits(line.n)}),
            style: Theme.of(context).textTheme.bodySmall,
          ),
          _Reviews(
            review: review!,
            tags: hireReviewTags[side] ?? const <String>[],
            send: ({required stars, required tags, text}) => ref
                .read(hireReviewRepositoryProvider)
                .write(hireId, stars: stars, tags: tags, text: text),
            onChanged: onChanged,
          ),
        ],
      ),
    );
  }
}

/// The same for a deal, inside its card. It is read when it opens: at once
/// ([open]: a notice led here, or the deal waits for a review), else on a tap.
class DealReview extends ConsumerStatefulWidget {
  const DealReview({
    required this.contractId,
    required this.side,
    this.open = false,
    super.key,
  });

  final String contractId;
  final String side;
  final bool open;

  @override
  ConsumerState<DealReview> createState() => _DealReviewState();
}

class _DealReviewState extends ConsumerState<DealReview> {
  bool _asked = false;

  @override
  Widget build(BuildContext context) {
    if (!widget.open && !_asked) {
      return TextButton(
        key: ValueKey<String>('deal-reviews-${widget.contractId}'),
        onPressed: () => setState(() => _asked = true),
        child: Text(context.tr('trust.deal.show')),
      );
    }
    final provider = dealReviewProvider(widget.contractId);
    final answer = ref.watch(provider);
    final review = answer.asData?.value;
    if (review == null) {
      return answer.hasError
          ? TextButton(
              onPressed: () => ref.invalidate(provider),
              child: Text(context.tr('common.retry')),
            )
          : const LinearProgressIndicator();
    }
    final line = reviewLine(review);
    return Column(
      key: ValueKey<String>('deal-review-${widget.contractId}'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        const SizedBox(height: EcomsbdSpacing.sm),
        Text(
          line != null
              ? context.tr(line.key, <String, Object?>{
                  'n': localDigits(line.n),
                })
              : context.tr(
                  review['enabled'] == true
                      ? 'trust.deal.notYet'
                      : 'trust.reviews.off',
                ),
          style: EcomsbdType.caption,
        ),
        if (line != null)
          _Reviews(
            review: review,
            tags: reviewTags[widget.side] ?? const <String>[],
            send: ({required stars, required tags, text}) => ref
                .read(trustRepositoryProvider)
                .write(
                  contractId: widget.contractId,
                  stars: stars,
                  tags: tags,
                  text: text,
                ),
            onChanged: () => ref.invalidate(provider),
          ),
      ],
    );
  }
}
