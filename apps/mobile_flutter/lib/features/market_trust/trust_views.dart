import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_error.dart';
import '../../data/market/trust.dart';
import '../../design/components/pills.dart';
import '../../design/components/seller_blocks.dart';
import '../../design/components/states.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import '../../widgets/brand/ecoms_logo_loader.dart';

/// V5 WP-M6.1 on the phone.
///
/// * [CreatorTrustView]: the Studio Profile tab's level card (what it unlocks,
///   what the next level needs), rating, deals to review, reviews received,
///   the opt-in leaderboard (ranks and bands, never an amount).
/// * [SellerTrustScreen]: Creators → Reviews & badges: the three badges and
///   what each needs, rating, deals to review, reviews received.
/// * [ReviewSheet]: stars, the side's tags (up to 5), a short text; final.

String _rating(BuildContext context, Trust trust) => trust.rating == null
    ? context.tr('trust.rating.none')
    : context.tr('trust.rating.value', <String, Object?>{
        'rating': trust.rating,
        'count': trust.reviews,
      });

class CreatorTrustView extends ConsumerWidget {
  const CreatorTrustView({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final trust = ref.watch(trustProvider);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        GroupTitle(context.tr('trust.studio.title')),
        trust.when(
          data: (data) => _LevelCard(trust: data),
          loading: () => const Center(child: EcomsLogoLoader(size: 72)),
          error: (_, _) => GlassCard(
            child: EmptyState(
              icon: Icons.workspace_premium_outlined,
              title: context.tr('mkt.loadFailed'),
              message: context.tr('trust.studio.subtitle'),
              actionLabel: context.tr('common.retry'),
              onAction: () => ref.invalidate(trustProvider),
            ),
          ),
        ),
        const SizedBox(height: EcomsbdSpacing.md),
        const ReferralCard(),
        const SizedBox(height: EcomsbdSpacing.md),
        const PendingReviewsCard(side: 'CREATOR'),
        const SizedBox(height: EcomsbdSpacing.md),
        const ReceivedReviewsCard(),
        const SizedBox(height: EcomsbdSpacing.md),
        const _LeaderboardCard(),
      ],
    );
  }
}

/// WP-M6.3 "Invite creators": the link, the boost and who joined from it.
/// The reward is visibility only; no amount is shown.
class ReferralCard extends ConsumerStatefulWidget {
  const ReferralCard({super.key});

  @override
  ConsumerState<ReferralCard> createState() => _ReferralCardState();
}

class _ReferralCardState extends ConsumerState<ReferralCard> {
  bool _copied = false;

  String _date(DateTime value) {
    final local = value.toLocal();
    final day = local.day.toString().padLeft(2, '0');
    final month = local.month.toString().padLeft(2, '0');
    return '$day/$month/${local.year}';
  }

  @override
  Widget build(BuildContext context) {
    final data = ref.watch(referralsProvider).asData?.value;
    final url = data?.url;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        GroupTitle(context.tr('growth.ref.title')),
        GlassCard(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: <Widget>[
              Text(
                context.tr('growth.ref.body', <String, Object?>{
                  'days': data?.boostDays ?? 30,
                }),
                style: EcomsbdType.caption,
              ),
              const SizedBox(height: 8),
              if (data != null && url == null)
                Text(context.tr('growth.ref.noCode'), style: EcomsbdType.body),
              if (url != null) ...<Widget>[
                SelectableText(url, style: EcomsbdType.body),
                const SizedBox(height: 6),
                Align(
                  alignment: AlignmentDirectional.centerStart,
                  child: OutlinedButton.icon(
                    key: const Key('referral-copy'),
                    onPressed: () {
                      unawaited(Clipboard.setData(ClipboardData(text: url)));
                      setState(() => _copied = true);
                    },
                    icon: const Icon(Icons.link, size: 18),
                    label: Text(
                      context.tr(
                        _copied ? 'growth.ref.copied' : 'growth.ref.copy',
                      ),
                    ),
                  ),
                ),
              ],
              if (data != null) ...<Widget>[
                const SizedBox(height: 8),
                Text(
                  data.boostActive()
                      ? context.tr('growth.ref.boostOn', <String, Object?>{
                          'date': _date(data.boostUntil!),
                        })
                      : context.tr('growth.ref.boostOff'),
                  style: EcomsbdType.body,
                ),
                Text(
                  context.tr('growth.ref.invited', <String, Object?>{
                    'count': data.items.length,
                  }),
                  style: EcomsbdType.caption,
                ),
                for (final item in data.items.take(20))
                  Text(
                    '${item.handle == null ? context.tr('growth.ref.unnamed') : '@${item.handle}'}'
                    ' · ${context.tr('growth.ref.state.${item.state}')}',
                    style: EcomsbdType.body,
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                  ),
              ],
            ],
          ),
        ),
      ],
    );
  }
}

