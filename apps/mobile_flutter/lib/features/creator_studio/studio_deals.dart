import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_error.dart';
import '../../core/money.dart';
import '../../data/market/deals.dart';
import '../../data/market/discovery.dart';
import '../../data/market/listings.dart';
import '../../design/components/pills.dart';
import '../../design/components/seller_blocks.dart';
import '../../design/components/states.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_locale.dart';
import '../../l10n/app_strings.dart';
import '../../widgets/brand/ecoms_logo_loader.dart';
import '../hire/hire_page.dart';
import '../market_deals/contract_tile.dart';
import '../market_deals/deal_video.dart';
import '../market_deals/deal_inbox.dart';

/// A deal as the creator sees it (V5 §5.3.3-4): what it pays, then the one
/// next step — take (one confirm), apply, accept an invite — and, once the
/// contract exists, the share panel.
class DealDetailScreen extends ConsumerStatefulWidget {
  const DealDetailScreen({
    required this.deal,
    this.where,
    this.confirm = false,
    super.key,
  });

  final FeedDeal deal;

  /// The feed position it was opened from; sent with take and apply.
  final FeedPosition? where;

  /// "Take this deal" was pressed on its card: the page opens at the confirm step.
  final bool confirm;

  @override
  ConsumerState<DealDetailScreen> createState() => _DealDetailScreenState();
}

class _DealDetailScreenState extends ConsumerState<DealDetailScreen> {
  bool _busy = false;
  late bool _confirming = widget.confirm;
  bool _followed = false;
  int _perWeek = 5;
  final TextEditingController _pitch = TextEditingController();
  String? _message;
  late final DiscoveryRepository _discovery;
  final DateTime _opened = DateTime.now();

  @override
  void initState() {
    super.initState();
    _discovery = ref.read(discoveryRepositoryProvider);
  }

  /// Time on the deal page, as a dwell bucket, when the creator leaves (§4.3).
  @override
  void dispose() {
    unawaited(
      _dwell(_discovery, <String, dynamic>{
        'type': 'dwell',
        'id': eventId(),
        'listing_id': widget.deal.id,
        'surface': widget.where?.surface ?? 'other',
        'dwell_bucket': dwellBucket(DateTime.now().difference(_opened)),
        'platform': defaultTargetPlatform == TargetPlatform.iOS
            ? 'ios'
            : 'android',
      }),
    );
    _pitch.dispose();
    super.dispose();
  }

  Future<void> _follow() async {
    try {
      await _discovery.follow(widget.deal.id);
      if (mounted) setState(() => _followed = true);
    } on ApiError catch (error) {
      if (mounted) setState(() => _message = error.displayMessage);
    }
  }

  void _openSimilar(DiscoveryPage page, DiscoveryDeal item) {
    unawaited(
      Navigator.of(context).push(
        MaterialPageRoute<void>(
          builder: (_) =>
              DealDetailScreen(deal: item.deal, where: page.where(item)),
        ),
      ),
    );
  }

