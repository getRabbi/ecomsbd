import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../core/api/api_error.dart';
import '../../l10n/app_locale.dart';
import '../../l10n/app_strings.dart';
import '../../widgets/brand/ecoms_logo_loader.dart';

/// One SMS switch: `available` is the platform side, `enabled` the shop's.
typedef SmsSwitch = ({bool available, bool enabled});

/// The number customers are given (`GET /shop/customer-contact`): national
/// `01XXXXXXXXX`, and whether the shop set it (`SHOP`) or it is the pickup
/// phone (`PICKUP`). Both `null` when the shop has no number at all.
typedef CustomerContact = ({String? phone, String? source});

/// Settings → SMS (launch run 14): the SMS confirm link
/// (`GET/PATCH /shop/sms-settings`) and order-update SMS (the messaging
/// channel `SMS`, `POST /messaging/channels/SMS`). Both off until the seller
/// turns them on, because every SMS costs from the SMS balance.
final smsSettingsProvider =
    FutureProvider.autoDispose<({SmsSwitch link, SmsSwitch updates})>((
      ref,
    ) async {
      final api = ref.watch(apiClientProvider);
      final settings = await api.get('/shop/sms-settings');
      final channels = await api.get('/messaging/channels');
      final link = (settings['confirmation_link'] as Map?) ?? const {};
      return (
        link: (
          available: link['available'] == true,
          enabled: link['enabled'] == true,
        ),
        updates: orderUpdateSwitch(channels['items'] as List? ?? const []),
      );
    });

/// The customer contact number (operator task 2026-11-29), owner and
/// managers only: `null` for anyone the API refuses, and the card is hidden.
final customerContactProvider = FutureProvider.autoDispose<CustomerContact?>((
  ref,
) async {
  final api = ref.watch(apiClientProvider);
  try {
    final body = await api.get('/shop/customer-contact');
    return (
      phone: body['customer_contact_phone'] as String?,
      source: body['source'] as String?,
    );
  } on ApiError catch (error) {
    if (error.statusCode == 403 || error.statusCode == 404) return null;
    rethrow;
  }
});

/// The order-update SMS switch, from `GET /messaging/channels`.
SmsSwitch orderUpdateSwitch(List<dynamic> rows) {
  final row = rows
      .whereType<Map>()
      .where((r) => r['kind'] == 'SMS')
      .firstOrNull;
  if (row == null) {
    return (available: false, enabled: false);
  }
  return (
    available: row['available'] == true && row['shop_blocker'] == null,
    enabled: row['enabled'] == true,
  );
}

const _banglaDigits = '০১২৩৪৫৬৭৮৯';

/// `01XXXXXXXXX` from any accepted shape (spaces, dashes, +880, Bangla
/// digits); `null` when it is not a Bangladeshi mobile number. The server
/// normalises again and is the authority.
String? normaliseBdMobile(String raw) {
  final ascii = raw.split('').map((c) {
    final index = _banglaDigits.indexOf(c);
    return index >= 0 ? '$index' : c;
  }).join();
  var digits = ascii.replaceAll(RegExp(r'\D'), '');
  if (digits.startsWith('00880')) {
    digits = digits.substring(5);
  } else if (digits.startsWith('880')) {
    digits = digits.substring(3);
  }
  if (digits.length == 10 && digits.startsWith('1')) digits = '0$digits';
  return RegExp(r'^01[3-9]\d{8}$').hasMatch(digits) ? digits : null;
}

class SmsSettingsScreen extends ConsumerStatefulWidget {
  const SmsSettingsScreen({super.key});

  @override
  ConsumerState<SmsSettingsScreen> createState() => _SmsSettingsScreenState();
}

class _SmsSettingsScreenState extends ConsumerState<SmsSettingsScreen> {
  bool _busy = false;

  String _errorText(Object error) {
    final bn = context.strings.locale == AppLocale.bn;
    return error is ApiError
        ? (bn ? error.messageBn : error.messageEn)
        : context.tr('ss.loadFailed');
  }

  Future<void> _change(
    Future<Object?> Function() action, {
    ProviderOrFamily? reload,
  }) async {
    setState(() => _busy = true);
    final messenger = ScaffoldMessenger.of(context);
    try {
      await action();
      if (mounted) {
        messenger.showSnackBar(SnackBar(content: Text(context.tr('ss.saved'))));
      }
    } catch (error) {
      if (mounted) {
        messenger.showSnackBar(SnackBar(content: Text(_errorText(error))));
      }
    } finally {
      ref.invalidate(reload ?? smsSettingsProvider);
      if (mounted) {
        setState(() => _busy = false);
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final state = ref.watch(smsSettingsProvider);
    final contact = ref.watch(customerContactProvider);
    final api = ref.read(apiClientProvider);
    if (state.isLoading && contact.isLoading) {
      return Scaffold(
        appBar: AppBar(title: Text(context.tr('ss.title'))),
        body: const Center(child: EcomsLogoLoader(size: 72)),
      );
    }
    return Scaffold(
      appBar: AppBar(title: Text(context.tr('ss.title'))),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Text(context.tr('ss.intro')),
          const SizedBox(height: 12),
          if (contact.value case final CustomerContact current)
            _ContactCard(
              key: const ValueKey('sms.contact'),
              contact: current,
              busy: _busy,
              onSave: (phone) => _change(
                () => api.patch(
                  '/shop/customer-contact',
                  body: {'customer_contact_phone': phone},
                ),
                reload: customerContactProvider,
              ),
            ),
          ...state.when(
            loading: () => const [
              Center(
                child: Padding(
                  padding: EdgeInsets.all(24),
                  child: EcomsLogoLoader(size: 72),
                ),
              ),
            ],
            error: (error, _) => [
              Padding(
                padding: const EdgeInsets.all(24),
                child: Text(
                  error is ApiError && error.statusCode == 403
                      ? context.tr('ss.readOnly')
                      : _errorText(error),
                  textAlign: TextAlign.center,
                ),
              ),
            ],
            data: (value) => [
              _SwitchCard(
                key: const ValueKey('sms.confirmLink'),
                title: 'ss.linkTitle',
                hint: 'ss.linkHint',
                label: 'ss.linkSwitch',
                state: value.link,
                busy: _busy,
                onChanged: (on) => _change(
                  () => api.patch(
                    '/shop/sms-settings',
                    body: {'confirmation_link_enabled': on},
                  ),
                ),
              ),
              _SwitchCard(
                key: const ValueKey('sms.orderUpdates'),
                title: 'ss.updatesTitle',
                hint: 'ss.updatesHint',
                label: 'ss.updatesSwitch',
                state: value.updates,
                busy: _busy,
                onChanged: (on) => _change(
                  () => api.post(
                    '/messaging/channels/SMS',
                    body: {'enabled': on},
                  ),
                ),
              ),
            ],
          ),
        ],
      ),
    );
  }
}

