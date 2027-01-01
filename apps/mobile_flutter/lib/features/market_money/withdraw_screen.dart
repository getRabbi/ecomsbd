import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../core/api/api_error.dart';
import '../../data/billing/models.dart' show percentOfBps;
import '../../data/market/deals.dart' show earningsSummaryProvider;
import '../../data/market/money.dart';
import '../../data/market/withdraw.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import '../creator_studio/studio_page.dart';
import '../market_v2/mv_ui.dart';
import 'method_parts.dart';
import 'money_card.dart' show cardLine;
import 'payout_method_screen.dart';

/// Taking money out (`PhoneWithdraw`): how much, where to, the fee, what arrives. The page
/// opens only while ecomsbd holds the money; it closes with `true` to follow the request.
class WithdrawScreen extends ConsumerStatefulWidget {
  const WithdrawScreen({super.key});

  @override
  ConsumerState<WithdrawScreen> createState() => _WithdrawScreenState();
}

class _WithdrawScreenState extends ConsumerState<WithdrawScreen> {
  final TextEditingController _typed = TextEditingController();
  bool _filled = false;

  /// The rate of today, until a `fee_changed` answer brings another one.
  int? _bps;
  bool _changed = false;
  bool _busy = false;
  Object? _error;
  ({int amount, int fee, String key})? _tried;
  ({RailOperation op, DateTime? next})? _sent;

  @override
  void dispose() {
    _typed.dispose();
    super.dispose();
  }

  void _set(String text) => setState(() {
    _typed.value = TextEditingValue(
      text: text,
      selection: TextSelection.collapsed(offset: text.length),
    );
  });

