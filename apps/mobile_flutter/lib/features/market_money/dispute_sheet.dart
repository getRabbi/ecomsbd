import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_error.dart';
import '../../data/market/money.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';

/// Open a dispute from a money row (V5 §3.11, WP-M4.5): about a commission
/// (who the order counts for, the amount) or a contract (content, fraud).
/// Both sides then answer within 72 hours; mediation happens on the web.
Future<void> showDisputeSheet(
  BuildContext context, {
  String? commissionId,
  String? contractId,
}) {
  return showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    builder: (_) =>
        _DisputeSheet(commissionId: commissionId, contractId: contractId),
  );
}

class _DisputeSheet extends ConsumerStatefulWidget {
  const _DisputeSheet({this.commissionId, this.contractId});

  final String? commissionId;
  final String? contractId;

  @override
  ConsumerState<_DisputeSheet> createState() => _DisputeSheetState();
}

class _DisputeSheetState extends ConsumerState<_DisputeSheet> {
  final _summary = TextEditingController();
  late String _kind = widget.commissionId != null
      ? 'COMMISSION_AMOUNT'
      : 'CONTENT_BREACH';
  String? _message;
  bool _busy = false;

  List<String> get _kinds => <String>[
    if (widget.commissionId != null) ...<String>[
      'ATTRIBUTION',
      'COMMISSION_AMOUNT',
    ],
    if (widget.contractId != null) ...<String>['CONTENT_BREACH', 'FRAUD'],
  ];

  @override
  void dispose() {
    _summary.dispose();
    super.dispose();
  }

  Future<void> _send() async {
    if (_summary.text.trim().length < 3) return;
    setState(() {
      _busy = true;
      _message = null;
    });
    final aboutCommission =
        _kind == 'ATTRIBUTION' || _kind == 'COMMISSION_AMOUNT';
    try {
      await ref
          .read(moneyRepositoryProvider)
          .openDispute(
            kind: _kind,
            summary: _summary.text.trim(),
            commissionId: aboutCommission ? widget.commissionId : null,
            contractId: aboutCommission ? null : widget.contractId,
          );
      ref.invalidate(disputesProvider);
      if (mounted) setState(() => _message = context.tr('dispute.sent'));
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
          Text(context.tr('dispute.open'), style: EcomsbdType.sectionTitle),
          DropdownButton<String>(
            isExpanded: true,
            value: _kinds.contains(_kind) ? _kind : _kinds.first,
            items: <DropdownMenuItem<String>>[
              for (final kind in _kinds)
                DropdownMenuItem<String>(
                  value: kind,
                  child: Text(
                    context.tr('dispute.kind.$kind'),
                    overflow: TextOverflow.ellipsis,
                  ),
                ),
            ],
            onChanged: (value) => setState(() => _kind = value ?? _kind),
          ),
          TextField(
            controller: _summary,
            maxLength: 1000,
            minLines: 2,
            maxLines: 4,
            decoration: InputDecoration(
              labelText: context.tr('dispute.summary'),
              counterText: '',
            ),
          ),
          if (_message != null) Text(_message!, style: EcomsbdType.caption),
          const SizedBox(height: 6),
          FilledButton(
            onPressed: _busy ? null : () => unawaited(_send()),
            child: Text(context.tr('dispute.send')),
          ),
        ],
      ),
    );
  }
}