  Future<void> _run(Future<void> Function(DealsRepository) action) async {
    setState(() {
      _busy = true;
      _message = null;
    });
    try {
      await action(ref.read(dealsRepositoryProvider));
      ref.invalidate(standingProvider(widget.deal.id));
    } on ApiError catch (error) {
      if (mounted) setState(() => _message = error.displayMessage);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _chat() async {
    final id = await ref
        .read(dealsRepositoryProvider)
        .openThread(widget.deal.id);
    if (!mounted) return;
    await Navigator.of(
      context,
    ).push(MaterialPageRoute<void>(builder: (_) => ThreadScreen(threadId: id)));
  }

  @override
  Widget build(BuildContext context) {
    final bangla = activeAppLocale == AppLocale.bn;
    final deal = widget.deal;
    final amount = Money(deal.perDeliveredPaisa).format();
    final standing = ref.watch(standingProvider(deal.id));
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
            eyebrow: deal.sellerName,
            title: deal.title(bangla: bangla),
            description: context.tr('deal.perDelivered', <String, Object?>{
              'amount': amount,
            }),
          ),
          if (_message != null)
            Padding(
              padding: const EdgeInsets.only(bottom: 8),
              child: Text(_message!, style: EcomsbdType.caption),
            ),
          standing.when(
            data: (value) => Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: <Widget>[
                // The header already says what one order pays; the next
                // step stays in the first screen, the details follow.
                _next(context, value, amount, bangla),
                const SizedBox(height: EcomsbdSpacing.md),
                if (deal.videoSeconds != null) DealVideoCard(deal: deal),
                _about(context, value),
              ],
            ),
            loading: () => const Center(child: EcomsLogoLoader(size: 72)),
            error: (_, _) => GlassCard(
              child: EmptyState(
                icon: Icons.local_offer_outlined,
                title: context.tr('mkt.loadFailed'),
                message: context.tr('mkt.studio.feed'),
                actionLabel: context.tr('common.retry'),
                onAction: () => ref.invalidate(standingProvider(deal.id)),
              ),
            ),
          ),
          ...ref
              .watch(similarDealsProvider(deal.id))
              .maybeWhen(
                data: (page) => page.items.isEmpty
                    ? const <Widget>[]
                    : <Widget>[
                        const SizedBox(height: EcomsbdSpacing.md),
                        GroupTitle(context.tr('disc.similar')),
                        ListCard(
                          children: <Widget>[
                            for (final item in page.items)
                              ListCardRow(
                                icon: Icons.local_offer_outlined,
                                title: item.deal.title(bangla: bangla),
                                subtitle:
                                    '${context.tr('deal.perDelivered', <String, Object?>{'amount': Money(item.deal.perDeliveredPaisa).format()})} · ${item.deal.sellerName}',
                                onTap: () => _openSimilar(page, item),
                              ),
                          ],
                        ),
                      ],
                orElse: () => const <Widget>[],
              ),
        ],
      ),
    );
  }

  /// Listings L9: what the creator earns, in plain lines; the estimate; the
  /// brief; "You qualify" from the listing's requirements (B3).
  Widget _about(BuildContext context, Standing value) {
    final deal = widget.deal;
    final terms = value.terms;
    final earn = terms == null
        ? deal.perDeliveredPaisa
        : earnFromTerms(terms, deal.pricePaisa);
    final amount = Money(earn).format();
    final discount = ((terms?['customer_discount_bps'] as num?) ?? 0).toInt();
    final rate = ((terms?['rate_bps'] as num?) ?? 0).toInt();
    final line = terms?['basis'] == 'FIXED'
        ? context.tr('ld.lineFixed', <String, Object?>{'amount': amount})
        : discount > 0
        ? context.tr('ld.linePct', <String, Object?>{
            'rate': hundredths(rate),
            'price': Money(buyerPricePaisa(deal.pricePaisa, discount)).format(),
            'pct': hundredths(discount),
          })
        : context.tr('ld.linePctFull', <String, Object?>{
            'rate': hundredths(rate),
            'price': Money(deal.pricePaisa).format(),
          });
    final muted = EcomsbdType.caption.copyWith(color: EcomsbdColors.muted);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        GlassCard(
          key: const ValueKey<String>('deal-earn'),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Text(
                context.tr('ld.youEarn', <String, Object?>{'amount': amount}),
                style: EcomsbdType.sectionTitle.copyWith(
                  color: EcomsbdColors.green,
                ),
              ),
              Text(context.tr('ld.perDelivered'), style: muted),
              const SizedBox(height: 8),
              Text('• $line', style: EcomsbdType.body),
              Text(
                '• ${context.tr('ld.lineDelivered')}',
                style: EcomsbdType.body,
              ),
              Text(
                '• ${context.tr('ld.lineHold', <String, Object?>{'days': value.holdDays})}',
                style: EcomsbdType.body,
              ),
              Slider(
                value: _perWeek.toDouble(),
                min: 1,
                max: 30,
                divisions: 29,
                label: '$_perWeek',
                onChanged: (v) => setState(() => _perWeek = v.round()),
              ),
              Text(
                context.tr('ld.calc', <String, Object?>{
                  'n': _perWeek,
                  'amount': Money(earn * _perWeek * 4).format(),
                }),
                style: muted,
              ),
            ],
          ),
        ),
        if (value.briefPoints.isNotEmpty) ...<Widget>[
          const SizedBox(height: EcomsbdSpacing.md),
          GlassCard(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Text(context.tr('ld.brief'), style: EcomsbdType.bodyStrong),
                const SizedBox(height: 6),
                for (final (index, point) in value.briefPoints.indexed)
                  Text('${index + 1}. $point', style: EcomsbdType.body),
              ],
            ),
          ),
        ],
        if (value.qualify.isNotEmpty) ...<Widget>[
          const SizedBox(height: EcomsbdSpacing.md),
          GlassCard(
            key: const ValueKey<String>('deal-qualify'),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Text(
                  value.qualifies
                      ? '${context.tr('ld.qualify')} ✓'
                      : context.tr('ld.qualifyNot'),
                  style: EcomsbdType.bodyStrong,
                ),
                const SizedBox(height: 6),
                for (final check in value.qualify)
                  Text(
                    '${check.ok ? '✓' : '✗'} ${context.tr('ld.q.${check.key}', <String, Object?>{'need': check.need, 'have': check.have})}',
                    style: EcomsbdType.body.copyWith(
                      color: check.ok ? EcomsbdColors.green : EcomsbdColors.red,
                    ),
                  ),
              ],
            ),
          ),
        ],
      ],
    );
  }

  Widget _next(
    BuildContext context,
    Standing value,
    String amount,
    bool bangla,
  ) {
    final live = value.live;
    final children = <Widget>[];
    if (live != null) {
      children.add(
        ContractTile(
          contract: live,
          side: 'CREATOR',
          onChanged: () => ref.invalidate(standingProvider(widget.deal.id)),
        ),
      );
    } else if (!value.ready) {
      children.add(Text(context.tr('deal.notReady'), style: EcomsbdType.body));
    } else if (value.inviteId != null) {
      children.addAll(<Widget>[
        Text(context.tr('deal.invite.title'), style: EcomsbdType.sectionTitle),
        const SizedBox(height: 8),
        if (value.inviteFull)
          Text(context.tr('deal.invite.full'), style: EcomsbdType.body)
        else
          FilledButton(
            onPressed: _busy
                ? null
                : () => unawaited(
                    _run((repo) => repo.acceptInvite(value.inviteId!)),
                  ),
            child: Text(context.tr('deal.invite.accept')),
          ),
        TextButton(
          onPressed: _busy
              ? null
              : () => unawaited(
                  _run((repo) => repo.declineInvite(value.inviteId!)),
                ),
          child: Text(
            context.tr(
              value.inviteFull ? 'deal.invite.dismiss' : 'deal.invite.decline',
            ),
          ),
        ),
      ]);
    } else if (value.eligibilityProblem != null) {
      children.add(
        Text(context.tr('deal.notEligible'), style: EcomsbdType.body),
      );
    } else if (value.dealMode == 'APPROVAL') {
      children.add(
        value.applicationState == 'PENDING'
            ? Text(context.tr('deal.applied'), style: EcomsbdType.body)
            : Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: <Widget>[
                  TextField(
                    key: const ValueKey<String>('deal-pitch'),
                    controller: _pitch,
                    maxLength: 500,
                    maxLines: 3,
                    decoration: InputDecoration(
                      labelText: context.tr('ld.pitch'),
                    ),
                  ),
                  FilledButton(
                    onPressed: _busy || !value.qualifies
                        ? null
                        : () => unawaited(
                            _run(
                              (repo) => repo.apply(
                                widget.deal.id,
                                note: _pitch.text.trim().isEmpty
                                    ? null
                                    : _pitch.text.trim(),
                                where: widget.where?.toJson(),
                              ),
                            ),
                          ),
                    child: Text(context.tr('ld.apply')),
                  ),
                ],
              ),
      );
    } else if (_confirming) {
      children.add(
        GlassCard(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: <Widget>[
              Text(
                context.tr('deal.confirmTitle'),
                style: EcomsbdType.sectionTitle,
              ),
              const SizedBox(height: 6),
              Text(
                context.tr('deal.confirmBody', <String, Object?>{
                  'amount': amount,
                }),
                style: EcomsbdType.body,
              ),
              const SizedBox(height: EcomsbdSpacing.md),
              FilledButton(
                onPressed: _busy
                    ? null
                    : () => unawaited(
                        _run(
                          (repo) => repo.take(
                            widget.deal.id,
                            where: widget.where?.toJson(),
                          ),
                        ),
                      ),
                child: Text(context.tr('deal.confirm')),
              ),
            ],
          ),
        ),
      );
    } else {
      children.add(
        FilledButton(
          onPressed: value.qualifies
              ? () => setState(() => _confirming = true)
              : null,
          child: Text(context.tr('ld.take')),
        ),
      );
    }
    if (value.ready) {
      children.add(
        TextButton(
          onPressed: _busy ? null : () => unawaited(_chat()),
          child: Text(context.tr('deal.message')),
        ),
      );
    }
    children.add(
      TextButton(
        onPressed: _followed ? null : () => unawaited(_follow()),
        child: Text(context.tr(_followed ? 'disc.following' : 'disc.follow')),
      ),
    );
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: children,
    );
  }
}

