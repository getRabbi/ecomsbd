import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_error.dart';
import '../../core/money.dart';
import '../../data/market/money.dart';
import '../../design/components/pills.dart';
import '../../design/components/seller_blocks.dart';
import '../../design/components/states.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import '../../widgets/brand/ecoms_logo_loader.dart';
import 'statement_tile.dart';

/// Seller "Creators → Money" on the phone (V5 §5.4.7, WP-M4.5): the weekly
/// statements with where to pay and **Mark paid** (TrxID optional), and the
/// monthly fee invoices paid by bKash / Nagad TrxID. The ESCROW wallet and
/// dispute mediation stay on the web.
class SellerMoneyScreen extends ConsumerWidget {
  const SellerMoneyScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final summary = ref.watch(moneySummaryProvider);
    final statements = ref.watch(statementsProvider);
    final invoices =
        ref.watch(feeInvoicesProvider).asData?.value ?? const <FeeInvoice>[];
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
            title: context.tr('money.title'),
            description: context.tr('money.subtitle'),
          ),
          if (summary.asData?.value case final data?)
            GlassCard(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: <Widget>[
                  Text(
                    context.tr('money.mode.${data.mode}'),
                    style: EcomsbdType.caption,
                  ),
                  if (data.overdue)
                    Text(
                      context.tr('money.overdue'),
                      style: EcomsbdType.caption.copyWith(
                        color: EcomsbdColors.red,
                      ),
                    ),
                ],
              ),
            ),
          GroupTitle(context.tr('money.statements')),
          statements.when(
            data: (rows) => rows.isEmpty
                ? GlassCard(
                    child: EmptyState(
                      icon: Icons.receipt_long_outlined,
                      title: context.tr('money.statementsEmpty'),
                      message: context.tr('money.subtitle'),
                    ),
                  )
                : ListCard(
                    children: <Widget>[
                      for (final statement in rows.take(30))
                        statementRow(
                          context,
                          statement,
                          onTap: canMarkPaid(statement.state)
                              ? () => unawaited(
                                  showModalBottomSheet<void>(
                                    context: context,
                                    isScrollControlled: true,
                                    builder: (_) => _MarkPaidSheet(
                                      statementId: statement.id,
                                    ),
                                  ),
                                )
                              : () {},
                        ),
                    ],
                  ),
            loading: () => const Center(child: EcomsLogoLoader(size: 72)),
            error: (_, _) => GlassCard(
              child: EmptyState(
                icon: Icons.receipt_long_outlined,
                title: context.tr('mkt.loadFailed'),
                message: context.tr('money.subtitle'),
                actionLabel: context.tr('common.retry'),
                onAction: () => ref.invalidate(statementsProvider),
              ),
            ),
          ),
          GroupTitle(context.tr('money.fees')),
          if (invoices.isEmpty)
            GlassCard(child: Text(context.tr('money.feesEmpty')))
          else
            ListCard(
              children: <Widget>[
                for (final invoice in invoices)
                  ListCardRow(
                    icon: Icons.request_quote_outlined,
                    title:
                        '${Money(invoice.amountPaisa).format()} · ${context.tr('money.fee.state.${invoice.state}')}',
                    subtitle: context.tr('money.fee.month', <String, Object?>{
                      'month': invoice.month,
                    }),
                    onTap: invoice.state == 'OPEN'
                        ? () => unawaited(
                            showModalBottomSheet<void>(
                              context: context,
                              isScrollControlled: true,
                              builder: (_) => _FeeSheet(invoice: invoice),
                            ),
                          )
                        : null,
                  ),
              ],
            ),
        ],
      ),
    );
  }
}

class _MarkPaidSheet extends ConsumerStatefulWidget {
  const _MarkPaidSheet({required this.statementId});

  final String statementId;

  @override
  ConsumerState<_MarkPaidSheet> createState() => _MarkPaidSheetState();
}

class _MarkPaidSheetState extends ConsumerState<_MarkPaidSheet> {
  final _trx = TextEditingController();
  String? _message;
  bool _busy = false;

  @override
  void dispose() {
    _trx.dispose();
    super.dispose();
  }

