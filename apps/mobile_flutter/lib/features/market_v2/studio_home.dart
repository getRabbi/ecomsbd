import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/photo.dart';
import '../../data/last_answers.dart';
import '../../data/market/deals.dart';
import '../../data/market/market.dart' show creatorProfileProvider;
import '../../data/market/market_v2.dart';
import '../../data/market/market_v2_api.dart';
import '../../data/market/trust.dart';
import '../../data/network/network_access.dart' hide Json;
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import '../hire/hire_page.dart' show HirePage, showNotDone;
import '../hire/hire_screens.dart' show HiresScreen;
import '../market_deals/contract_tile.dart' show SharePanel;
import '../market_deals/deal_inbox.dart' show DealInboxList;
import '../market_trust/trust_views.dart' show openReviewsToWrite;
import '../network/network_widgets.dart' show BrandsScreen;
import 'creator_parts.dart' show shortDay;
import 'mv_ui.dart';
import 'sold_and_budget.dart' show notThere;
import 'shop_page_screen.dart';

/// Creator Home of Marketplace V2 on the phone: each block from real data only (D1, D13).

/// The side of a profile photo: the server keeps nothing larger.
const int _photoSide = 1600;

/// An approved creator without a photo: one card that asks for it and takes it here (D11).
class PhotoCard extends ConsumerStatefulWidget {
  const PhotoCard({super.key});

  @override
  ConsumerState<PhotoCard> createState() => _PhotoCardState();
}

class _PhotoCardState extends ConsumerState<PhotoCard> {
  bool _busy = false;
  bool _bad = false;
  Object? _error;

