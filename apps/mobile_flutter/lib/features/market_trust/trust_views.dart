import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_error.dart';
import '../../data/hire/review.dart';
import '../../data/market/trust.dart';
import '../../design/components/pills.dart';
import '../../design/components/seller_blocks.dart';
import '../../design/components/states.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_locale.dart';
import '../../l10n/app_strings.dart';
import '../../l10n/app_strings_data.dart';
import '../../widgets/brand/ecoms_logo_loader.dart';
import '../hire/hire_page.dart';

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
        'rating': localDigits(trust.rating!),
        'count': localDigits(trust.reviews),
      });

/// A number in the reader's digits.
String localDigits(Object value) => activeAppLocale == AppLocale.bn
    ? '$value'.replaceAllMapped(
        RegExp('[0-9]'),
        (m) => '০১২৩৪৫৬৭৮৯'[int.parse(m[0]!)],
      )
    : '$value';

String _starsSay(BuildContext context, int stars) =>
    context.tr('trust.stars.say', <String, Object?>{'n': localDigits(stars)});

/// "★ 4.8 (12)", with "New" below five reviews; nothing without a review.
/// [path] opens the reviews themselves.
class RatingBadge extends StatelessWidget {
  const RatingBadge({
    required this.average,
    required this.reviews,
    this.title = '',
    this.path,
    super.key,
  });

  final String? average;
  final int reviews;
  final String title;
  final String? path;

  @override
  Widget build(BuildContext context) {
    if (average == null || reviews == 0) return const SizedBox.shrink();
    final rating = localDigits(average!);
    final count = localDigits(reviews);
    final label = Text(
      '★ $rating ($count)'
      '${reviews < settledReviews ? ' · ${context.tr('trust.new')}' : ''}',
      style: EcomsbdType.bodyStrong,
      semanticsLabel: context.tr('trust.rating.say', <String, Object?>{
        'rating': rating,
        'count': count,
      }),
    );
    if (path == null) return label;
    return Align(
      alignment: AlignmentDirectional.centerStart,
      child: TextButton(
        key: const ValueKey<String>('open-reviews'),
        style: TextButton.styleFrom(
          padding: EdgeInsets.zero,
          minimumSize: const Size(48, 48),
        ),
        onPressed: () => unawaited(
          Navigator.of(context).push(
            MaterialPageRoute<void>(
              builder: (_) => ReviewsScreen(title: title, path: path!),
            ),
          ),
        ),
        child: label,
      ),
    );
  }
}

class _Tags extends StatelessWidget {
  const _Tags(this.tags);

  final List<String> tags;

  @override
  Widget build(BuildContext context) => tags.isEmpty
      ? const SizedBox.shrink()
      : Wrap(
          spacing: EcomsbdSpacing.xs,
          runSpacing: EcomsbdSpacing.xs,
          children: <Widget>[
            for (final tag in tags)
              Chip(
                label: Text(context.tr('trust.tag.$tag')),
                visualDensity: VisualDensity.compact,
              ),
          ],
        );
}

/// What counts about one creator or shop: the average, the bars, the most used
/// tags, then the reviews ten at a time.
class ReviewsScreen extends ConsumerStatefulWidget {
  const ReviewsScreen({required this.title, required this.path, super.key});

  final String title;
  final String path;

  @override
  ConsumerState<ReviewsScreen> createState() => _ReviewsScreenState();
}

class _ReviewsScreenState extends ConsumerState<ReviewsScreen> {
  final List<ReaderPage> _pages = <ReaderPage>[];
  bool _busy = false;
  Object? _error;

  @override
  void initState() {
    super.initState();
    unawaited(_load());
  }

  Future<void> _load() async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final page = await ref
          .read(trustRepositoryProvider)
          .about(widget.path, cursor: _pages.lastOrNull?.next);
      if (mounted) setState(() => _pages.add(page));
    } on Object catch (error) {
      if (mounted) setState(() => _error = error);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final first = _pages.firstOrNull;
    return HirePage(
      title: context.tr('trust.deal.show'),
      description: widget.title,
      children: <Widget>[
        if (first != null && first.count == 0)
          GlassCard(child: Text(context.tr('trust.rating.none'))),
        if (first != null && first.count > 0) _SummaryCard(page: first),
        for (final page in _pages)
          for (final review in page.items) _ReaderCard(review: review),
        if (_error != null) GlassCard(child: Text(errorText(_error!))),
        if (_busy)
          const Center(child: EcomsLogoLoader(size: 72))
        else if (_error != null || _pages.lastOrNull?.next != null)
          OutlinedButton(
            key: const ValueKey<String>('reviews-more'),
            onPressed: () => unawaited(_load()),
            child: Text(
              context.tr(_error != null ? 'common.retry' : 'trust.more'),
            ),
          ),
      ],
    );
  }
}

class _SummaryCard extends StatelessWidget {
  const _SummaryCard({required this.page});

  final ReaderPage page;

