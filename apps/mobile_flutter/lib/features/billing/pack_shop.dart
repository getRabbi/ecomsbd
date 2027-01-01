import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_error.dart';
import '../../data/billing/billing_providers.dart';
import '../../data/billing/manual_payment.dart';
import '../../data/billing/models.dart';
import '../../data/billing/pack_store.dart';
import '../../design/components/badges.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import '../market_v2/mv_ui.dart';
import '../shared/data_state.dart';
import 'fee_widgets.dart';

/// SMS and call packs (fees program P6): Google Play in a store build, a bKash / Nagad
/// TrxID in a direct one. Which of the two is the server's answer.
class PackShop extends ConsumerStatefulWidget {
  const PackShop({required this.shelf, super.key});

  final PackShelf shelf;

  @override
  ConsumerState<PackShop> createState() => _PackShopState();
}

class _PackShopState extends ConsumerState<PackShop>
    with AutomaticKeepAliveClientMixin {
  /// A half-typed TrxID stays when the seller scrolls up to read something.
  @override
  bool get wantKeepAlive => true;

  final _payer = TextEditingController();
  final _trx = TextEditingController();
  StreamSubscription<PlayPurchase>? _play;
  String? _picked;
  String? _method;
  bool _busy = false;
  bool _checked = false;
  String? _note;
  String? _failed;

  PackShelf get _shelf => widget.shelf;

  CreditPack? get _pack {
    for (final pack in _shelf.packs) {
      if (pack.code == _picked) return pack;
    }
    return _shelf.packs.firstOrNull;
  }

  String get _payMethod => _method ?? _shelf.methods.firstOrNull ?? 'BKASH';

  @override
  void initState() {
    super.initState();
    if (!_shelf.available || !_shelf.payWithPlay) return;
    final store = ref.read(packStoreProvider);
    _play = store.purchases.listen((row) => unawaited(_bought(row)));
    // A purchase the server has not taken yet (no network then) is sent again.
    unawaited(store.resend().catchError((Object _) {}));
  }

  @override
  void dispose() {
    unawaited(_play?.cancel());
    _payer.dispose();
    _trx.dispose();
    super.dispose();
  }

  Future<void> _bought(PlayPurchase row) async {
    if (!mounted) return;
    if (row.state != PlayPurchaseState.paid) {
      setState(() {
        _busy = false;
        _note = row.state == PlayPurchaseState.pending
            ? context.tr('fee.playPending')
            : null;
      });
      return;
    }
    await _run(() async {
      await ref
          .read(billingRepositoryProvider)
          .verifyPlayPack(purchaseToken: row.token, productId: row.productId);
      if (!mounted) return;
      _note = context.tr('fee.playDone');
      ref.invalidate(packShelfProvider);
    });
  }

  Future<void> _run(Future<void> Function() work) async {
    setState(() {
      _busy = true;
      _note = null;
      _failed = null;
    });
    try {
      await work();
    } on ApiError catch (error) {
      if (!mounted) return;
      final key = manualPaymentRefusalKey(error.details);
      _failed = key == null ? error.displayMessage : context.tr(key);
    } on Object {
      if (mounted) _failed = context.tr('fee.playOff');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _buy(CreditPack pack) => _run(() async {
    final started = await ref.read(packStoreProvider).buy(pack.playProductId);
    if (!started && mounted) _failed = context.tr('fee.playOff');
  });

  Future<void> _pay(CreditPack pack) async {
    setState(() => _checked = true);
    if (!isBdMobile(_payer.text) || !isTrxId(_trx.text)) return;
    await _run(() async {
      await ref
          .read(billingRepositoryProvider)
          .payPack(
            packCode: pack.code,
            method: _payMethod,
            payerNumber: _payer.text,
            trxId: _trx.text,
          );
      if (!mounted) return;
      _trx.clear();
      _checked = false;
      _note = context.tr('fee.paid');
      ref.invalidate(packPaymentsProvider);
    });
  }

  @override
  Widget build(BuildContext context) {
    super.build(context);
    final pack = _pack;
    final freeUntil = _shelf.freeUntil;
    final ahead = freeUntil == null
        ? null
        : Text(
            context.tr('fee.packsAhead', <String, Object?>{
              'date': formatDay(freeUntil),
            }),
            key: const ValueKey<String>('packs-ahead'),
          );
    final closed = <Widget>[
      for (final key in _shelf.notUsableKeys)
        Text(
          context.tr(key),
          key: ValueKey<String>('packs-$key'),
          style: EcomsbdType.caption,
        ),
    ];
    if (!_shelf.available || pack == null) {
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          SectionHeader(title: context.tr('fee.packsTitle')),
          ?ahead,
          ...closed,
          if (pack != null || closed.isEmpty)
            GlassCard(
              child: Text(
                context.tr(
                  _shelf.unavailableReason == 'NO_ACCOUNTS'
                      ? 'plan.payOff'
                      : 'fee.packsOff',
                ),
              ),
            ),
        ],
      );
    }
    final bangla = isBangla(context);
    final play = _shelf.payWithPlay;
    return Column(
      key: const ValueKey<String>('packs'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        SectionHeader(
          title: context.tr('fee.packsTitle'),
          subtitle: context.tr(play ? 'fee.packsPlay' : 'fee.packsTrx'),
        ),
        ?ahead,
        ...closed,
        if (_shelf.packs.any((item) => item.switchedOff))
          Text(
            context.tr('fee.callsOff'),
            key: const ValueKey<String>('packs-calls-off'),
            style: EcomsbdType.caption,
          ),
        GlassCard(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: <Widget>[
              if (play)
                for (final item in _shelf.packs)
                  Padding(
                    padding: const EdgeInsets.only(bottom: EcomsbdSpacing.xs),
                    child: Row(
                      children: <Widget>[
                        Expanded(
                          child: Text(
                            '${bangla ? item.nameBn : item.nameEn} · '
                            '${context.taka(item.payPaisa)}',
                            style: EcomsbdType.bodyStrong,
                          ),
                        ),
                        OutlinedButton(
                          key: ValueKey<String>('buy-${item.code}'),
                          onPressed: _busy ? null : () => unawaited(_buy(item)),
                          child: Text(context.tr('fee.buy')),
                        ),
                      ],
                    ),
                  )
              else ...<Widget>[
                Wrap(
                  spacing: EcomsbdSpacing.sm,
                  runSpacing: EcomsbdSpacing.xs,
                  children: <Widget>[
                    for (final item in _shelf.packs)
                      ChoiceChip(
                        key: ValueKey<String>('pack-${item.code}'),
                        label: Text(
                          '${bangla ? item.nameBn : item.nameEn} · '
                          '${context.taka(item.payPaisa)}',
                        ),
                        selected: item.code == pack.code,
                        onSelected: (_) => setState(() => _picked = item.code),
                      ),
                  ],
                ),
                CodeField(
                  label: context.tr('fee.packCode'),
                  codeContext: <String, dynamic>{
                    'place': 'PACK',
                    'pack_code': pack.code,
                  },
                  onUsed: () => ref.invalidate(packShelfProvider),
                ),
                Text(context.tr('mp.method'), style: EcomsbdType.caption),
                Wrap(
                  spacing: EcomsbdSpacing.sm,
                  children: <Widget>[
                    for (final method in _shelf.methods)
                      ChoiceChip(
                        key: ValueKey<String>('method-$method'),
                        label: Text(context.tr(manualPaymentMethodKey(method))),
                        selected: method == _payMethod,
                        onSelected: (_) => setState(() => _method = method),
                      ),
                  ],
                ),
                const SizedBox(height: EcomsbdSpacing.sm),
                Text(
                  context.tr('fee.sendTo', <String, Object?>{
                    'amount': context.taka(pack.payPaisa),
                  }),
                  key: const ValueKey<String>('pack-amount'),
                  style: EcomsbdType.body,
                ),
                for (final account in _shelf.accounts)
                  if (account.method == _payMethod)
                    SelectableText(
                      account.label.isEmpty
                          ? account.number
                          : '${account.number} · ${account.label}',
                      style: EcomsbdType.bodyStrong,
                    ),
                const SizedBox(height: EcomsbdSpacing.sm),
                TextField(
                  key: const ValueKey<String>('mp.payer'),
                  controller: _payer,
                  keyboardType: TextInputType.phone,
                  decoration: InputDecoration(
                    labelText: context.tr('mp.payer'),
                    errorText: _checked && !isBdMobile(_payer.text)
                        ? context.tr('mp.invalidPayer')
                        : null,
                  ),
                ),
                const SizedBox(height: EcomsbdSpacing.sm),
                TextField(
                  key: const ValueKey<String>('mp.trx'),
                  controller: _trx,
                  textCapitalization: TextCapitalization.characters,
                  autocorrect: false,
                  decoration: InputDecoration(
                    labelText: context.tr('mp.trx'),
                    helperText: context.tr('mp.trxHint'),
                    helperMaxLines: 3,
                    errorText: _checked && !isTrxId(_trx.text)
                        ? context.tr('mp.invalidTrx')
                        : null,
                  ),
                ),
                const SizedBox(height: EcomsbdSpacing.md),
                FilledButton(
                  key: const ValueKey<String>('mp.submit'),
                  onPressed: _busy ? null : () => unawaited(_pay(pack)),
                  child: Text(context.tr('fee.pay')),
                ),
              ],
              if (_failed != null)
                Text(
                  _failed!,
                  key: const ValueKey<String>('pack-failed'),
                  style: EcomsbdType.caption.copyWith(color: Tone.bad.ink),
                ),
              if (_note != null)
                Text(
                  _note!,
                  key: const ValueKey<String>('pack-note'),
                  style: EcomsbdType.caption.copyWith(color: Tone.good.ink),
                ),
            ],
          ),
        ),
        if (!play) const _Payments(),
      ],
    );
  }
}