  Future<void> _send() async {
    final done = context.mv('mv.st.photoSaved');
    final picked = await ref.read(photoPickerProvider)();
    if (picked == null || !mounted) return;
    setState(() {
      _busy = true;
      _bad = false;
      _error = null;
    });
    try {
      final photo = await redrawPhoto(
        picked,
        maxWidth: _photoSide,
        maxHeight: _photoSide,
      );
      if (photo == null) {
        if (mounted) setState(() => _bad = true);
        return;
      }
      await ref.read(marketV2RepositoryProvider).setProfilePhoto(photo);
      if (!mounted) return;
      mvToast(context, done);
      ref
        ..invalidate(networkAccessProvider)
        ..invalidate(creatorProfileProvider);
    } on Object catch (error) {
      if (mounted) setState(() => _error = error);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => MvPanel(
    key: const ValueKey<String>('studio-photo'),
    color: EcomsbdColors.studioSoft,
    children: <Widget>[
      MvHead(context.mv('mv.st.photo'), sub: context.mv('mv.st.photoBody')),
      if (_bad) MvNote(context.mv('mv.c.photoBad'), bad: true),
      if (_error != null) MvError(_error!),
      MvButton.main(
        context.mv(_busy ? 'mv.c.posting' : 'mv.c.photo'),
        key: const ValueKey<String>('studio-photo-pick'),
        onPressed: _busy ? null : () => unawaited(_send()),
      ),
    ],
  );
}

/// The money: the sum nearest to the creator, then each step it stands at. A step without
/// money is left out; what a step means is written under the sum.
class MoneyPanel extends ConsumerWidget {
  const MoneyPanel({required this.onNavigate, super.key});

  final ValueChanged<String> onNavigate;

  static String? _about(BuildContext context, PipelineStep step) =>
      switch (step) {
        PipelineStep(held: true, step: MoneyStep.due) => context.mv(
          'st.about.dueEscrow',
        ),
        PipelineStep(held: true) => null,
        _ => context.mv('st.about.${step.step.name}'),
      };

  static String _name(BuildContext context, PipelineStep step) =>
      switch (step) {
        PipelineStep(held: true, step: MoneyStep.due) => context.mv(
          'se.available',
        ),
        PipelineStep(held: true) => context.mv('wd.withdrawn'),
        _ => context.mv('mv.st.${step.step.name}'),
      };

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final answer = ref.orLast(
      ref.watch(earningsSummaryProvider),
      '/market/earnings/summary',
      EarningsSummary.fromJson,
    );
    final data = answer.valueOrNull;
    if (data == null) {
      return answer.hasError
          ? MvPanel(
              children: <Widget>[
                MvError(
                  answer.error!,
                  onRetry: () => ref.invalidate(earningsSummaryProvider),
                ),
              ],
            )
          : const MvWait(height: 300);
    }
    const soft = Color(0xFFC7D3E0);
    final steps = homeSteps(data, DateTime.now());
    final main = currentStep(steps);
    final about = main == null ? null : _about(context, main);
    final boxes = steps.where((step) => step.hasMoney).toList();
    final note = mvSoft.copyWith(color: soft);
    return MvPanel(
      key: const ValueKey<String>('studio-earnings'),
      color: EcomsbdColors.navyMid,
      children: <Widget>[
        if (main == null) ...<Widget>[
          MvHead(context.mv('mv.st.noMoney'), color: Colors.white),
          Text(context.mv('mv.st.noMoneyBody'), style: note),
          MvButton.main(
            context.mv('st.findDeal'),
            onPressed: () => onNavigate('opportunities'),
          ),
        ] else ...<Widget>[
          Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Semantics(
                header: true,
                child: Text(_name(context, main), style: note),
              ),
              Text(
                context.taka(main.paisa),
                style: EcomsbdType.screenTitle.copyWith(
                  fontSize: 40,
                  color: Colors.white,
                ),
              ),
            ],
          ),
          if (boxes.length > 1)
            for (var i = 0; i < boxes.length; i += 2)
              MvEqualRow(
                children: <Widget>[
                  for (final step in boxes.skip(i).take(2))
                    _box(context, step, on: step.step == main.step),
                  if (i + 1 == boxes.length) const SizedBox.shrink(),
                ],
              ),
          if (about != null) Text(about, style: note),
          MvButton(
            context.mv('mv.st.allOrders'),
            key: const ValueKey<String>('studio-all-orders'),
            onPressed: () => onNavigate('earnings'),
          ),
        ],
        Text(
          context.mv(data.escrow ? 'st.escrowLine' : 'st.directLine'),
          style: note.copyWith(fontSize: 12.5),
        ),
      ],
    );
  }

  Widget _box(BuildContext context, PipelineStep step, {required bool on}) {
    final count = <String, Object?>{'n': step.count};
    return MvBox(
      key: ValueKey<String>('money-${step.step.name}'),
      value: context.taka(step.paisa),
      label: _name(context, step),
      note: <String>[
        if (step.step == MoneyStep.hold && step.safeInDays != null)
          context.mv('mv.st.safeIn', <String, Object?>{'n': step.safeInDays}),
        if (step.step != MoneyStep.hold && step.count > 0)
          context.mv(
            step.step == MoneyStep.way ? 'mv.st.parcels' : 'earn.count',
            count,
          ),
        if (step.hires > 0)
          context.mv('earn.hires', <String, Object?>{'n': step.hires}),
      ].join(' · '),
      color: on ? Colors.white : EcomsbdColors.navyHeroUpper,
      ink: on ? EcomsbdColors.ink : Colors.white,
      soft: on ? EcomsbdColors.soft : const Color(0xFFC7D3E0),
      onTap: step.count == 0 && step.hires > 0
          ? opens(context, () => const HiresScreen())
          : () => onNavigate('earnings'),
    );
  }
}

const Map<String, IconData> _jobIcons = <String, IconData>{
  'draft': Icons.upload_file_outlined,
  'offer': Icons.campaign_outlined,
  'message': Icons.forum_outlined,
  'statement': Icons.receipt_long_outlined,
  'milestone': Icons.payments_outlined,
  'invite': Icons.storefront_outlined,
  'review': Icons.star_outline_rounded,
};

/// One row per thing somebody waits for; the first is the one to do first.
class WaitingForYou extends ConsumerWidget {
  const WaitingForYou({required this.onNavigate, super.key});

  final ValueChanged<String> onNavigate;

  void _open(BuildContext context, String key) => switch (key) {
    'message' => opens(
      context,
      () => HirePage(
        title: context.tr('net.messages'),
        children: const <Widget>[DealInboxList()],
      ),
    )(),
    'statement' => onNavigate('earnings'),
    'invite' => onNavigate('work'),
    'review' => openReviewsToWrite(context),
    _ => opens(context, () => const HiresScreen())(),
  };