class _LevelCard extends StatelessWidget {
  const _LevelCard({required this.trust});

  final Trust trust;

  @override
  Widget build(BuildContext context) {
    final next = trust.nextLevel;
    return GlassCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Text(
            '${context.tr('trust.level', <String, Object?>{'level': trust.level})}'
            ' · ${context.tr('trust.level.${trust.levelName}')}',
            style: EcomsbdType.sectionTitle,
          ),
          Text(
            context.tr(trust.computed ? 'trust.nightly' : 'trust.notYet'),
            style: EcomsbdType.caption,
          ),
          const SizedBox(height: EcomsbdSpacing.sm),
          for (var level = 1; level <= trust.level && level <= 4; level += 1)
            Text(
              '• ${context.tr('trust.level.unlocks.$level')}',
              style: EcomsbdType.body,
            ),
          const SizedBox(height: EcomsbdSpacing.sm),
          if (next != null) ...<Widget>[
            Text(
              context.tr('trust.level.next', <String, Object?>{
                'level': next,
                'name': context.tr('trust.level.${trust.nextLevelName}'),
              }),
              style: EcomsbdType.bodyStrong,
            ),
            const SizedBox(height: EcomsbdSpacing.xs),
            LinearProgressIndicator(
              value: levelShare(trust.delivered, trust.nextMinDelivered),
            ),
            const SizedBox(height: EcomsbdSpacing.xs),
            Text(
              context.tr('trust.level.toGo', <String, Object?>{
                'count': trust.deliveredToGo,
              }),
              style: EcomsbdType.caption,
            ),
          ] else
            Text(context.tr('trust.level.top'), style: EcomsbdType.body),
          const SizedBox(height: EcomsbdSpacing.sm),
          Text(
            context.tr('trust.level.numbers', <String, Object?>{
              'delivered': trust.delivered,
              'failed': trust.failed,
              'upheld': trust.upheld,
            }),
            style: EcomsbdType.caption,
          ),
          Text(
            '${context.tr('trust.rating')}: ${_rating(context, trust)}',
            style: EcomsbdType.body,
          ),
          for (final (from, to) in trust.history.take(3))
            Text(
              context.tr('trust.level.change', <String, Object?>{
                'from': from,
                'to': to,
              }),
              style: EcomsbdType.caption,
            ),
        ],
      ),
    );
  }
}

/// Deals open for this workspace's review; a tap opens [ReviewSheet].
class PendingReviewsCard extends ConsumerWidget {
  const PendingReviewsCard({required this.side, super.key});

