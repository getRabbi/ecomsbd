import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import '../../app/providers.dart';
import '../../core/api/api_error.dart';
import '../../l10n/app_locale.dart';
import '../../l10n/app_strings.dart';
import '../../widgets/brand/ecoms_logo_loader.dart';

final externalRiskCapabilityProvider =
    FutureProvider.autoDispose<Map<String, dynamic>>(
      (ref) => ref.watch(apiClientProvider).get('/external-risk/capability'),
    );

/// Provider facts and network context for one customer, read from storage.
final customerRiskProfileProvider = FutureProvider.autoDispose
    .family<Map<String, dynamic>, String>(
      (ref, customerId) => ref
          .watch(apiClientProvider)
          .get('/customers/$customerId/risk-profile'),
    );

const _courierNames = <String, String>{
  'steadfast': 'Steadfast',
  'pathao': 'Pathao',
  'redx': 'RedX',
  'paperfly': 'Paperfly',
  'ecourier': 'eCourier',
  'carrybee': 'CarryBee',
  'sundarban': 'Sundarban',
  // V4 WP0.6: BD Courier's own keys (docs/providers/bdcourier/CONTRACT.md).
  'parceldex': 'ParcelDex',
  'courrierfast': 'CourrierFast',
};

String courierLabel(String key) {
  final known = _courierNames[key];
  if (known != null) return known;
  final words = key.replaceAll('_', ' ');
  return words.isEmpty ? key : words[0].toUpperCase() + words.substring(1);
}

/// "Steadfast 15/17 · Pathao 8/9" (V4 WP0.6), or [komData] under the
/// server's 3-parcel floor. Null when the provider gave no courier history.
String? courierHistoryText(
  Object? history, {
  required String komData,
  required String allCouriers,
}) {
  if (history is! Map) return null;
  if (history['state'] == 'INSUFFICIENT_DATA') return komData;
  final rows = <String>[
    for (final row in history['provider_counts'] as List? ?? const [])
      if (row is Map && (row['total'] as num? ?? 0) > 0)
        '${courierLabel('${row['courier']}')} ${row['delivered']}/${row['total']}',
  ];
  if (rows.isNotEmpty) return rows.join(' · ');
  final total = history['aggregate'];
  return total is Map
      ? '$allCouriers ${total['delivered']}/${total['total']}'
      : null;
}

/// The newest stored courier history across a risk profile's providers.
Map<String, dynamic>? latestCourierHistory(Map<String, dynamic> profile) {
  final external = profile['external'];
  if (external is! Map) return null;
  Map<String, dynamic>? best;
  var bestAt = '';
  for (final section in external['providers'] as List? ?? const []) {
    final result = section is Map ? section['result'] : null;
    final history = result is Map ? result['courier_history'] : null;
    final at = result is Map ? '${result['checked_at'] ?? ''}' : '';
    if (history is Map<String, dynamic> &&
        (best == null || at.compareTo(bestAt) > 0)) {
      best = history;
      bestAt = at;
    }
  }
  return best;
}

/// The courier-history chip for an order card; nothing when none is stored.
class CourierHistoryChip extends ConsumerWidget {
  const CourierHistoryChip({required this.customerId, super.key});
  final String customerId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final profile = ref.watch(customerRiskProfileProvider(customerId));
    final history = profile.asData == null
        ? null
        : latestCourierHistory(profile.asData!.value);
    final text = courierHistoryText(
      history,
      komData: context.tr('xr.komData'),
      allCouriers: context.tr('xr.allCouriers'),
    );
    if (text == null) return const SizedBox.shrink();
    return Padding(
      padding: const EdgeInsets.only(top: 6),
      child: Chip(
        key: const ValueKey('xr.historyChip'),
        visualDensity: VisualDensity.compact,
        label: Text('${context.tr('xr.history')}: $text'),
      ),
    );
  }
}

