import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/money.dart';
import '../../data/market/listings.dart';
import '../../design/components/pills.dart';
import '../../design/components/states.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import '../../widgets/brand/ecoms_logo_loader.dart';
import '../../widgets/brand/ecoms_refresh.dart';

/// The seller's listing page on the phone (Listings L8, L-4): status and terms,
/// the 30-day numbers (B5), the creators on it with their own numbers (B4),
/// and the deal page link to copy.
class ListingScreen extends ConsumerStatefulWidget {
  const ListingScreen({required this.listingId, super.key});

  final String listingId;

  @override
  ConsumerState<ListingScreen> createState() => _ListingScreenState();
}

class _ListingScreenState extends ConsumerState<ListingScreen> {
  bool _copied = false;

  Future<void> _copy(String url) async {
    await Clipboard.setData(ClipboardData(text: url));
    if (mounted) setState(() => _copied = true);
  }

  Widget _kpi(String label, String value) => SizedBox(
    width: 150,
    child: GlassCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Text(
            label,
            style: EcomsbdType.caption.copyWith(color: EcomsbdColors.muted),
          ),
          const SizedBox(height: 4),
          Text(value, style: EcomsbdType.sectionTitle),
        ],
      ),
    ),
  );

  @override
  Widget build(BuildContext context) {
    final id = widget.listingId;
    final listing = ref.watch(sellerListingProvider(id));
    final totals = ref.watch(listingTotalsProvider(id)).asData?.value;
    final creators = ref.watch(listingCreatorsProvider(id));
    final data = listing.asData?.value;
    return EcomsbdScaffold(
      topBar: GlassTopBar(
        leading: GlassBackPill(onPressed: () => Navigator.of(context).pop()),
        actions: const <Widget>[],
      ),
      child: EcomsRefresh(
        onRefresh: () async {
          ref
            ..invalidate(sellerListingProvider(id))
            ..invalidate(listingTotalsProvider(id))
            ..invalidate(listingCreatorsProvider(id));
        },
        child: ListView(
          padding: EdgeInsets.fromLTRB(
            EcomsbdSpacing.page,
            EcomsbdLayout.shellTopPadding(context),
            EcomsbdSpacing.page,
            EcomsbdSpacing.xl,
          ),
          children: <Widget>[
            PageHeader(
              eyebrow: data == null
                  ? null
                  : context.tr('mkt.status.${data.status}'),
              title: data?.title ?? context.tr('lp.open'),
              description: data == null
                  ? null
                  : '${Money(data.pricePaisa).format()} · '
                        '${context.tr('ls.seeEarn', <String, Object?>{'amount': Money(earnFromTerms(data.terms, data.pricePaisa)).format()})}',
            ),
            if (data != null && data.slug.isNotEmpty)
              Align(
                alignment: Alignment.centerLeft,
                child: OutlinedButton.icon(
                  key: const ValueKey<String>('lp-copy'),
                  onPressed: () => unawaited(_copy(data.dealPageUrl)),
                  icon: Icon(
                    _copied ? Icons.check_rounded : Icons.link_rounded,
                  ),
                  label: Text(
                    context.tr(_copied ? 'lp.copied' : 'lp.copyLink'),
                  ),
                ),
              ),
            const SizedBox(height: EcomsbdSpacing.md),
            Wrap(
              key: const ValueKey<String>('lp-kpis'),
              spacing: 8,
              runSpacing: 8,
              children: <Widget>[
                _kpi(context.tr('lp.kpiClicks'), '${totals?.clicks ?? '—'}'),
                _kpi(context.tr('lp.kpiOrders'), '${totals?.orders ?? '—'}'),
                _kpi(
                  context.tr('lp.kpiDelivered'),
                  '${totals?.delivered ?? '—'}',
                ),
                _kpi(context.tr('lp.kpiConversion'), totals?.conversion ?? '—'),
                _kpi(
                  context.tr('lp.kpiEarned'),
                  totals == null ? '—' : Money(totals.earnedPaisa).format(),
                ),
              ],
            ),
            const SizedBox(height: EcomsbdSpacing.md),
            Text(context.tr('lp.creators'), style: EcomsbdType.sectionTitle),
            const SizedBox(height: 8),
            creators.when(
              data: (rows) => rows.isEmpty
                  ? GlassCard(
                      child: Text(
                        context.tr('lp.noCreators'),
                        style: EcomsbdType.body,
                      ),
                    )
                  : GlassCard(
                      child: Column(
                        children: <Widget>[
                          for (final row in rows)
                            Padding(
                              padding: const EdgeInsets.symmetric(vertical: 6),
                              child: Row(
                                children: <Widget>[
                                  Expanded(
                                    child: Column(
                                      crossAxisAlignment:
                                          CrossAxisAlignment.start,
                                      children: <Widget>[
                                        Text(
                                          row.name.isEmpty
                                              ? '@${row.handle}'
                                              : row.name,
                                          overflow: TextOverflow.ellipsis,
                                          style: EcomsbdType.bodyStrong,
                                        ),
                                        Text(
                                          context.tr(
                                            'lp.creatorLine',
                                            <String, Object?>{
                                              'orders': row.orders,
                                              'delivered': row.delivered,
                                              'earned': Money(
                                                row.earnedPaisa,
                                              ).format(),
                                            },
                                          ),
                                          style: EcomsbdType.caption,
                                        ),
                                      ],
                                    ),
                                  ),
                                  const SizedBox(width: 8),
                                  Text(
                                    context.tr('deal.status.${row.status}'),
                                    style: EcomsbdType.caption,
                                  ),
                                ],
                              ),
                            ),
                        ],
                      ),
                    ),
              loading: () => const Center(child: EcomsLogoLoader(size: 72)),
              error: (_, _) => GlassCard(
                child: EmptyState(
                  icon: Icons.people_outline_rounded,
                  title: context.tr('mkt.loadFailed'),
                  message: context.tr('lp.noCreators'),
                  actionLabel: context.tr('common.retry'),
                  onAction: () => ref.invalidate(listingCreatorsProvider(id)),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