/// "My deals" (V5 §5.3.6): invites waiting for an answer, then every contract.
class MyDealsView extends ConsumerWidget {
  const MyDealsView({super.key, this.reviewsFor});

  /// The deal a review notice is about.
  final String? reviewsFor;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final invites =
        ref.watch(dealRequestsProvider('invites')).asData?.value ??
        const <DealRequest>[];
    final pending = invites.where((invite) => invite.state == 'PENDING');
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        if (pending.isNotEmpty) ...<Widget>[
          GroupTitle(context.tr('deal.invites')),
          for (final invite in pending) _InviteCard(invite: invite),
          const SizedBox(height: EcomsbdSpacing.md),
        ],
        ref
            .watch(contractsProvider)
            .when(
              data: (contracts) => contracts.isEmpty
                  ? GlassCard(
                      child: EmptyState(
                        icon: Icons.handshake_outlined,
                        title: context.tr('deal.mine.empty'),
                        message: context.tr('mkt.studio.deals'),
                      ),
                    )
                  : ContractTiles(
                      contracts: contracts,
                      side: 'CREATOR',
                      reviewsFor: reviewsFor,
                    ),
              loading: () => const Center(child: EcomsLogoLoader(size: 72)),
              error: (_, _) => GlassCard(
                child: EmptyState(
                  icon: Icons.handshake_outlined,
                  title: context.tr('mkt.loadFailed'),
                  message: context.tr('mkt.studio.deals'),
                  actionLabel: context.tr('common.retry'),
                  onAction: () => ref.invalidate(contractsProvider),
                ),
              ),
            ),
      ],
    );
  }
}

