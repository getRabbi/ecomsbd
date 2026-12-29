import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_error.dart';
import '../../core/money.dart';
import '../../data/billing/billing_providers.dart';
import '../../data/billing/models.dart';
import '../../data/market/market_v2.dart' show inDigits;
import '../../design/components/badges.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import '../../widgets/brand/ecoms_logo_loader.dart';
import '../shared/data_state.dart';
import 'fee_widgets.dart';
import 'pack_shop.dart';
import 'plans_card.dart';

/// Days before a change that costs more may start (the Pricing Book's notice rule).
const int _noticeDays = 7;

void openWorkstation(BuildContext context) => unawaited(
  Navigator.of(
    context,
  ).push(MaterialPageRoute<void>(builder: (_) => const WorkstationScreen())),
);

/// "Top up" from a limit error, a paused campaign, the call settings or the low-balance
/// notice: the same page, with what is left and the packs first.
void openTopUp(BuildContext context) => unawaited(
  Navigator.of(context).push(
    MaterialPageRoute<void>(
      builder: (_) => const WorkstationScreen(topUp: true),
    ),
  ),
);

/// What is free, the plans, SMS and calls left, offers, codes and packs (fees program P6,
/// plans program Q3). The workstation itself stays free on every plan.
class WorkstationScreen extends ConsumerWidget {
  const WorkstationScreen({this.topUp = false, super.key});

  /// Opened from a Top up button: credit and packs come first.
  final bool topUp;

  static const List<String> _included = <String>[
    'orders',
    'couriers',
    'team',
    'profit',
    'stock',
    'whatsapp',
  ];

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final owner = ref.watch(canManageBillingProvider);
    final pricing = ref.watch(publicPricingProvider).valueOrNull;
    final shelf = owner ? ref.watch(packShelfProvider) : null;
    final data = shelf?.valueOrNull;
    final packs = <Widget>[
      if (owner) const CreditBars(),
      if (data != null && !data.freeNow) PackShop(shelf: data),
    ];
    return DetailScaffold(
      title: context.tr('fee.title'),
      children: <Widget>[
        Text(
          context.tr('fee.subtitle'),
          style: EcomsbdType.body.copyWith(color: EcomsbdColors.muted),
        ),
        const FeeChangeBanner(),
        if (topUp) ...packs,
        if (owner) const PlansCard(),
        SectionHeader(title: context.tr('fee.included')),
        GlassCard(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: <Widget>[
              for (final item in _included)
                Padding(
                  padding: const EdgeInsets.only(bottom: EcomsbdSpacing.xs),
                  child: Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: <Widget>[
                      Icon(Icons.check_rounded, size: 18, color: Tone.good.ink),
                      const SizedBox(width: EcomsbdSpacing.sm),
                      Expanded(
                        child: Text(
                          context.tr('fee.included.$item'),
                          style: EcomsbdType.body,
                        ),
                      ),
                    ],
                  ),
                ),
              if (pricing != null)
                Text(
                  context.tr(
                    pricing.payoutFeeBps > 0 ? 'fee.onlyPayout' : 'fee.only',
                    <String, Object?>{
                      'rate': percentOfBps(pricing.sellerFeeBps),
                      'payout': inDigits(
                        percentOfBps(pricing.payoutFeeBps),
                        bangla: isBangla(context),
                      ),
                    },
                  ),
                  style: EcomsbdType.caption,
                ),
            ],
          ),
        ),
        if (shelf != null) ...<Widget>[
          SectionHeader(title: context.tr('fee.creditTitle')),
          shelf.when(
            skipLoadingOnReload: true,
            skipLoadingOnRefresh: true,
            loading: () => const Center(child: EcomsLogoLoader(size: 72)),
            error: (error, _) => ErrorStateCard(
              error: error is ApiError ? error : ApiError.unexpected(error),
              onRetry: () => ref.invalidate(packShelfProvider),
            ),
            data: (value) => _Credit(lines: value.credit, pricing: pricing),
          ),
        ],
        SectionHeader(title: context.tr('fee.offersTitle')),
        _Offers(owner: owner),
        if (!topUp) ...packs,
      ],
    );
  }
}

class _Credit extends StatelessWidget {
  const _Credit({required this.lines, required this.pricing});

  final List<CreditLine> lines;
  final PublicPricing? pricing;

  @override
  Widget build(BuildContext context) {
    final metered = lines.any((line) => line.metered);
    final book = pricing;
    return GlassCard(
      key: const ValueKey<String>('credit'),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          for (final line in lines) _CreditRow(line: line),
          if (!metered) Text(context.tr('fee.freeNow')),
          if (!metered && book != null) ...<Widget>[
            const SizedBox(height: EcomsbdSpacing.xs),
            Text(
              context.tr('fee.later', <String, Object?>{
                'days': _noticeDays,
                'sms': book.sms,
                'calls': book.calls,
              }),
              style: EcomsbdType.caption,
            ),
          ],
          if (metered && book != null) ...<Widget>[
            Text(context.tr('fee.bonusTitle'), style: EcomsbdType.bodyStrong),
            Text(
              context.tr('fee.bonus', <String, Object?>{
                'sms': book.bonusSms,
                'calls': book.bonusCalls,
                'smsCap': book.bonusSmsCap,
                'callsCap': book.bonusCallsCap,
              }),
              style: EcomsbdType.caption,
            ),
          ],
        ],
      ),
    );
  }
}