  Future<void> _mark() async {
    setState(() {
      _busy = true;
      _message = null;
    });
    try {
      final trx = _trx.text.trim();
      await ref
          .read(moneyRepositoryProvider)
          .markPaid(widget.statementId, trxRef: trx.isEmpty ? null : trx);
      ref
        ..invalidate(statementsProvider)
        ..invalidate(moneySummaryProvider);
      if (mounted) Navigator.of(context).pop();
    } on ApiError catch (error) {
      if (mounted) setState(() => _message = error.displayMessage);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final detail = ref.watch(statementDetailProvider(widget.statementId));
    final statement = detail.asData?.value;
    return Padding(
      padding: EdgeInsets.fromLTRB(
        EcomsbdSpacing.page,
        EcomsbdSpacing.md,
        EcomsbdSpacing.page,
        MediaQuery.viewInsetsOf(context).bottom + EcomsbdSpacing.md,
      ),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          if (statement != null) ...<Widget>[
            Text(
              '${Money(statement.amountPaisa).format()} · ${statement.counterpart}',
              style: EcomsbdType.sectionTitle,
            ),
            Text(
              statement.payTo == null
                  ? context.tr('money.payToMissing')
                  : context.tr('money.payTo', <String, Object?>{
                      'to': payToLine(statement.payTo),
                    }),
              style: EcomsbdType.body,
            ),
            if (statement.orders.isNotEmpty)
              Text(statement.orders.join(', '), style: EcomsbdType.caption),
          ] else
            const Center(child: EcomsLogoLoader(size: 48)),
          TextField(
            controller: _trx,
            maxLength: 40,
            decoration: InputDecoration(
              labelText: context.tr('money.trxRef'),
              counterText: '',
            ),
          ),
          if (_message != null) Text(_message!, style: EcomsbdType.caption),
          FilledButton(
            onPressed: _busy ? null : () => unawaited(_mark()),
            child: Text(context.tr('money.markPaid')),
          ),
        ],
      ),
    );
  }
}

class _FeeSheet extends ConsumerStatefulWidget {
  const _FeeSheet({required this.invoice});

  final FeeInvoice invoice;

  @override
  ConsumerState<_FeeSheet> createState() => _FeeSheetState();
}

class _FeeSheetState extends ConsumerState<_FeeSheet> {
  final _payer = TextEditingController();
  final _trx = TextEditingController();
  String _method = 'BKASH';
  String? _message;
  bool _busy = false;

  @override
  void dispose() {
    _payer.dispose();
    _trx.dispose();
    super.dispose();
  }

  Future<void> _pay() async {
    if (_payer.text.trim().isEmpty || _trx.text.trim().isEmpty) return;
    setState(() {
      _busy = true;
      _message = null;
    });
    try {
      await ref
          .read(moneyRepositoryProvider)
          .payFee(
            widget.invoice.id,
            method: _method,
            payerNumber: _payer.text.trim(),
            trxId: _trx.text.trim(),
          );
      ref.invalidate(feeInvoicesProvider);
      if (mounted) Navigator.of(context).pop();
    } on ApiError catch (error) {
      if (mounted) setState(() => _message = error.displayMessage);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: EdgeInsets.fromLTRB(
        EcomsbdSpacing.page,
        EcomsbdSpacing.md,
        EcomsbdSpacing.page,
        MediaQuery.viewInsetsOf(context).bottom + EcomsbdSpacing.md,
      ),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Text(
            '${Money(widget.invoice.amountPaisa).format()} · ${context.tr('money.fee.month', <String, Object?>{'month': widget.invoice.month})}',
            style: EcomsbdType.sectionTitle,
          ),
          DropdownButton<String>(
            isExpanded: true,
            value: _method,
            items: const <DropdownMenuItem<String>>[
              DropdownMenuItem<String>(value: 'BKASH', child: Text('bKash')),
              DropdownMenuItem<String>(value: 'NAGAD', child: Text('Nagad')),
            ],
            onChanged: (value) => setState(() => _method = value ?? _method),
          ),
          TextField(
            controller: _payer,
            keyboardType: TextInputType.phone,
            maxLength: 20,
            decoration: InputDecoration(
              labelText: context.tr('money.fee.payer'),
              counterText: '',
            ),
          ),
          TextField(
            controller: _trx,
            maxLength: 40,
            decoration: InputDecoration(
              labelText: context.tr('money.fee.trx'),
              counterText: '',
            ),
          ),
          if (_message != null) Text(_message!, style: EcomsbdType.caption),
          FilledButton(
            onPressed: _busy ? null : () => unawaited(_pay()),
            child: Text(context.tr('money.fee.send')),
          ),
        ],
      ),
    );
  }
}