  (String, String) _words(BuildContext context, Json counts, OpenJob job) {
    final n = <String, Object?>{'n': job.count};
    if (job.key == 'message') {
      return (
        context.mv('mv.w.message', <String, Object?>{
          'shop': counts['unread_from'] ?? context.mv('mv.shop'),
        }),
        context.mv('mv.w.message.sub', n),
      );
    }
    if (job.key != 'draft') {
      return (
        context.mv('mv.w.${job.key}', n),
        context.mv('mv.w.${job.key}.sub'),
      );
    }
    final due = DateTime.tryParse('${counts['draft_due_at']}');
    return (
      context.mv(
        'mv.w.draft.${draftDue(due, DateTime.now())}',
        <String, Object?>{
          'title': counts['draft_title'] ?? '',
          'date': due == null ? '' : shortDay(context, due),
        },
      ).trim(),
      job.count > 1
          ? context.mv('mv.w.draft.more', <String, Object?>{'n': job.count - 1})
          : context.mv('mv.w.draft.sub'),
    );
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final answer = ref.orLast(
      ref.watch(creatorCountsProvider),
      '/market/creator/counts',
      (json) => json,
    );
    final counts = answer.valueOrNull;
    if (counts == null && notThere(answer.error)) {
      return const SizedBox.shrink();
    }
    int number(String key) => (counts?[key] as num?)?.toInt() ?? 0;
    // Only a creator with a deal or a hire can have a review to write.
    final reviews = number('contracts') + number('hires') > 0
        ? ref
                  .orLast(
                    ref.watch(reviewCountProvider),
                    '/market/reviews/count',
                    (json) => (json['pending'] as num?)?.toInt() ?? 0,
                  )
                  .valueOrNull ??
              0
        : 0;
    final jobs = counts == null
        ? const <OpenJob>[]
        : creatorJobs(counts, toReview: reviews);
    return MvPanel(
      key: const ValueKey<String>('studio-waiting'),
      children: <Widget>[
        MvHead(
          context.mv('mv.w.title'),
          sub: jobs.isEmpty
              ? null
              : context.mv('mv.w.things', <String, Object?>{'n': jobs.length}),
        ),
        if (counts == null)
          answer.hasError
              ? MvError(
                  answer.error!,
                  onRetry: () => ref.invalidate(creatorCountsProvider),
                )
              : const MvWait(height: 120)
        else if (jobs.isEmpty)
          Text(context.mv('mv.w.none'), style: mvSoft),
        for (final (i, job) in jobs.indexed)
          MvLine(
            key: ValueKey<String>('waiting-${job.key}'),
            lead: MvMark(_jobIcons[job.key]!),
            title: _words(context, counts!, job).$1,
            sub: _words(context, counts, job).$2,
            action: MvButton(
              context.mv('mv.w.${job.key}.cta'),
              look: i == 0 ? MvLook.main : MvLook.plain,
              onPressed: () => _open(context, job.key),
            ),
          ),
      ],
    );
  }
}

/// A chip per running deal: its link and code, what they brought, and one press to copy both.
class ShareAndEarn extends ConsumerStatefulWidget {
  const ShareAndEarn({super.key});

  @override
  ConsumerState<ShareAndEarn> createState() => _ShareAndEarnState();
}

class _ShareAndEarnState extends ConsumerState<ShareAndEarn> {
  String? _picked;
  String? _copied;
  bool _more = false;

  Future<void> _copy(Contract contract, String code, String? promo) async {
    final done = context.mv('mv.e.copied');
    await Clipboard.setData(
      ClipboardData(
        text: shareCaption(
          contract.title(bangla: context.bangla),
          code,
          promo: promo,
          bangla: context.bangla,
        ),
      ),
    );
    if (!mounted) return;
    setState(() => _copied = contract.id);
    mvToast(context, done);
  }