  @override
  Widget build(BuildContext context) => GlassCard(
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        RatingBadge(average: page.average, reviews: page.count),
        const SizedBox(height: EcomsbdSpacing.sm),
        for (final MapEntry(key: stars, value: n) in page.bars.entries)
          Padding(
            padding: const EdgeInsets.only(bottom: EcomsbdSpacing.xs),
            child: Row(
              children: <Widget>[
                SizedBox(
                  width: 36,
                  child: Text(
                    '${localDigits(stars)} ★',
                    semanticsLabel: _starsSay(context, stars),
                  ),
                ),
                Expanded(
                  child: ExcludeSemantics(
                    child: LinearProgressIndicator(
                      value: n / page.count,
                      minHeight: 8,
                    ),
                  ),
                ),
                SizedBox(
                  width: 40,
                  child: Text(localDigits(n), textAlign: TextAlign.end),
                ),
              ],
            ),
          ),
        if (page.topTags.isNotEmpty) ...<Widget>[
          Text(context.tr('trust.mostSaid'), style: EcomsbdType.caption),
          _Tags(page.topTags),
        ],
      ],
    ),
  );
}

class _ReaderCard extends StatelessWidget {
  const _ReaderCard({required this.review});

  final ReaderReview review;

  @override
  Widget build(BuildContext context) {
    final side = review.byShop ? 'shop' : 'creator';
    // A shop's category or a creator's niche; one this build does not know
    // is left out: a reader never sees a code.
    final word =
        '${review.byShop ? 'onboarding.category' : 'trust.niche'}.${review.category}';
    final category = englishStrings.containsKey(word) ? context.tr(word) : null;
    final by = category == null
        ? context.tr('trust.by.$side')
        : context.tr('trust.by.${side}Of', <String, Object?>{
            'category': category,
          });
    final month = MaterialLocalizations.of(
      context,
    ).formatMonthYear(review.month);
    return GlassCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Text(
            starLine(review.stars),
            style: EcomsbdType.bodyStrong,
            semanticsLabel: _starsSay(context, review.stars),
          ),
          Text('$by · ${localDigits(month)}', style: EcomsbdType.caption),
          _Tags(review.tags),
          if (review.text != null)
            Text('“${review.text}”', style: EcomsbdType.body),
          if (review.textHidden)
            Text(context.tr('trust.textHidden'), style: EcomsbdType.caption),
          if (review.reply != null) _Reply(review.reply!),
        ],
      ),
    );
  }
}

class _Reply extends StatelessWidget {
  const _Reply(this.text);

  final String text;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsetsDirectional.only(
      start: EcomsbdSpacing.md,
      top: EcomsbdSpacing.xs,
    ),
    child: Text(
      '${context.tr('trust.reply.theirs')}: “$text”',
      style: EcomsbdType.body,
    ),
  );
}