  Future<void> _send(CreatorBalance balance) async {
    final amount = takaToPaisa(_typed.text);
    if (_busy || amount == null) return;
    if (checkAmount(amount, balance) != AmountCheck.ok) return;
    final fee = feeOf(amount, _bps ?? balance.feeBps);
    // The same sums again are the same request; other sums are another one.
    final before = _tried;
    final asked = before != null && before.amount == amount && before.fee == fee
        ? before
        : (
            amount: amount,
            fee: fee,
            key: 'pay-${ref.read(apiClientProvider).newIdempotencyKey()}',
          );
    FocusScope.of(context).unfocus();
    setState(() {
      _tried = asked;
      _busy = true;
      _error = null;
      _changed = false;
    });
    try {
      final op = await ref
          .read(moneyRepositoryProvider)
          .withdraw(
            amountPaisa: asked.amount,
            feePaisa: asked.fee,
            key: asked.key,
          );
      ref
        ..invalidate(moneySummaryProvider)
        ..invalidate(railOperationsProvider)
        ..invalidate(earningsSummaryProvider);
      if (!mounted) return;
      setState(
        () => _sent = (
          op: op,
          next: balance.cooldownDays > 0
              ? op.createdAt.add(Duration(days: balance.cooldownDays))
              : null,
        ),
      );
    } on Object catch (error) {
      if (!mounted) return;
      final fresh = error is ApiError ? changedFeeBps(error.details) : null;
      setState(() {
        if (fresh == null) {
          _error = error;
        } else {
          _bps = fresh;
          _changed = true;
        }
      });
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _method() async {
    await openStudio<void>(context, const PayoutMethodScreen());
    ref.invalidate(moneySummaryProvider);
  }

  @override
  Widget build(BuildContext context) {
    final sent = _sent;
    if (sent != null) return _done(context, sent.op, sent.next);
    final answer = ref.watch(moneySummaryProvider);
    final summary = answer.valueOrNull;
    final balance = summary?.balance;
    if (summary == null) {
      return StudioPage(
        title: context.tr('wd.title'),
        children: <Widget>[
          if (answer.hasError)
            MvError(
              answer.error!,
              onRetry: () => ref.invalidate(moneySummaryProvider),
            )
          else
            const MvWait(height: 420),
        ],
      );
    }
    final view = balance == null || !summary.held
        ? null
        : cardView(balance, hasMethod: summary.receiveSet, now: DateTime.now());
    if (view == null || !(view.act == CardAct.withdraw || view.again)) {
      // Opened while there is nothing to take out: the reason, not a form that fails.
      return StudioPage(
        title: context.tr('wd.title'),
        children: <Widget>[
          MvPanel(
            children: <Widget>[
              Text(
                view == null
                    ? context.tr('se.dueNone')
                    : cardLine(context, balance!, view.line),
                key: const ValueKey<String>('withdraw-closed'),
                style: mvBody,
              ),
            ],
          ),
        ],
      );
    }
    return _form(context, summary, balance!);
  }

  Widget _form(
    BuildContext context,
    MoneySummary summary,
    CreatorBalance balance,
  ) {
    if (!_filled) {
      _filled = true;
      _typed.text = amountText(balance.availablePaisa);
    }
    final amount = takaToPaisa(_typed.text);
    final check = checkAmount(amount, balance);
    final bps = _bps ?? balance.feeBps;
    final fee = feeOf(amount ?? 0, bps);
    final good = check == AmountCheck.ok;
    final has = <String, Object?>{
      'amount': context.taka(balance.availablePaisa),
    };
    final note = switch (check) {
      AmountCheck.ok => context.mv('wd.have', has),
      AmountCheck.high => context.mv('wd.tooMuch', has),
      AmountCheck.empty => context.tr('wd.notANumber'),
      AmountCheck.low => context.mv('wd.tooLittle', <String, Object?>{
        'amount': context.taka(balance.minPaisa),
      }),
    };
    return StudioPage(
      title: context.tr('wd.title'),
      foot: MvButton.main(
        _busy
            ? context.tr('wd.sending')
            : good
            ? context.mv('wd.confirm', <String, Object?>{
                'amount': context.taka(amount!),
              })
            : context.tr('wd.title'),
        key: const ValueKey<String>('withdraw-send'),
        onPressed: good && !_busy ? () => unawaited(_send(balance)) : null,
      ),
      children: <Widget>[
        MvPanel(
          children: <Widget>[
            ExcludeSemantics(
              child: Text(context.tr('wd.howMuch'), style: mvTitle),
            ),
            _AmountBox(
              controller: _typed,
              label: context.tr('wd.howMuch'),
              bad: !good,
              onChanged: (_) => setState(() => _changed = false),
            ),
            Semantics(
              liveRegion: !good,
              child: Text(
                note,
                key: const ValueKey<String>('withdraw-note'),
                style: mvSoft.copyWith(color: good ? null : badInk),
              ),
            ),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: <Widget>[
                for (final pick in quickPicks(balance))
                  MvChip(
                    pick.all
                        ? context.mv('wd.all', <String, Object?>{
                            'amount': context.taka(pick.paisa),
                          })
                        : context.taka(pick.paisa),
                    key: ValueKey<String>('pick-${pick.paisa}'),
                    on: amount == pick.paisa,
                    onTap: () => _set(amountText(pick.paisa)),
                  ),
              ],
            ),
          ],
        ),
        MvPanel(
          children: <Widget>[
            MethodLine(
              masked: summary.receiveMasked,
              hint: context.tr('wd.sendTo'),
              onChange: () => unawaited(_method()),
            ),
          ],
        ),
        MvPanel(
          gap: 10,
          children: <Widget>[
            SumRow(context.tr('wd.amount'), context.taka(amount ?? 0)),
            SumRow(
              bps > 0
                  ? context.mv('wd.fee', <String, Object?>{
                      'rate': context.digits(percentOfBps(bps)),
                    })
                  : context.tr('wd.feeNone'),
              context.taka(fee),
            ),
            const Divider(height: 1, color: studioLine),
            SumRow(
              context.tr('wd.net'),
              context.taka((amount ?? 0) - fee),
              strong: true,
            ),
          ],
        ),
        if (_changed)
          MvNote(
            context.tr('wd.feeChanged'),
            key: const ValueKey<String>('withdraw-fee-changed'),
            bad: true,
          ),
        if (_error != null) MvError(_error!),
        if (balance.cooldownDays > 0)
          Text(
            context.mv('wd.after', <String, Object?>{
              'date': context.fullDate(
                DateTime.now().add(Duration(days: balance.cooldownDays)),
              ),
            }),
            style: mvSoft,
          ),
      ],
    );
  }

  Widget _done(BuildContext context, RailOperation op, DateTime? next) {
    final to =
        methodText(op.destination, bangla: context.bangla) ??
        context.tr('wd.yourMethod');
    return StudioPage(
      title: context.tr('wd.sentTitle'),
      foot: MvButton.main(
        context.tr('wd.followThis'),
        key: const ValueKey<String>('withdraw-follow'),
        onPressed: () => Navigator.of(context).pop(true),
      ),
      children: <Widget>[
        MvPanel(
          key: const ValueKey<String>('withdraw-sent'),
          children: <Widget>[
            const Center(
              child: CircleAvatar(
                radius: 30,
                backgroundColor: EcomsbdColors.goodSoft,
                child: Icon(
                  Icons.check_rounded,
                  size: 32,
                  color: EcomsbdColors.goodInk,
                ),
              ),
            ),
            Semantics(
              liveRegion: true,
              child: Text(
                context.mv('wd.sent', <String, Object?>{
                  'amount': context.taka(op.netPaisa),
                  'to': to,
                }),
                style: mvTitle,
                textAlign: TextAlign.center,
              ),
            ),
            Text(
              context.tr('wd.sentNote'),
              style: mvSoft,
              textAlign: TextAlign.center,
            ),
            if (next != null)
              Text(
                context.mv('wd.sentNext', <String, Object?>{
                  'date': context.fullDate(next),
                }),
                style: mvSoft,
                textAlign: TextAlign.center,
              ),
          ],
        ),
      ],
    );
  }
}

/// The sum, large, with the taka sign in front; plain digits only, Bangla ones too.
class _AmountBox extends StatelessWidget {
  const _AmountBox({
    required this.controller,
    required this.label,
    required this.bad,
    required this.onChanged,
  });

