import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../data/network/network_access.dart';
import '../../design/components/seller_blocks.dart';
import '../../design/components/states.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import '../../widgets/brand/ecoms_logo_loader.dart';
import '../hire/hire_page.dart';
import '../market_deals/deal_inbox.dart';
import '../market_trust/trust_views.dart';
import '../market_v2/shop_page_screen.dart';

/// WP "Two personas, one key" on the phone: the Creator Studio's approval
/// banner, a shop's "Request network access" card, and Brands. The API decides
/// every action; these say where the workspace stands.

/// "Approval pending" with the checklist support looks at; nothing once approved.
class ApprovalBanner extends ConsumerWidget {
  const ApprovalBanner({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final access = ref.watch(networkAccessProvider).asData?.value;
    if (access == null ||
        access['kind'] != 'CREATOR' ||
        access['approved'] == true) {
      return const SizedBox.shrink();
    }
    final declined = access['status'] == 'DECLINED';
    final checklist =
        (access['checklist'] as Map<String, dynamic>?) ??
        const <String, dynamic>{};
    final theme = Theme.of(context);
    return GlassCard(
      key: const ValueKey<String>('approval-banner'),
      margin: const EdgeInsets.only(bottom: EcomsbdSpacing.md),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Text(
            context.tr(declined ? 'net.declinedTitle' : 'net.pendingTitle'),
            style: theme.textTheme.titleMedium,
          ),
          const SizedBox(height: EcomsbdSpacing.xs),
          Text(
            declined
                ? context.tr('net.declinedBody', <String, Object?>{
                    'reason': access['reason'] ?? '—',
                  })
                : context.tr('net.pendingBody'),
          ),
          const SizedBox(height: EcomsbdSpacing.sm),
          for (final key in networkChecklist)
            Row(
              children: <Widget>[
                Icon(
                  checklist[key] == true
                      ? Icons.check_circle_rounded
                      : Icons.radio_button_unchecked_rounded,
                  size: 20,
                  color: checklist[key] == true
                      ? theme.colorScheme.primary
                      : theme.colorScheme.outline,
                ),
                const SizedBox(width: EcomsbdSpacing.xs),
                Expanded(child: Text(context.tr('net.check.$key'))),
              ],
            ),
          if (declined)
            Align(
              alignment: AlignmentDirectional.centerStart,
              child: TextButton(
                key: const ValueKey<String>('approval-ask-again'),
                onPressed: () => unawaited(askForAccess(context, ref)),
                child: Text(context.tr('net.askAgain')),
              ),
            ),
        ],
      ),
    );
  }
}

/// A shop not approved yet: what it can do now and one button to ask.
class RequestAccessCard extends ConsumerWidget {
  const RequestAccessCard({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final access = ref.watch(networkAccessProvider).asData?.value;
    if (access == null ||
        access['kind'] != 'SELLER' ||
        access['approved'] == true) {
      return const SizedBox.shrink();
    }
    final status = access['status'] as String? ?? 'NONE';
    final body = switch (status) {
      'REQUESTED' => context.tr('net.shopPending'),
      'DECLINED' => context.tr('net.shopDeclined', <String, Object?>{
        'reason': access['reason'] ?? '—',
      }),
      _ => context.tr('net.requestBody'),
    };
    return GlassCard(
      key: const ValueKey<String>('request-access-card'),
      margin: const EdgeInsets.only(bottom: EcomsbdSpacing.md),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Text(
            context.tr('net.request'),
            style: Theme.of(context).textTheme.titleMedium,
          ),
          const SizedBox(height: EcomsbdSpacing.xs),
          Text(body),
          if (status != 'REQUESTED')
            Align(
              alignment: AlignmentDirectional.centerStart,
              child: FilledButton(
                key: const ValueKey<String>('request-access'),
                onPressed: () => unawaited(askForAccess(context, ref)),
                child: Text(
                  context.tr(
                    status == 'DECLINED' ? 'net.askAgain' : 'net.request',
                  ),
                ),
              ),
            ),
        ],
      ),
    );
  }
}