class _Payments extends ConsumerWidget {
  const _Payments();

  static Tone _tone(String state) => switch (state) {
    'APPROVED' => Tone.good,
    'REJECTED' => Tone.bad,
    _ => Tone.warning,
  };

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final rows = ref.watch(packPaymentsProvider).valueOrNull ?? const [];
    if (rows.isEmpty) return const SizedBox.shrink();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        SectionHeader(title: context.tr('mp.history')),
        for (final row in rows)
          GlassCard(
            margin: const EdgeInsets.only(bottom: EcomsbdSpacing.sm),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Text(
                  '${row.amount.format()} · '
                  '${context.tr(manualPaymentMethodKey(row.method))} · '
                  '${row.trxId}',
                  style: EcomsbdType.bodyStrong,
                ),
                const SizedBox(height: EcomsbdSpacing.xs),
                StatusChip(
                  label: context.tr(
                    row.refundedAt != null
                        ? 'mp.refunded'
                        : 'mp.state.${row.state}',
                  ),
                  tone: row.refundedAt != null
                      ? Tone.neutral
                      : _tone(row.state),
                ),
                if (row.state == 'REJECTED' && row.reason != null)
                  Text(
                    context.tr('mp.why', <String, Object?>{
                      'reason': row.reason,
                    }),
                    style: EcomsbdType.caption,
                  ),
              ],
            ),
          ),
      ],
    );
  }
}