/// External provider facts, kept apart from the shop's own Risk Check (V3.7).
///
/// Without a customer it shows whether a provider is available at all. With
/// one it shows what the provider said, how fresh it is, any failed attempt,
/// the anonymous network context, and a refresh for people allowed to ask.
class ExternalRiskCard extends ConsumerWidget {
  const ExternalRiskCard({this.customerId, super.key});
  final String? customerId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final id = customerId;
    if (id == null) return const _CapabilityCard();
    final profile = ref.watch(customerRiskProfileProvider(id));
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: profile.when(
          loading: () => const Center(child: EcomsLogoLoader(size: 48)),
          error: (error, _) => Text(_errorText(context, error)),
          data: (data) => _ProfileBody(customerId: id, data: data),
        ),
      ),
    );
  }
}

String _errorText(BuildContext context, Object error) {
  final bn = context.strings.locale == AppLocale.bn;
  if (error is ApiError) return bn ? error.messageBn : error.messageEn;
  return bn ? 'লোড করা যায়নি' : 'Could not load';
}

String _when(BuildContext context, Object? value) {
  final parsed = value is String ? DateTime.tryParse(value) : null;
  if (parsed == null) return '—';
  final local = parsed.toLocal();
  String two(int n) => n.toString().padLeft(2, '0');
  return '${local.year}-${two(local.month)}-${two(local.day)} '
      '${two(local.hour)}:${two(local.minute)}';
}

class _CapabilityCard extends ConsumerWidget {
  const _CapabilityCard();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final bn = context.strings.locale == AppLocale.bn;
    final result = ref.watch(externalRiskCapabilityProvider);
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              context.tr('xr.title'),
              style: Theme.of(context).textTheme.titleMedium,
            ),
            result.when(
              data: (data) => Text('${data[bn ? 'message_bn' : 'message_en']}'),
              loading: () => const Center(child: EcomsLogoLoader(size: 48)),
              error: (error, _) => Text(_errorText(context, error)),
            ),
          ],
        ),
      ),
    );
  }
}

class _ProfileBody extends ConsumerStatefulWidget {
  const _ProfileBody({required this.customerId, required this.data});
  final String customerId;
  final Map<String, dynamic> data;

  @override
  ConsumerState<_ProfileBody> createState() => _ProfileBodyState();
}

class _ProfileBodyState extends ConsumerState<_ProfileBody> {
  bool _busy = false;