/// One optional note, then the request.
Future<void> askForAccess(BuildContext context, WidgetRef ref) async {
  final note = TextEditingController();
  final send = await showDialog<bool>(
    context: context,
    builder: (dialogContext) => AlertDialog(
      title: Text(dialogContext.tr('net.request')),
      content: TextField(
        key: const ValueKey<String>('request-access-note'),
        controller: note,
        maxLength: 300,
        maxLines: 3,
        decoration: InputDecoration(labelText: dialogContext.tr('net.note')),
      ),
      actions: <Widget>[
        TextButton(
          onPressed: () => Navigator.of(dialogContext).pop(false),
          child: Text(dialogContext.tr('common.cancel')),
        ),
        FilledButton(
          key: const ValueKey<String>('request-access-send'),
          onPressed: () => Navigator.of(dialogContext).pop(true),
          child: Text(dialogContext.tr('net.send')),
        ),
      ],
    ),
  );
  final text = note.text;
  note.dispose();
  if (send != true) return;
  try {
    await ref.read(networkRepositoryProvider).request(text);
    ref.invalidate(networkAccessProvider);
    if (context.mounted) {
      ScaffoldMessenger.of(
        context,
      ).showSnackBar(SnackBar(content: Text(context.tr('net.sent'))));
    }
  } on Object catch (error) {
    if (context.mounted) {
      ScaffoldMessenger.of(
        context,
      ).showSnackBar(SnackBar(content: Text(errorText(error))));
    }
  }
}

/// Messages and Brands, reached from the Creator Studio's Home.
class StudioShortcuts extends StatelessWidget {
  const StudioShortcuts({super.key});

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(bottom: EcomsbdSpacing.md),
    child: ListCard(
      children: <Widget>[
        ListCardRow(
          key: const ValueKey<String>('studio-messages'),
          icon: Icons.forum_outlined,
          title: context.tr('net.messages'),
          onTap: () => unawaited(
            Navigator.of(context).push(
              MaterialPageRoute<void>(
                builder: (_) => HirePage(
                  title: context.tr('net.messages'),
                  children: const <Widget>[DealInboxList()],
                ),
              ),
            ),
          ),
        ),
        ListCardRow(
          key: const ValueKey<String>('studio-brands'),
          icon: Icons.storefront_outlined,
          title: context.tr('net.brands'),
          subtitle: context.tr('net.brandsHint'),
          onTap: () => unawaited(
            Navigator.of(context).push(
              MaterialPageRoute<void>(builder: (_) => const BrandsScreen()),
            ),
          ),
        ),
      ],
    ),
  );
}

/// Shops approved for the network; Follow is open to every creator.
class BrandsScreen extends ConsumerWidget {
  const BrandsScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final brands = ref.watch(brandsProvider);
    return HirePage(
      title: context.tr('net.brands'),
      description: context.tr('net.brandsHint'),
      children: brands.when(
        data: (rows) => rows.isEmpty
            ? <Widget>[
                GlassCard(
                  child: EmptyState(
                    icon: Icons.storefront_outlined,
                    title: context.tr('net.brands'),
                    message: context.tr('net.brandsEmpty'),
                  ),
                ),
              ]
            : <Widget>[
                for (final brand in rows)
                  GlassCard(
                    key: ValueKey<String>('brand-${brand['id']}'),
                    margin: const EdgeInsets.only(bottom: EcomsbdSpacing.sm),
                    // Marketplace V2: the shop's own page.
                    onTap: () => unawaited(
                      Navigator.of(context).push(
                        MaterialPageRoute<void>(
                          builder: (_) =>
                              ShopPageScreen(shopId: '${brand['id']}'),
                        ),
                      ),
                    ),
                    child: Row(
                      children: <Widget>[
                        CircleAvatar(child: Text('${brand['initial'] ?? '?'}')),
                        const SizedBox(width: EcomsbdSpacing.sm),
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: <Widget>[
                              Text(
                                '${brand['name']}',
                                style: Theme.of(context).textTheme.titleSmall,
                              ),
                              Text(
                                context.tr('net.brandDeals', <String, Object?>{
                                  'n': brand['active_deals'] ?? 0,
                                  'm': brand['active_campaigns'] ?? 0,
                                }),
                              ),
                              if (brand['pays_on_time'] == true)
                                Text(context.tr('net.paysOnTime')),
                              RatingBadge(
                                average: brand['rating_avg'] as String?,
                                reviews:
                                    (brand['reviews'] as num?)?.toInt() ?? 0,
                                title: '${brand['name']}',
                                path: '/network/brands/${brand['id']}/reviews',
                              ),
                            ],
                          ),
                        ),
                        TextButton(
                          onPressed: () async {
                            await ref
                                .read(networkRepositoryProvider)
                                .follow(
                                  '${brand['id']}',
                                  on: brand['following'] != true,
                                );
                            ref.invalidate(brandsProvider);
                          },
                          child: Text(
                            context.tr(
                              brand['following'] == true
                                  ? 'net.following'
                                  : 'net.follow',
                            ),
                          ),
                        ),
                      ],
                    ),
                  ),
              ],
        loading: () => const <Widget>[Center(child: EcomsLogoLoader(size: 72))],
        error: (error, _) => <Widget>[GlassCard(child: Text(errorText(error)))],
      ),
    );
  }
}