/// [MyDealsView] as its own screen: where a deal's review notice leads.
class StudioDealsPage extends StatelessWidget {
  const StudioDealsPage({required this.reviewsFor, super.key});

  final String reviewsFor;

  @override
  Widget build(BuildContext context) => HirePage(
    title: context.tr('priv.creatorDeals'),
    children: <Widget>[MyDealsView(reviewsFor: reviewsFor)],
  );
}

/// One invite: what it pays, the deal itself to read first, and the yes.
class _InviteCard extends ConsumerStatefulWidget {
  const _InviteCard({required this.invite});

  final DealRequest invite;

  @override
  ConsumerState<_InviteCard> createState() => _InviteCardState();
}

class _InviteCardState extends ConsumerState<_InviteCard> {
  bool _busy = false;
  String? _error;

  Future<void> _answer(Future<void> Function(DealsRepository repo) send) async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await send(ref.read(dealsRepositoryProvider));
      ref
        ..invalidate(dealRequestsProvider('invites'))
        ..invalidate(contractsProvider);
    } on ApiError catch (error) {
      if (mounted) setState(() => _error = error.displayMessage);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final invite = widget.invite;
    final extras = offerExtras(invite.terms, context.tr);
    return GlassCard(
      margin: const EdgeInsets.only(bottom: EcomsbdSpacing.sm),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Text(
            invite.title(bangla: activeAppLocale == AppLocale.bn),
            style: EcomsbdType.sectionTitle,
          ),
          const SizedBox(height: 4),
          Text(
            <String>[
              if (invite.counterpart.name.isNotEmpty) invite.counterpart.name,
              if (invite.terms != null) rateLabel(invite.terms),
              if (invite.perDeliveredPaisa case final int paisa)
                context.tr('deal.perDelivered', <String, Object?>{
                  'amount': Money(paisa).format(),
                }),
            ].join(' · '),
            style: EcomsbdType.caption,
          ),
          if (extras.isNotEmpty)
            Text(extras.join(' · '), style: EcomsbdType.caption),
          if (_error != null)
            Text(
              '${context.tr('common.notDone')} $_error',
              style: EcomsbdType.caption.copyWith(color: EcomsbdColors.red),
            ),
          if (invite.dealFull)
            Text(context.tr('deal.invite.full'), style: EcomsbdType.body),
          const SizedBox(height: 8),
          Wrap(
            spacing: 8,
            children: <Widget>[
              if (invite.dealFull)
                OutlinedButton(
                  onPressed: _busy
                      ? null
                      : () => unawaited(
                          _answer((repo) => repo.declineInvite(invite.id)),
                        ),
                  child: Text(context.tr('deal.invite.dismiss')),
                )
              else
                FilledButton(
                  onPressed: _busy
                      ? null
                      : () => unawaited(
                          _answer((repo) => repo.acceptInvite(invite.id)),
                        ),
                  child: Text(context.tr('deal.invite.accept')),
                ),
              if (invite.deal case final FeedDeal deal)
                TextButton(
                  onPressed: () => unawaited(
                    Navigator.of(context).push(
                      MaterialPageRoute<void>(
                        builder: (_) => DealDetailScreen(deal: deal),
                      ),
                    ),
                  ),
                  child: Text(context.tr('deal.open')),
                ),
            ],
          ),
        ],
      ),
    );
  }
}

Future<void> _dwell(
  DiscoveryRepository repository,
  Map<String, dynamic> event,
) async {
  try {
    await repository.events(<Map<String, dynamic>>[event]);
  } on Object {
    // A counter, not a record.
  }
}