  final String side;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final pending = ref.watch(pendingReviewsProvider).asData?.value;
    if (pending == null) return const SizedBox.shrink();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        GroupTitle(context.tr('trust.reviews.pending')),
        if (!pending.enabled)
          GlassCard(child: Text(context.tr('trust.reviews.off')))
        else if (pending.items.isEmpty)
          GlassCard(
            child: Text(
              context.tr('trust.reviews.pendingEmpty'),
              style: EcomsbdType.caption,
            ),
          )
        else
          ListCard(
            children: <Widget>[
              for (final item in pending.items)
                ListCardRow(
                  icon: Icons.rate_review_outlined,
                  title: item.deal,
                  subtitle:
                      '${item.counterpart} · ${context.tr('trust.reviews.closes', <String, Object?>{'days': daysLeft(item.closesAt)})}',
                  trailing: Text(
                    context.tr('trust.reviews.write'),
                    style: EcomsbdType.label,
                  ),
                  onTap: () => unawaited(
                    showModalBottomSheet<void>(
                      context: context,
                      isScrollControlled: true,
                      builder: (_) => ReviewSheet(
                        tags: reviewTags[side] ?? const <String>[],
                        send: ({required stars, required tags, text}) => ref
                            .read(trustRepositoryProvider)
                            .write(
                              contractId: item.contractId,
                              stars: stars,
                              tags: tags,
                              text: text,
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

class ReceivedReviewsCard extends ConsumerWidget {
  const ReceivedReviewsCard({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final reviews =
        ref.watch(reviewsProvider('received')).asData?.value ??
        const <TrustReview>[];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        GroupTitle(context.tr('trust.reviews.received')),
        if (reviews.isEmpty)
          GlassCard(
            child: Text(
              context.tr('trust.reviews.receivedEmpty'),
              style: EcomsbdType.caption,
            ),
          )
        else
          for (final review in reviews.take(20))
            Padding(
              padding: const EdgeInsets.only(bottom: EcomsbdSpacing.sm),
              child: GlassCard(child: ReviewBody(review: review)),
            ),
      ],
    );
  }
}

/// One review: stars, deal, tags and words (V5 deals and V6 hires).
class ReviewBody extends StatelessWidget {
  const ReviewBody({required this.review, super.key});

  final TrustReview review;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        Text(
          <String>[
            starLine(review.stars),
            if (review.deal.isNotEmpty) review.deal,
          ].join(' · '),
          style: EcomsbdType.bodyStrong,
          maxLines: 2,
          overflow: TextOverflow.ellipsis,
        ),
        if (review.counterpart.isNotEmpty)
          Text(review.counterpart, style: EcomsbdType.caption),
        if (review.tags.isNotEmpty)
          Wrap(
            spacing: EcomsbdSpacing.xs,
            runSpacing: EcomsbdSpacing.xs,
            children: <Widget>[
              for (final tag in review.tags)
                Chip(
                  label: Text(context.tr('trust.tag.$tag')),
                  visualDensity: VisualDensity.compact,
                ),
            ],
          ),
        if (review.text != null)
          Text('“${review.text}”', style: EcomsbdType.body),
        if (review.textMasked)
          Text(context.tr('trust.reviews.masked'), style: EcomsbdType.caption),
      ],
    );
  }
}

class _LeaderboardCard extends ConsumerStatefulWidget {
  const _LeaderboardCard();

  @override
  ConsumerState<_LeaderboardCard> createState() => _LeaderboardCardState();
}

class _LeaderboardCardState extends ConsumerState<_LeaderboardCard> {
  bool _busy = false;

  Future<void> _toggle(bool optIn) async {
    setState(() => _busy = true);
    try {
      await ref.read(trustRepositoryProvider).setLeaderboardOptIn(optIn: optIn);
      ref.invalidate(leaderboardProvider);
    } on ApiError catch (error) {
      if (mounted) {
        ScaffoldMessenger.maybeOf(
          context,
        )?.showSnackBar(SnackBar(content: Text(error.displayMessage)));
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final board = ref.watch(leaderboardProvider).asData?.value;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        GroupTitle(context.tr('trust.board.title')),
        GlassCard(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: <Widget>[
              Text(context.tr('trust.board.hint'), style: EcomsbdType.caption),
              if (board != null) ...<Widget>[
                Row(
                  children: <Widget>[
                    Expanded(
                      child: Text(
                        context.tr('trust.board.optIn'),
                        style: EcomsbdType.body,
                      ),
                    ),
                    Switch(
                      value: board.optedIn,
                      onChanged: _busy ? null : (on) => unawaited(_toggle(on)),
                    ),
                  ],
                ),
                if (board.optedIn)
                  Text(
                    board.myRank == null
                        ? context.tr('trust.board.mineNone')
                        : context.tr('trust.board.mine', <String, Object?>{
                            'rank': board.myRank,
                            'of': board.of,
                          }),
                    style: EcomsbdType.body,
                  ),
                if (board.entries.isEmpty)
                  Text(
                    context.tr('trust.board.empty'),
                    style: EcomsbdType.caption,
                  )
                else
                  for (final entry in board.entries.take(10))
                    Text(
                      '#${entry.rank} ${entry.displayName} @${entry.handle} · '
                      '${context.tr('trust.level', <String, Object?>{'level': entry.level})}'
                      '${entry.ordersBand == null ? '' : ' · ${context.tr('trust.board.orders', <String, Object?>{'band': entry.ordersBand})}'}',
                      style: EcomsbdType.body,
                      maxLines: 2,
                      overflow: TextOverflow.ellipsis,
                    ),
              ],
            ],
          ),
        ),
      ],
    );
  }
}

/// Creators → Reviews & badges (V5 §5.4 item 8).
class SellerTrustScreen extends ConsumerWidget {
  const SellerTrustScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final trust = ref.watch(trustProvider).asData?.value;
    return EcomsbdScaffold(
      topBar: GlassTopBar(
        leading: GlassBackPill(onPressed: () => Navigator.of(context).pop()),
        actions: const <Widget>[],
      ),
      child: ListView(
        padding: EdgeInsets.fromLTRB(
          EcomsbdSpacing.page,
          EcomsbdLayout.shellTopPadding(context),
          EcomsbdSpacing.page,
          EcomsbdSpacing.xl,
        ),
        children: <Widget>[
          PageHeader(
            eyebrow: context.tr('mkt.creators.eyebrow'),
            title: context.tr('trust.seller.title'),
            description: context.tr('trust.seller.subtitle'),
          ),
          if (trust != null) _BadgesCard(trust: trust),
          const SizedBox(height: EcomsbdSpacing.md),
          const PendingReviewsCard(side: 'SELLER'),
          const SizedBox(height: EcomsbdSpacing.md),
          const ReceivedReviewsCard(),
        ],
      ),
    );
  }
}

class _BadgesCard extends StatelessWidget {
  const _BadgesCard({required this.trust});

  final Trust trust;

  String _how(BuildContext context, String badge) {
    final p = trust.badgeProgress[badge] ?? const <String, dynamic>{};
    switch (badge) {
      case 'PAYS_ON_TIME':
        if (p['overdue_now'] == true) {
          return context.tr('trust.badge.how.PAYS_ON_TIME.overdue');
        }
        return context.tr('trust.badge.how.PAYS_ON_TIME', <String, Object?>{
          'done': p['on_time_statements'] ?? 0,
          'needed': p['needed'] ?? 3,
          'days': p['within_days'] ?? 3,
        });
      case 'HIGH_DELIVERY':
        return context.tr('trust.badge.how.HIGH_DELIVERY', <String, Object?>{
          'parcels': p['parcels'] ?? 0,
          'needed': p['needed_parcels'] ?? 50,
        });
      default:
        final minutes = p['median_minutes'] as num?;
        return context.tr('trust.badge.how.FAST_REPLY', <String, Object?>{
          'threads': p['threads'] ?? 0,
          'needed': p['needed_threads'] ?? 10,
          'minutes': minutes == null
              ? context.tr('trust.badge.noReply')
              : context.tr('trust.badge.minutes', <String, Object?>{
                  'minutes': minutes.round(),
                }),
        });
    }
  }

  @override
  Widget build(BuildContext context) {
    return GlassCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Text(context.tr('trust.badges'), style: EcomsbdType.sectionTitle),
          Text(
            context.tr(trust.computed ? 'trust.nightly' : 'trust.notYet'),
            style: EcomsbdType.caption,
          ),
          for (final badge in sellerBadges)
            Padding(
              padding: const EdgeInsets.symmetric(vertical: EcomsbdSpacing.xs),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Icon(
                    trust.badges.contains(badge)
                        ? Icons.verified_rounded
                        : Icons.verified_outlined,
                    color: trust.badges.contains(badge)
                        ? EcomsbdColors.green
                        : EcomsbdColors.muted,
                  ),
                  const SizedBox(width: EcomsbdSpacing.sm),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: <Widget>[
                        Text(
                          context.tr('trust.badge.$badge'),
                          style: EcomsbdType.bodyStrong,
                        ),
                        Text(_how(context, badge), style: EcomsbdType.caption),
                      ],
                    ),
                  ),
                ],
              ),
            ),
          if (trust.deliveredRateBand != null)
            Text(
              context.tr('trust.deliveredBand', <String, Object?>{
                'band': trust.deliveredRateBand,
              }),
              style: EcomsbdType.body,
            ),
          Text(
            '${context.tr('trust.rating')}: ${_rating(context, trust)}',
            style: EcomsbdType.body,
          ),
        ],
      ),
    );
  }
}