  Future<void> _lookup({required bool refresh}) async {
    setState(() => _busy = true);
    final messenger = ScaffoldMessenger.maybeOf(context);
    try {
      final body = await ref
          .read(apiClientProvider)
          .post(
            '/external-risk/customers/${widget.customerId}/lookup',
            body: {'refresh': refresh},
          );
      final outcomes = body['outcomes'] as List? ?? const [];
      final first = outcomes.isNotEmpty ? outcomes.first as Map : null;
      if (mounted && first?['outcome'] == 'CACHED') {
        messenger?.showSnackBar(
          SnackBar(content: Text(context.tr('xr.cached'))),
        );
      } else if (mounted &&
          first?['outcome'] == 'SKIPPED' &&
          first?['error_code'] is String) {
        // V4 WP0.6: e.g. BD Courier checks only a customer with a new order.
        messenger?.showSnackBar(
          SnackBar(
            content: Text(
              context.tr('xr.skipped', {
                'reason': context.tr('xr.err.${first?['error_code']}'),
              }),
            ),
          ),
        );
      }
      ref.invalidate(customerRiskProfileProvider(widget.customerId));
    } on ApiError catch (e) {
      if (mounted) {
        messenger?.showSnackBar(
          SnackBar(content: Text(_errorText(context, e))),
        );
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final external = widget.data['external'] as Map<String, dynamic>? ?? {};
    final status = external['status'] as String? ?? 'GATED';
    final sections = [
      for (final s in external['providers'] as List? ?? const [])
        if ((s as Map)['enabled'] == true) s.cast<String, dynamic>(),
    ];
    final network = widget.data['network'] as Map<String, dynamic>? ?? {};
    final cells = [
      for (final c in network['cells'] as List? ?? const [])
        if ((c as Map)['dimension'] == 'ALL') c.cast<String, dynamic>(),
    ];
    final canLookup = widget.data['can_lookup'] == true;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(context.tr('xr.title'), style: theme.textTheme.titleMedium),
        Text(context.tr('xr.hint'), style: theme.textTheme.bodySmall),
        const SizedBox(height: 8),
        if (status == 'GATED') Text(context.tr('xr.gated')),
        if (status == 'NOT_CONFIGURED') Text(context.tr('xr.notConfigured')),
        for (final section in sections) _ProviderFacts(section: section),
        if (status == 'AVAILABLE' && canLookup)
          Wrap(
            spacing: 8,
            children: [
              FilledButton(
                onPressed: _busy ? null : () => _lookup(refresh: false),
                child: Text(context.tr('xr.check')),
              ),
              OutlinedButton(
                onPressed: _busy ? null : () => _lookup(refresh: true),
                child: Text(context.tr('xr.refresh')),
              ),
            ],
          ),
        const Divider(height: 24),
        Text(context.tr('xr.net.title'), style: theme.textTheme.titleSmall),
        Text(context.tr('xr.net.hint'), style: theme.textTheme.bodySmall),
        if (network['period'] == null)
          Text(context.tr('xr.net.none'))
        else ...[
          Text(context.tr('xr.net.period', {'period': network['period']})),
          for (final cell in cells)
            Text(
              '${context.tr('xr.net.${cell['metric']}')}: '
              '${cell['status'] == 'PUBLISHED' ? '${cell['value']}%' : context.tr('xr.net.insufficient')}',
            ),
        ],
      ],
    );
  }
}

class _ProviderFacts extends StatelessWidget {
  const _ProviderFacts({required this.section});
  final Map<String, dynamic> section;

  @override
  Widget build(BuildContext context) {
    final name = '${section['name']}';
    final result = section['result'] as Map<String, dynamic>?;
    final error = section['last_error'] as Map<String, dynamic>?;
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 8),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          if (result == null)
            Text(context.tr('xr.none', {'provider': name}))
          else ...[
            Row(
              children: [
                Expanded(
                  child: Text(
                    context.tr(
                      result['status'] == 'FOUND' ? 'xr.found' : 'xr.notFound',
                      {'provider': name},
                    ),
                  ),
                ),
                Chip(
                  label: Text(
                    context.tr(
                      result['freshness'] == 'FRESH' ? 'xr.fresh' : 'xr.stale',
                    ),
                  ),
                ),
              ],
            ),
            if (courierHistoryText(
                  result['courier_history'],
                  komData: context.tr('xr.komData'),
                  allCouriers: context.tr('xr.allCouriers'),
                )
                case final text?)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 4),
                child: Chip(
                  key: const ValueKey('xr.providerHistory'),
                  label: Text('${context.tr('xr.history')}: $text'),
                ),
              ),
            for (final fact in result['facts'] as List? ?? const [])
              Text(
                '${context.tr('xr.fact.${(fact as Map)['code']}')}: ${fact['value']}',
              ),
            if (result['provider_observed_at'] != null)
              Text(
                context.tr('xr.observed', {
                  'when': _when(context, result['provider_observed_at']),
                }),
                style: Theme.of(context).textTheme.bodySmall,
              ),
            Text(
              context.tr('xr.checked', {
                'when': _when(context, result['checked_at']),
              }),
              style: Theme.of(context).textTheme.bodySmall,
            ),
          ],
          if (error != null)
            Text(
              context.tr('xr.unavailable', {
                'reason': context.tr('xr.err.${error['code']}'),
              }),
              style: TextStyle(color: Theme.of(context).colorScheme.error),
            ),
        ],
      ),
    );
  }
}
