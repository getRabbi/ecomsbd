import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_error.dart';
import '../../data/market/market.dart' show creatorProfileProvider;
import '../../data/market/money.dart';
import '../../data/market/withdraw.dart';
import '../../data/network/network_access.dart' show networkAccessProvider;
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import '../creator_studio/studio_page.dart';
import '../market_v2/mv_ui.dart';
import 'method_parts.dart';

/// Where the creator's money goes (`PhonePayout`). The API keeps the number encrypted and
/// answers with dots; a changed number waits and the creator is told. The name is compared
/// here only to say so: nothing is refused for it, staff look before they send.
class PayoutMethodScreen extends ConsumerStatefulWidget {
  const PayoutMethodScreen({super.key});

  @override
  ConsumerState<PayoutMethodScreen> createState() => _PayoutMethodScreenState();
}

class _PayoutMethodScreenState extends ConsumerState<PayoutMethodScreen> {
  static const List<String> _fields = <String>[
    'number',
    'bank_name',
    'branch',
    'account_number',
    'account_name',
  ];

  final Map<String, TextEditingController> _text =
      <String, TextEditingController>{
        for (final field in _fields) field: TextEditingController(),
      };
  final Map<String, FocusNode> _focus = <String, FocusNode>{
    for (final field in _fields) field: FocusNode(),
  };
  String? _kind;
  bool _checked = false;
  bool _busy = false;
  Object? _error;

  /// The field the API refused.
  String? _refused;
  String? _said;

  @override
  void dispose() {
    for (final field in _fields) {
      _text[field]!.dispose();
      _focus[field]!.dispose();
    }
    super.dispose();
  }

  Map<String, String> get _form => <String, String>{
    for (final field in _fields) field: _text[field]!.text,
  };