  final TextEditingController controller;
  final String label;
  final bool bad;
  final ValueChanged<String> onChanged;

  static final TextInputFormatter _clean = TextInputFormatter.withFunction((
    old,
    next,
  ) {
    final text = cleanAmount(next.text);
    return text == next.text
        ? next
        : TextEditingValue(
            text: text,
            selection: TextSelection.collapsed(offset: text.length),
          );
  });

  OutlineInputBorder _border(double width) => OutlineInputBorder(
    borderRadius: BorderRadius.circular(14),
    borderSide: BorderSide(
      color: bad ? const Color(0xFFC0353C) : EcomsbdColors.studio,
      width: width,
    ),
  );

  @override
  Widget build(BuildContext context) => Semantics(
    label: label,
    child: TextField(
      key: const ValueKey<String>('withdraw-amount'),
      controller: controller,
      onChanged: onChanged,
      keyboardType: const TextInputType.numberWithOptions(decimal: true),
      inputFormatters: <TextInputFormatter>[_clean],
      style: EcomsbdType.screenTitle.copyWith(
        fontSize: 32,
        color: EcomsbdColors.ink,
      ),
      decoration: InputDecoration(
        prefixText: '৳ ',
        prefixStyle: EcomsbdType.screenTitle.copyWith(
          fontSize: 32,
          color: EcomsbdColors.ink,
        ),
        filled: true,
        fillColor: Colors.white,
        contentPadding: const EdgeInsets.symmetric(
          horizontal: 16,
          vertical: 14,
        ),
        enabledBorder: _border(1.5),
        focusedBorder: _border(2),
      ),
    ),
  );
}