typedef SendReview =
    Future<void> Function({
      required int stars,
      required List<String> tags,
      String? text,
    });

/// Stars, tags of the subject's own list and a few words; pops `true` once sent.
class ReviewSheet extends ConsumerStatefulWidget {
  const ReviewSheet({required this.tags, required this.send, super.key});

  final List<String> tags;
  final SendReview send;

  @override
  ConsumerState<ReviewSheet> createState() => _ReviewSheetState();
}

class _ReviewSheetState extends ConsumerState<ReviewSheet> {
  final _text = TextEditingController();
  int _stars = 0;
  List<String> _tags = const <String>[];
  String? _message;
  bool _busy = false;

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  Future<void> _send() async {
    setState(() {
      _busy = true;
      _message = null;
    });
    try {
      await widget.send(stars: _stars, tags: _tags, text: _text.text);
      ref
        ..invalidate(pendingReviewsProvider)
        ..invalidate(reviewsProvider('received'));
      if (mounted) Navigator.of(context).pop(true);
    } on ApiError catch (error) {
      if (mounted) setState(() => _message = error.displayMessage);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final tags = widget.tags;
    return Padding(
      padding: EdgeInsets.fromLTRB(
        EcomsbdSpacing.page,
        EcomsbdSpacing.md,
        EcomsbdSpacing.page,
        MediaQuery.viewInsetsOf(context).bottom + EcomsbdSpacing.md,
      ),
      child: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: <Widget>[
            Text(
              context.tr('trust.reviews.write'),
              style: EcomsbdType.sectionTitle,
            ),
            Row(
              children: <Widget>[
                for (var value = 1; value <= 5; value += 1)
                  IconButton(
                    key: ValueKey<String>('review-star-$value'),
                    tooltip: '$value',
                    onPressed: () => setState(() => _stars = value),
                    icon: Icon(
                      value <= _stars
                          ? Icons.star_rounded
                          : Icons.star_outline_rounded,
                      color: EcomsbdColors.amber,
                    ),
                  ),
              ],
            ),
            Text(context.tr('trust.form.tags'), style: EcomsbdType.caption),
            Wrap(
              spacing: EcomsbdSpacing.xs,
              runSpacing: EcomsbdSpacing.xs,
              children: <Widget>[
                for (final tag in tags)
                  FilterChip(
                    label: Text(context.tr('trust.tag.$tag')),
                    selected: _tags.contains(tag),
                    onSelected:
                        !_tags.contains(tag) && _tags.length >= maxReviewTags
                        ? null
                        : (_) => setState(
                            () => _tags = toggleTagOf(tags, _tags, tag),
                          ),
                  ),
              ],
            ),
            TextField(
              controller: _text,
              maxLength: reviewTextMax,
              maxLines: 3,
              decoration: InputDecoration(
                labelText: context.tr('trust.form.text'),
              ),
            ),
            Text(context.tr('trust.form.final'), style: EcomsbdType.caption),
            if (_message != null) Text(_message!, style: EcomsbdType.caption),
            const SizedBox(height: EcomsbdSpacing.sm),
            FilledButton(
              onPressed: _busy || _stars == 0 ? null : () => unawaited(_send()),
              child: Text(context.tr('trust.form.send')),
            ),
          ],
        ),
      ),
    );
  }
}