  Future<void> _save(String kind, ReceiveMethod before, bool held) async {
    final problems = payProblems(kind, _form);
    setState(() {
      _checked = true;
      _error = null;
      _said = null;
    });
    if (problems.isNotEmpty) {
      _focus[problems.first]!.requestFocus();
      return;
    }
    FocusScope.of(context).unfocus();
    setState(() => _busy = true);
    try {
      final saved = await ref
          .read(moneyRepositoryProvider)
          .saveReceiveMethod(payBody(kind, _form));
      ref
        ..invalidate(receiveMethodProvider)
        ..invalidate(moneySummaryProvider)
        ..invalidate(networkAccessProvider);
      if (!mounted) return;
      final moved =
          saved.changedAt != null && saved.changedAt != before.changedAt;
      setState(() {
        _said = moved ? (held ? 'pm.savedWait' : 'pm.savedDue') : 'pm.saved';
        _checked = false;
        for (final field in _text.values) {
          field.clear();
        }
      });
    } on Object catch (error) {
      if (!mounted) return;
      final details = error is ApiError ? error.details : null;
      final field = details?['field'];
      setState(() {
        if (field != 'branch' && _fields.contains(field)) {
          _refused = field as String;
        } else {
          _error = error;
        }
      });
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final answer = ref.watch(receiveMethodProvider);
    final now = answer.valueOrNull;
    final held = ref.watch(moneySummaryProvider).valueOrNull?.held ?? false;
    if (now == null) {
      return StudioPage(
        title: context.tr('pm.title'),
        children: <Widget>[
          if (answer.hasError)
            MvError(
              answer.error!,
              onRetry: () => ref.invalidate(receiveMethodProvider),
            )
          else
            const MvWait(height: 420),
        ],
      );
    }
    final kind =
        _kind ?? (payKinds.contains(now.kind) ? now.kind! : payKinds.first);
    final name =
        ref.watch(creatorProfileProvider).valueOrNull?.displayName ?? '';
    final typed = _text['account_name']!.text;
    final problems = payProblems(kind, _form);
    final saved = now.set
        ? methodText(now.masked, bangla: context.bangla)
        : null;

    Widget field(
      String key,
      String label, {
      String? hint,
      String? example,
      bool digits = false,
    }) => StudioField(
      key: ValueKey<String>('payout-$key'),
      name: label,
      controller: _text[key]!,
      focus: _focus[key],
      hint: hint,
      example: example,
      digits: digits,
      maxLength: digits ? 30 : 80,
      bad: (_checked && problems.contains(key)) || _refused == key
          ? context.tr('pm.bad.$key')
          : null,
      onChanged: (_) => setState(() {
        _refused = null;
        _said = null;
      }),
    );

    return StudioPage(
      title: context.tr('pm.title'),
      foot: MvButton.main(
        context.tr(_busy ? 'pm.saving' : 'pm.save'),
        key: const ValueKey<String>('payout-save'),
        onPressed: _busy ? null : () => unawaited(_save(kind, now, held)),
      ),
      children: <Widget>[
        if (saved != null)
          MvPanel(
            children: <Widget>[
              MvLine(
                lead: MethodMark(now.masked),
                title: context.mv('pm.now', <String, Object?>{'method': saved}),
                sub: now.changedAt == null
                    ? null
                    : context.mv('pm.changed', <String, Object?>{
                        'date': context.shortDate(now.changedAt!),
                      }),
              ),
            ],
          ),
        if (_said != null)
          MvNote(
            context.tr(_said!),
            key: const ValueKey<String>('payout-said'),
          ),
        Semantics(
          header: true,
          child: Text(context.tr('pm.where'), style: mvTitle),
        ),
        RadioGroup<String>(
          groupValue: kind,
          onChanged: (value) => setState(() {
            _kind = value;
            _checked = false;
            _refused = null;
          }),
          child: MvColumn(
            gap: 10,
            children: <Widget>[
              for (final value in payKinds) _kindRow(context, value, kind),
            ],
          ),
        ),
        MvPanel(
          children: <Widget>[
            if (kind == 'BANK') ...<Widget>[
              field('bank_name', context.tr('pm.bankName')),
              field(
                'branch',
                context.tr('pm.branch'),
                hint: context.tr('pm.optional'),
              ),
              field(
                'account_number',
                context.tr('pm.accountNumber'),
                hint: context.tr('pm.accountHint'),
                digits: true,
              ),
            ] else
              field(
                'number',
                context.tr('pm.number.$kind'),
                hint: context.tr('pm.numberHint'),
                example: '01XXXXXXXXX',
                digits: true,
              ),
            field(
              'account_name',
              context.tr('pm.accountName'),
              hint: name.isEmpty
                  ? null
                  : context.tr('pm.nameHint', <String, Object?>{'name': name}),
            ),
            if (typed.trim().isNotEmpty &&
                name.isNotEmpty &&
                !sameName(typed, name))
              MvNote(
                context.tr('pm.nameOther', <String, Object?>{'name': name}),
                key: const ValueKey<String>('payout-other-name'),
              ),
            if (_error != null) MvError(_error!),
          ],
        ),
        for (final key in <String>[
          // A shop that pays straight sees the number, also beside a balance.
          'shops',
          if (held) 'wait',
          'tell',
        ])
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              const Icon(
                Icons.lock_outline_rounded,
                size: 20,
                color: EcomsbdColors.studio,
              ),
              const SizedBox(width: 10),
              Expanded(
                child: Text(
                  '${context.tr('pm.safe.$key')}. ${context.tr('pm.safe.${key}Body')}',
                  style: mvSoft,
                ),
              ),
            ],
          ),
      ],
    );
  }

  Widget _kindRow(BuildContext context, String value, String kind) => Material(
    color: Colors.white,
    shape: RoundedRectangleBorder(
      borderRadius: BorderRadius.circular(14),
      side: BorderSide(
        color: value == kind ? EcomsbdColors.studio : studioLine,
        width: value == kind ? 2 : 1,
      ),
    ),
    clipBehavior: Clip.antiAlias,
    child: RadioListTile<String>(
      key: ValueKey<String>('payout-kind-$value'),
      value: value,
      activeColor: EcomsbdColors.studio,
      contentPadding: const EdgeInsets.symmetric(horizontal: 8),
      title: Row(
        children: <Widget>[
          MethodMark(value),
          const SizedBox(width: 12),
          Expanded(child: Text(context.tr('pm.$value'), style: mvStrong)),
        ],
      ),
    ),
  );
}