  @override
  Widget build(BuildContext context) {
    final active = <Contract>[
      for (final item
          in ref
                  .orLast(
                    ref.watch(contractsProvider),
                    '/market/contracts',
                    contractsOf,
                  )
                  .valueOrNull ??
              const <Contract>[])
        if (item.status == 'ACTIVE' && !item.offAir && item.linkCode != null)
          item,
    ];
    final contract =
        active.where((item) => item.id == _picked).firstOrNull ??
        active.firstOrNull;
    if (contract == null) return const SizedBox.shrink();
    final bangla = context.bangla;
    final code = contract.linkCode!;
    final promo = contract.promoActive ? contract.promoCode : null;
    final discount =
        ((contract.terms['customer_discount_bps'] as num?)?.toInt() ?? 0) / 100;
    // Three zeros say nothing about a deal taken today; an older API leaves numbers out.
    final known = <(int, String)>[
      (
        contract.humanClicks,
        context.mv('mv.e.clicks', <String, Object?>{'n': contract.humanClicks}),
      ),
      if (contract.orders case final int n)
        (n, context.mv('mv.h.orders', <String, Object?>{'n': n})),
      if (contract.delivered case final int n) (n, context.mv('mv.delivered')),
    ];
    return MvPanel(
      key: const ValueKey<String>('studio-sharekit'),
      children: <Widget>[
        MvHead(context.mv('mv.e.title')),
        if (active.length > 1)
          MvRail(
            gap: 8,
            children: <Widget>[
              for (final item in active.take(6))
                ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 230),
                  child: MvChip(
                    item.title(bangla: bangla),
                    on: item.id == contract.id,
                    onTap: () => setState(() => _picked = item.id),
                  ),
                ),
            ],
          )
        else
          Text(contract.title(bangla: bangla), style: mvStrong),
        Container(
          padding: const EdgeInsets.all(12),
          decoration: const BoxDecoration(
            color: EcomsbdColors.cell,
            borderRadius: BorderRadius.all(Radius.circular(12)),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Text('ecomsbd.com/go/$code', style: mvStrong),
              if (promo != null)
                Text(
                  discount > 0
                      ? context.mv('mv.e.code', <String, Object?>{
                          'code': promo,
                          'pct': discount == discount.roundToDouble()
                              ? discount.round()
                              : discount,
                        })
                      : context.mv('mv.e.codeOnly', <String, Object?>{
                          'code': promo,
                        }),
                  style: mvSoft,
                ),
            ],
          ),
        ),
        if (known.any((cell) => cell.$1 > 0))
          MvColumn(
            gap: 6,
            children: <Widget>[
              MvNumbers(<(String, String)>[
                for (final (n, label) in known) (context.digits(n), label),
              ]),
              Text(
                context.mv('mv.e.sofar'),
                style: mvSoft.copyWith(fontSize: 12.5),
              ),
            ],
          ),
        MvButton.main(
          context.mv(_copied == contract.id ? 'mv.e.copied' : 'mv.e.copy'),
          key: const ValueKey<String>('share-copy'),
          onPressed: () => unawaited(_copy(contract, code, promo)),
        ),
        Semantics(
          expanded: _more,
          child: MvLink(
            context.mv('mv.e.more'),
            key: const ValueKey<String>('share-more'),
            color: EcomsbdColors.soft,
            onPressed: () => setState(() => _more = !_more),
          ),
        ),
        if (_more)
          SharePanel(
            key: ValueKey<String>('share-${contract.id}'),
            title: contract.title(bangla: bangla),
            code: code,
            contractId: contract.id,
            promo: promo,
          ),
      ],
    );
  }
}

/// What is left to the next level and, for who joined the list, this month's place.
class LevelPanel extends ConsumerWidget {
  const LevelPanel({required this.onSee, super.key});