class _ContactCard extends StatefulWidget {
  const _ContactCard({
    super.key,
    required this.contact,
    required this.busy,
    required this.onSave,
  });

  final CustomerContact contact;
  final bool busy;

  /// `null` = back to the pickup phone.
  final Future<void> Function(String? phone) onSave;

  @override
  State<_ContactCard> createState() => _ContactCardState();
}

class _ContactCardState extends State<_ContactCard> {
  late final TextEditingController _controller = TextEditingController(
    text: widget.contact.source == 'SHOP' ? widget.contact.phone ?? '' : '',
  );
  bool _invalid = false;

  @override
  void didUpdateWidget(covariant _ContactCard old) {
    super.didUpdateWidget(old);
    if (old.contact != widget.contact) {
      _controller.text = widget.contact.source == 'SHOP'
          ? widget.contact.phone ?? ''
          : '';
    }
  }

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  void _submit() {
    final text = _controller.text.trim();
    if (text.isEmpty) {
      widget.onSave(null);
      return;
    }
    final phone = normaliseBdMobile(text);
    setState(() => _invalid = phone == null);
    if (phone != null) widget.onSave(phone);
  }

  @override
  Widget build(BuildContext context) {
    final contact = widget.contact;
    final status = switch (contact.source) {
      'PICKUP' => context.tr('ss.contactFromPickup'),
      null => context.tr('ss.contactNone'),
      _ => null,
    };
    return Card(
      margin: const EdgeInsets.only(bottom: 12),
      child: Padding(
        padding: const EdgeInsets.fromLTRB(16, 12, 16, 12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              context.tr('ss.contactTitle'),
              style: Theme.of(context).textTheme.titleMedium,
            ),
            const SizedBox(height: 4),
            Text(context.tr('ss.contactHint')),
            const SizedBox(height: 8),
            TextField(
              key: const ValueKey('sms.contactPhone'),
              controller: _controller,
              enabled: !widget.busy,
              keyboardType: TextInputType.phone,
              decoration: InputDecoration(
                labelText: context.tr('ss.contactLabel'),
                hintText: contact.source == 'PICKUP'
                    ? contact.phone
                    : '01XXXXXXXXX',
                errorText: _invalid ? context.tr('ss.contactInvalid') : null,
              ),
              onChanged: (_) {
                if (_invalid) setState(() => _invalid = false);
              },
            ),
            if (status != null) ...[const SizedBox(height: 8), Text(status)],
            const SizedBox(height: 8),
            Wrap(
              spacing: 8,
              children: [
                FilledButton(
                  key: const ValueKey('sms.contactSave'),
                  onPressed: widget.busy ? null : _submit,
                  child: Text(context.tr('ss.contactSave')),
                ),
                if (contact.source == 'SHOP')
                  OutlinedButton(
                    key: const ValueKey('sms.contactReset'),
                    onPressed: widget.busy ? null : () => widget.onSave(null),
                    child: Text(context.tr('ss.contactReset')),
                  ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

class _SwitchCard extends StatelessWidget {
  const _SwitchCard({
    super.key,
    required this.title,
    required this.hint,
    required this.label,
    required this.state,
    required this.busy,
    required this.onChanged,
  });

  final String title;
  final String hint;
  final String label;
  final SmsSwitch state;
  final bool busy;
  final ValueChanged<bool> onChanged;

  @override
  Widget build(BuildContext context) {
    // Turning a switch off is always allowed; on only while it is offered.
    final canChange = !busy && (state.available || state.enabled);
    return Card(
      margin: const EdgeInsets.only(bottom: 12),
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 8),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            ListTile(
              title: Text(context.tr(title)),
              subtitle: Text(context.tr(hint)),
            ),
            SwitchListTile(
              title: Text(context.tr(label)),
              subtitle: Text(
                context.tr(
                  state.available || state.enabled
                      ? 'ss.cost'
                      : 'ss.unavailable',
                ),
              ),
              value: state.enabled,
              onChanged: canChange ? onChanged : null,
            ),
          ],
        ),
      ),
    );
  }
}