class _CreditRow extends StatelessWidget {
  const _CreditRow({required this.line});

  final CreditLine line;

  static String _source(String source) => switch (source) {
    'AD_BONUS' || 'PROMO' || 'ADMIN_GRANT' => 'fee.source.$source',
    _ => 'fee.source.PACK',
  };

  @override
  Widget build(BuildContext context) {
    final included = line.included;
    return Padding(
      padding: const EdgeInsets.only(bottom: EcomsbdSpacing.md),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Row(
            children: <Widget>[
              Expanded(
                child: Text(
                  context.tr(line.sms ? 'fee.sms' : 'fee.calls'),
                  style: EcomsbdType.bodyStrong,
                ),
              ),
              Text(
                context.tr('fee.used', <String, Object?>{'n': line.used}),
                style: EcomsbdType.bodyStrong,
              ),
            ],
          ),
          if (line.metered && included != null) ...<Widget>[
            const SizedBox(height: EcomsbdSpacing.xs),
            ClipRRect(
              borderRadius: BorderRadius.circular(999),
              child: LinearProgressIndicator(
                value: included == 0
                    ? 1
                    : (line.used / included).clamp(0, 1).toDouble(),
                minHeight: 6,
                backgroundColor: EcomsbdColors.neutralSoft,
              ),
            ),
            const SizedBox(height: EcomsbdSpacing.xs),
            Text(
              context.tr('fee.leftOf', <String, Object?>{
                'left': line.remaining ?? 0,
                'all': included,
              }),
              style: EcomsbdType.caption,
            ),
          ],
          if (line.extra > 0)
            Text(
              context.tr('fee.extra', <String, Object?>{'n': line.extra}),
              style: EcomsbdType.bodyStrong,
            ),
          for (final grant in line.grants)
            Text(
              context.tr('fee.grant', <String, Object?>{
                'source': context.tr(_source(grant.source)),
                'left': grant.remaining,
                'all': grant.units,
                'date': grant.expiresAt == null
                    ? ''
                    : formatDay(grant.expiresAt!),
              }),
              style: EcomsbdType.caption,
            ),
        ],
      ),
    );
  }
}

class _Offers extends ConsumerWidget {
  const _Offers({required this.owner});

  final bool owner;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final offers = ref.watch(myOffersProvider);
    final mine = offers.valueOrNull;
    if (mine == null) {
      final error = offers.error;
      return error == null
          ? const Center(child: EcomsLogoLoader(size: 72))
          : ErrorStateCard(
              error: error is ApiError ? error : ApiError.unexpected(error),
              onRetry: () => ref.invalidate(myOffersProvider),
            );
    }
    final bangla = isBangla(context);
    final locked = mine.items.where((item) => item.needsPhone).firstOrNull;
    return GlassCard(
      key: const ValueKey<String>('my-offers'),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          if (mine.items.isEmpty) Text(context.tr('fee.offersNone')),
          for (final item in mine.items)
            Padding(
              padding: const EdgeInsets.only(bottom: EcomsbdSpacing.md),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Text(
                    item.offer.name(bangla: bangla),
                    style: EcomsbdType.bodyStrong,
                  ),
                  Text(
                    item.offer.rule(bangla: bangla),
                    style: EcomsbdType.body,
                  ),
                  Text(
                    <String>[
                      context.tr('fee.usesLeft', <String, Object?>{
                        'n': item.usesLeft,
                      }),
                      if (item.leftPaisa != null)
                        context.tr('fee.leftToSave', <String, Object?>{
                          'amount': Money(item.leftPaisa!).format(),
                        }),
                      if (item.offer.endsAt != null)
                        context.tr('fee.until', <String, Object?>{
                          'date': formatDay(item.offer.endsAt!),
                        }),
                    ].join(' · '),
                    style: EcomsbdType.caption,
                  ),
                ],
              ),
            ),
          if (locked != null)
            PhoneUnlock(
              offer: locked.offer,
              onDone: () => ref.invalidate(myOffersProvider),
            ),
          if (mine.phoneLast2 != null)
            Text(
              context.tr('fee.phoneDone', <String, Object?>{
                'last2': mine.phoneLast2,
              }),
              style: EcomsbdType.caption,
            ),
          if (mine.savedPaisa > 0)
            Text(
              context.tr('fee.savedSoFar', <String, Object?>{
                'amount': Money(mine.savedPaisa).format(),
              }),
            ),
          const SizedBox(height: EcomsbdSpacing.xs),
          Text(
            context.tr(owner ? 'fee.codeCredit' : 'fee.ownerOnly'),
            style: EcomsbdType.caption,
          ),
          CodeField(
            codeContext: const <String, dynamic>{'place': 'WORKSTATION'},
            onUsed: () => ref.invalidate(packShelfProvider),
          ),
        ],
      ),
    );
  }
}
