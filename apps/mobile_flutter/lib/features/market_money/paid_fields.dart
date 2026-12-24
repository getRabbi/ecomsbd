import 'package:flutter/material.dart';

import '../../data/market/money.dart';
import '../../l10n/app_strings.dart';

/// How a payment was sent, and its TrxID: what [paidRef] writes for the payee.
class PaidFields extends StatelessWidget {
  const PaidFields({
    required this.method,
    required this.onMethod,
    required this.reference,
    super.key,
  });

  /// A key of [payMethods]; `null` until one is picked.
  final String? method;
  final ValueChanged<String?> onMethod;
  final TextEditingController reference;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: <Widget>[
      DropdownButton<String>(
        key: const ValueKey<String>('paid-method'),
        isExpanded: true,
        value: method,
        hint: Text(context.tr('money.payMethod')),
        items: <DropdownMenuItem<String>>[
          for (final code in payMethods.keys)
            DropdownMenuItem<String>(
              value: code,
              child: Text(context.tr('money.payMethod.$code')),
            ),
        ],
        onChanged: onMethod,
      ),
      TextField(
        key: const ValueKey<String>('paid-trx'),
        controller: reference,
        maxLength: 30,
        decoration: InputDecoration(
          labelText: context.tr('money.trxRef'),
          counterText: '',
        ),
      ),
    ],
  );
}