/// "Reviews to write (n)" on a Home, only while there is one.
class ReviewsToWriteRow extends ConsumerWidget {
  const ReviewsToWriteRow({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final n = ref.watch(reviewCountProvider).asData?.value ?? 0;
    if (n == 0) return const SizedBox.shrink();
    return Padding(
      padding: const EdgeInsets.only(bottom: EcomsbdSpacing.md),
      child: ListCard(
        children: <Widget>[
          ListCardRow(
            key: const ValueKey<String>('reviews-to-write'),
            icon: Icons.rate_review_outlined,
            title: context.tr('trust.toWrite', <String, Object?>{
              'n': localDigits(n),
            }),
            trailing: Text(
              context.tr('trust.toWriteCta'),
              style: EcomsbdType.label,
            ),
            onTap: () => unawaited(
              Navigator.of(context).push(
                MaterialPageRoute<void>(
                  builder: (context) => HirePage(
                    title: context.tr('trust.deal.show'),
                    children: const <Widget>[
                      PendingReviewsCard(side: 'CREATOR'),
                      ReceivedReviewsCard(),
                    ],
                  ),
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }
}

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

/// Deals and hires open for this workspace's review; a tap opens [ReviewSheet].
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
                  title: item.title,
                  subtitle:
                      '${item.counterpart} · ${context.tr('trust.reviews.closes', <String, Object?>{'days': localDigits(daysLeft(item.closesAt))})}',
                  trailing: Text(
                    context.tr('trust.reviews.write'),
                    style: EcomsbdType.label,
                  ),
                  onTap: () => unawaited(
                    showModalBottomSheet<void>(
                      context: context,
                      isScrollControlled: true,
                      builder: (_) => ReviewSheet(
                        tags:
                            (item.hire ? hireReviewTags : reviewTags)[side] ??
                            const <String>[],
                        send: ({required stars, required tags, text}) =>
                            item.hire
                            ? ref
                                  .read(hireReviewRepositoryProvider)
                                  .write(
                                    item.id,
                                    stars: stars,
                                    tags: tags,
                                    text: text,
                                  )
                            : ref
                                  .read(trustRepositoryProvider)
                                  .write(
                                    contractId: item.id,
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
              child: GlassCard(
                child: ReviewBody(
                  review: review,
                  onChanged: () => ref.invalidate(reviewsProvider('received')),
                ),
              ),
            ),
      ],
    );
  }
}

/// One review for its two sides: stars, deal, tags and words (V5 deals and V6
/// hires); the reviewed side can reply once and report once.
class ReviewBody extends StatelessWidget {
  const ReviewBody({required this.review, required this.onChanged, super.key});

  final TrustReview review;
  final VoidCallback onChanged;

  Future<void> _answer(BuildContext context, {required bool reply}) async {
    final sent = await showModalBottomSheet<bool>(
      context: context,
      isScrollControlled: true,
      builder: (_) => AnswerReviewSheet(reviewId: review.id, reply: reply),
    );
    if (sent ?? false) onChanged();
  }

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
          semanticsLabel: <String>[
            _starsSay(context, review.stars),
            if (review.deal.isNotEmpty) review.deal,
          ].join(', '),
        ),
        if (review.counterpart.isNotEmpty)
          Text(review.counterpart, style: EcomsbdType.caption),
        _Tags(review.tags),
        if (review.text != null)
          Text('“${review.text}”', style: EcomsbdType.body),
        if (review.textMasked || review.replyMasked)
          Text(context.tr('trust.reviews.masked'), style: EcomsbdType.caption),
        if (review.moderation == 'TEXT_HIDDEN')
          Text(context.tr('trust.textHidden'), style: EcomsbdType.caption),
        if (review.moderation == 'REMOVED')
          Text(context.tr('trust.removed'), style: EcomsbdType.caption),
        if (review.reply != null) _Reply(review.reply!),
        if (review.reported)
          Text(context.tr('trust.reported'), style: EcomsbdType.caption),
        if (review.canReply || review.canReport)
          Wrap(
            spacing: EcomsbdSpacing.sm,
            children: <Widget>[
              if (review.canReply)
                OutlinedButton(
                  key: ValueKey<String>('reply-${review.id}'),
                  onPressed: () => unawaited(_answer(context, reply: true)),
                  child: Text(context.tr('trust.reply')),
                ),
              if (review.canReport)
                TextButton(
                  key: ValueKey<String>('report-${review.id}'),
                  onPressed: () => unawaited(_answer(context, reply: false)),
                  child: Text(context.tr('trust.report')),
                ),
            ],
          ),
      ],
    );
  }
}

/// One reply, or one report with its reason; pops `true` once sent.
class AnswerReviewSheet extends ConsumerStatefulWidget {
  const AnswerReviewSheet({
    required this.reviewId,
    required this.reply,
    super.key,
  });

  final String reviewId;
  final bool reply;

  @override
  ConsumerState<AnswerReviewSheet> createState() => _AnswerReviewSheetState();
}

class _AnswerReviewSheetState extends ConsumerState<AnswerReviewSheet> {
  final _text = TextEditingController();
  String? _reason;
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
    final repository = ref.read(trustRepositoryProvider);
    try {
      await (widget.reply
          ? repository.reply(widget.reviewId, _text.text)
          : repository.report(widget.reviewId, _reason!, _text.text));
      if (mounted) Navigator.of(context).pop(true);
    } on ApiError catch (error) {
      if (mounted) setState(() => _message = error.displayMessage);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final reply = widget.reply;
    final ready = reply ? _text.text.trim().isNotEmpty : _reason != null;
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
              context.tr(reply ? 'trust.reply' : 'trust.report.why'),
              style: EcomsbdType.sectionTitle,
            ),
            if (!reply)
              Wrap(
                spacing: EcomsbdSpacing.xs,
                runSpacing: EcomsbdSpacing.xs,
                children: <Widget>[
                  for (final reason in reportReasons)
                    ChoiceChip(
                      label: Text(context.tr('trust.report.$reason')),
                      selected: _reason == reason,
                      onSelected: (_) => setState(() => _reason = reason),
                    ),
                ],
              ),
            TextField(
              key: const ValueKey<String>('review-answer'),
              controller: _text,
              maxLength: replyMax,
              maxLines: 3,
              onChanged: (_) => setState(() {}),
              decoration: InputDecoration(
                labelText: context.tr(
                  reply ? 'trust.reply.text' : 'trust.report.note',
                ),
              ),
            ),
            Text(
              context.tr(reply ? 'trust.reply.final' : 'trust.report.hint'),
              style: EcomsbdType.caption,
            ),
            if (_message != null) Text(_message!, style: EcomsbdType.caption),
            const SizedBox(height: EcomsbdSpacing.sm),
            FilledButton(
              key: const ValueKey<String>('review-answer-send'),
              onPressed: _busy || !ready ? null : () => unawaited(_send()),
              child: Text(
                context.tr(reply ? 'trust.reply.send' : 'trust.report.send'),
              ),
            ),
          ],
        ),
      ),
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
        ..invalidate(reviewCountProvider)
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
                    tooltip: _starsSay(context, value),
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