  final VoidCallback onSee;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final data = ref
        .orLast(ref.watch(trustProvider), '/market/trust', Trust.fromJson)
        .valueOrNull;
    if (data == null || data.kind != 'CREATOR') return const SizedBox.shrink();
    String named(String? code) => context.maybe('trust.level.$code') ?? '';
    final next = data.nextLevel;
    final least = data.nextMinDelivered ?? 0;
    final title = next != null && data.deliveredToGo > 0
        ? context.mv('mv.l.next', <String, Object?>{
            'n': data.deliveredToGo,
            'level': next,
            'name': named(data.nextLevelName),
          })
        : context.mv('mv.l.now', <String, Object?>{
            'level': data.level,
            'name': named(data.levelName),
          });
    final done = next == null
        ? 1.0
        : (data.delivered / (least < 1 ? 1 : least)).clamp(0.0, 1.0);
    final now = inDhaka(DateTime.now());
    final month = '${now.year}-${now.month.toString().padLeft(2, '0')}';
    // Last month's place is not this month's.
    final place = data.leaderboardOptIn && data.place?.month == month
        ? data.place
        : null;
    return MvPanel(
      key: const ValueKey<String>('studio-level'),
      children: <Widget>[
        MvHead(title),
        ClipRRect(
          borderRadius: EcomsbdRadii.round,
          child: LinearProgressIndicator(
            value: done,
            minHeight: 10,
            color: EcomsbdColors.studio,
            backgroundColor: EcomsbdColors.trackLight,
            semanticsLabel: title,
          ),
        ),
        Text(
          next == null
              ? context.mv('st.topLevel')
              : context.maybe('trust.level.unlocks.$next') ?? '',
          style: mvSoft,
        ),
        if (place != null)
          MvLine(
            lead: ExcludeSemantics(
              child: CircleAvatar(
                radius: 21,
                backgroundColor: EcomsbdColors.studioSoft,
                child: Text(
                  context.digits(place.rank),
                  style: mvStrong.copyWith(color: EcomsbdColors.studioInk),
                ),
              ),
            ),
            title: context.mv('mv.l.rank', <String, Object?>{'n': place.rank}),
            sub: context.mv('mv.l.rankOf', <String, Object?>{'n': place.of}),
          ),
        MvLink(
          context.mv('mv.l.see'),
          key: const ValueKey<String>('studio-see-level'),
          onPressed: onSee,
        ),
      ],
    );
  }
}

/// How many shops looked, never which ones (D7); under five of them, shops to follow.
class ProfileViews extends ConsumerStatefulWidget {
  const ProfileViews({required this.onEdit, super.key});

  final VoidCallback onEdit;

  @override
  ConsumerState<ProfileViews> createState() => _ProfileViewsState();
}

class _ProfileViewsState extends ConsumerState<ProfileViews> {
  final Set<String> _followed = <String>{};

  Future<void> _follow(String id) async {
    try {
      await ref.read(networkRepositoryProvider).follow(id, on: true);
      if (mounted) setState(() => _followed.add(id));
    } on Object catch (error) {
      if (mounted) showNotDone(context, error);
    }
  }

  @override
  Widget build(BuildContext context) {
    final data = ref
        .orLast(
          ref.watch(profileViewsProvider),
          '/network/profile-views',
          (json) => json,
        )
        .valueOrNull;
    if (data == null) return const SizedBox.shrink();
    final shops = (data['shops'] as num?)?.toInt();
    if (shops != null) {
      final days = context.mv('mv.v.days', <String, Object?>{
        'n': data['days'],
      });
      return MvPanel(
        key: const ValueKey<String>('studio-views'),
        children: <Widget>[
          MvHead(
            context.mv('mv.v.title', <String, Object?>{'n': shops}),
            sub: '$days. ${context.mv('mv.v.body')}',
          ),
          MvButton(context.mv('mv.v.edit'), onPressed: widget.onEdit),
        ],
      );
    }
    final rows = jsonRows(data['suggested']);
    if (rows.isEmpty) return const SizedBox.shrink();
    return MvPanel(
      key: const ValueKey<String>('studio-shops'),
      children: <Widget>[
        MvHead(
          context.mv('mv.v.like'),
          trailing: MvLink(
            context.mv('mv.v.all'),
            onPressed: opens(context, () => const BrandsScreen()),
            end: true,
          ),
        ),
        for (final row in rows) _shop(context, row),
      ],
    );
  }

  Widget _shop(BuildContext context, Json row) {
    final id = '${row['seller_tenant_id']}';
    final name = '${row['name'] ?? ''}';
    final category = row['category'] as String?;
    final deals = (row['live_deals'] as num?)?.toInt() ?? 0;
    final on = _followed.contains(id);
    final open = opens(context, () => ShopPageScreen(shopId: id));
    return MvLine(
      key: ValueKey<String>('suggested-$id'),
      onTap: open,
      lead: MvThumb(
        name: name,
        url: row['logo_url'] as String?,
        niche: category,
        size: 48,
      ),
      title: name,
      sub: <String>[
        ?context.shopKind(category),
        if (deals > 0) context.mv('mv.v.deals', <String, Object?>{'n': deals}),
      ].join(' · '),
      action: MvButton(
        context.mv(on ? 'mv.following' : 'mv.follow'),
        onPressed: on ? null : () => unawaited(_follow(id)),
      ),
    );
  }
}
