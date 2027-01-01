import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_error.dart';
import '../../data/billing/billing_providers.dart';
import '../../data/billing/models.dart';
import '../../design/components/badges.dart';
import '../../design/components/fee_breakdown.dart';
import '../../design/components/surfaces.dart';
import '../../design/glass.dart';
import '../../design/tokens.dart';
import '../../l10n/app_locale.dart';
import '../../l10n/app_strings.dart';
import '../market_v2/mv_ui.dart';
import '../shared/data_state.dart';
import 'plans_card.dart';
import 'workstation_screen.dart';

bool isBangla(BuildContext context) => context.strings.locale == AppLocale.bn;

String _words(Object error) => error is ApiError
    ? error.displayMessage
    : ApiError.unexpected(error).displayMessage;

/// The offer that waits for a phone, and the code field, under a deal's numbers.
List<Widget> dealOffers({
  required Offer? locked,
  required Map<String, dynamic> context,
  required VoidCallback onChanged,
}) => <Widget>[
  if (locked != null) PhoneUnlock(offer: locked, onDone: onChanged),
  CodeField(codeContext: context, onUsed: onChanged),
];

/// A deal being written: asks the server a moment after the price stops changing.
class DealFee extends ConsumerStatefulWidget {
  const DealFee({
    required this.type,
    required this.amountPaisa,
    super.key,
    this.note,
  });

  /// `COMMISSION` (for one delivered order) or `SPONSOR`.
  final String type;
  final int? amountPaisa;
  final String? note;

  @override
  ConsumerState<DealFee> createState() => _DealFeeState();
}

class _DealFeeState extends ConsumerState<DealFee> {
  late int? _asked = widget.amountPaisa;
  Timer? _timer;

  @override
  void didUpdateWidget(DealFee old) {
    super.didUpdateWidget(old);
    if (old.amountPaisa == widget.amountPaisa) return;
    _timer?.cancel();
    _timer = Timer(
      const Duration(milliseconds: 400),
      () => setState(() => _asked = widget.amountPaisa),
    );
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final asked = _asked;
    if (asked == null || asked <= 0 || (widget.amountPaisa ?? 0) <= 0) {
      return const SizedBox.shrink();
    }
    final provider = dealQuoteProvider((type: widget.type, amount: asked));
    final quote = ref.watch(provider).valueOrNull;
    if (quote == null) return const SizedBox.shrink();
    final offer = quote.view.offer;
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: EcomsbdSpacing.sm),
      child: FeeBreakdown(
        view: quote.view,
        children: <Widget>[
          if (widget.note != null)
            Text(widget.note!, style: EcomsbdType.caption),
          PlanSaveLine(view: quote.view),
          const FeeChangeBanner(),
          if (widget.type == 'COMMISSION' && offer != null)
            Text(
              context.tr('fee.upTo', <String, Object?>{
                'name': offer.name(bangla: isBangla(context)),
                'amount': context.taka(quote.upToPaisa),
              }),
              style: EcomsbdType.caption,
            ),
          ...dealOffers(
            locked: quote.locked,
            context: <String, dynamic>{
              'place': 'DEAL',
              'deal_type': widget.type,
              'amount_paisa': asked,
            },
            onChanged: () => ref.invalidate(provider),
          ),
        ],
      ),
    );
  }
}

/// A deal already made. Only one with an offer asks for the offer's name and state.
class MadeDealFee extends ConsumerWidget {
  const MadeDealFee({
    required this.dealId,
    required this.creatorPaisa,
    required this.feePaisa,
    super.key,
    this.discountPaisa = 0,
    this.promotionId,
  });

  final String dealId;
  final int creatorPaisa;
  final int feePaisa;
  final int discountPaisa;
  final String? promotionId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final mine = promotionId == null
        ? null
        : ref.watch(myOffersProvider).valueOrNull;
    return FeeBreakdown(
      view: FeeView.made(
        creatorPaisa: creatorPaisa,
        feePaisa: feePaisa,
        discountPaisa: discountPaisa,
        offer: mine?.usedOffer(promotionId),
      ),
      held: mine?.held.contains(dealId) ?? false,
    );
  }
}

/// "Have a code?": check first, then use. The sentence is the server's own, so the web
/// and the phone say the same. Only who may manage billing sees it, as in the API.
class CodeField extends ConsumerStatefulWidget {
  const CodeField({
    required this.codeContext,
    required this.onUsed,
    super.key,
    this.label,
  });

  final Map<String, dynamic> codeContext;
  final VoidCallback onUsed;
  final String? label;

  @override
  ConsumerState<CodeField> createState() => _CodeFieldState();
}

class _CodeFieldState extends ConsumerState<CodeField> {
  final _code = TextEditingController();
  bool _open = false;
  bool _busy = false;
  bool _used = false;
  CodeAnswer? _answer;
  String? _failed;

  @override
  void dispose() {
    _code.dispose();
    super.dispose();
  }

  Future<void> _send({required bool apply}) async {
    setState(() {
      _busy = true;
      _failed = null;
    });
    try {
      final answer = await ref
          .read(billingRepositoryProvider)
          .code(_code.text, apply: apply, context: widget.codeContext);
      if (!mounted) return;
      setState(() {
        _answer = answer;
        _used = apply && answer.valid;
      });
      if (_used) {
        ref.invalidate(myOffersProvider);
        widget.onUsed();
      }
    } on Object catch (error) {
      if (mounted) {
        setState(() {
          _answer = null;
          _failed = _words(error);
        });
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  String _done(BuildContext context) => context.tr(
    _answer?.result == 'APPLIED'
        ? 'fee.applied'
        : widget.codeContext['place'] == 'PACK'
        ? 'fee.savedPack'
        : 'fee.saved',
  );

  @override
  Widget build(BuildContext context) {
    if (!ref.watch(canManageBillingProvider)) return const SizedBox.shrink();
    final answer = _answer;
    final valid = answer?.valid ?? false;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      mainAxisSize: MainAxisSize.min,
      children: <Widget>[
        TextButton.icon(
          key: const ValueKey<String>('code-open'),
          onPressed: () => setState(() => _open = !_open),
          icon: const Icon(Icons.local_offer_outlined, size: 18),
          label: Text(widget.label ?? context.tr('fee.haveCode')),
        ),
        if (_open) ...<Widget>[
          Row(
            children: <Widget>[
              Expanded(
                child: TextField(
                  key: const ValueKey<String>('code-input'),
                  controller: _code,
                  maxLength: 32,
                  autocorrect: false,
                  textCapitalization: TextCapitalization.characters,
                  onChanged: (_) => setState(() {
                    _answer = null;
                    _used = false;
                  }),
                  decoration: InputDecoration(
                    labelText: context.tr('fee.code'),
                    counterText: '',
                    isDense: true,
                  ),
                ),
              ),
              if (!_used) ...<Widget>[
                const SizedBox(width: EcomsbdSpacing.sm),
                FilledButton(
                  key: ValueKey<String>(valid ? 'code-use' : 'code-check'),
                  onPressed: _busy || _code.text.trim().isEmpty
                      ? null
                      : () => unawaited(_send(apply: valid)),
                  child: Text(context.tr(valid ? 'fee.use' : 'fee.check')),
                ),
              ],
            ],
          ),
          if (answer != null)
            Padding(
              padding: const EdgeInsets.only(top: EcomsbdSpacing.xs),
              child: Text(
                <String>[
                  if (isBangla(context)) answer.messageBn else answer.messageEn,
                  if (_used) _done(context),
                ].join(' '),
                key: const ValueKey<String>('code-answer'),
                style: EcomsbdType.caption.copyWith(
                  color: (valid ? Tone.good : Tone.bad).ink,
                ),
              ),
            ),
          if (_failed != null)
            Text(
              _failed!,
              style: EcomsbdType.caption.copyWith(color: Tone.bad.ink),
            ),
        ],
      ],
    );
  }
}

/// "Verify your phone to unlock" (D3): an offer that is one per person waits for a
/// texted code.
class PhoneUnlock extends ConsumerStatefulWidget {
  const PhoneUnlock({required this.offer, required this.onDone, super.key});

  final Offer offer;
  final VoidCallback onDone;

  @override
  ConsumerState<PhoneUnlock> createState() => _PhoneUnlockState();
}

class _PhoneUnlockState extends ConsumerState<PhoneUnlock> {
  final _input = TextEditingController();
  bool _open = false;
  bool _busy = false;
  String? _challenge;
  String? _failed;

  @override
  void dispose() {
    _input.dispose();
    super.dispose();
  }

  Future<void> _next() async {
    setState(() {
      _busy = true;
      _failed = null;
    });
    final repository = ref.read(billingRepositoryProvider);
    try {
      final challenge = _challenge;
      if (challenge == null) {
        final started = await repository.startPhone(_input.text);
        if (!mounted) return;
        _input.clear();
        setState(() => _challenge = started);
      } else {
        await repository.verifyPhone(challenge, _input.text);
        if (!mounted) return;
        ref.invalidate(myOffersProvider);
        widget.onDone();
      }
    } on Object catch (error) {
      if (mounted) setState(() => _failed = _words(error));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    if (!ref.watch(canManageBillingProvider)) return const SizedBox.shrink();
    final asksCode = _challenge != null;
    return GlassSurface(
      key: const ValueKey<String>('phone-unlock'),
      fill: Tone.info.surface,
      borderColor: Tone.info.ink.withValues(alpha: 0.18),
      borderRadius: EcomsbdRadii.card,
      margin: const EdgeInsets.symmetric(vertical: EcomsbdSpacing.sm),
      padding: const EdgeInsets.all(EcomsbdSpacing.sm),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          TextButton(
            key: const ValueKey<String>('phone-open'),
            onPressed: () => setState(() => _open = !_open),
            child: Text(
              context.tr('fee.verifyTitle', <String, Object?>{
                'name': widget.offer.name(bangla: isBangla(context)),
              }),
            ),
          ),
          if (_open) ...<Widget>[
            Text(context.tr('fee.verifyWhy'), style: EcomsbdType.caption),
            const SizedBox(height: EcomsbdSpacing.sm),
            TextField(
              key: ValueKey<String>(asksCode ? 'phone-code' : 'phone-number'),
              controller: _input,
              keyboardType: asksCode
                  ? TextInputType.number
                  : TextInputType.phone,
              autofillHints: <String>[
                if (asksCode)
                  AutofillHints.oneTimeCode
                else
                  AutofillHints.telephoneNumber,
              ],
              onChanged: (_) => setState(() {}),
              decoration: InputDecoration(
                labelText: context.tr(asksCode ? 'fee.smsCode' : 'fee.phone'),
                errorText: _failed,
                errorMaxLines: 3,
                isDense: true,
              ),
            ),
            const SizedBox(height: EcomsbdSpacing.sm),
            FilledButton(
              key: const ValueKey<String>('phone-next'),
              onPressed: _busy || _input.text.trim().length < (asksCode ? 4 : 6)
                  ? null
                  : () => unawaited(_next()),
              child: Text(context.tr(asksCode ? 'fee.verify' : 'fee.sendCode')),
            ),
          ],
        ],
      ),
    );
  }
}

/// One line about an offer the shop can use on a deal now. No offer, no box.
class OfferBanner extends ConsumerWidget {
  const OfferBanner({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final item = ref.watch(myOffersProvider).valueOrNull?.banner;
    if (item == null) return const SizedBox.shrink();
    final bangla = isBangla(context);
    final ends = item.offer.endsAt;
    return GlassCard(
      key: const ValueKey<String>('offer-banner'),
      margin: const EdgeInsets.only(bottom: EcomsbdSpacing.md),
      onTap: () => openWorkstation(context),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Icon(Icons.local_offer_outlined, size: 20, color: Tone.good.ink),
          const SizedBox(width: EcomsbdSpacing.sm),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Text(
                  item.offer.name(bangla: bangla),
                  style: EcomsbdType.bodyStrong,
                ),
                Text(
                  <String>[
                    item.offer.rule(bangla: bangla),
                    if (ends != null)
                      '(${context.tr('fee.until', <String, Object?>{'date': formatDay(ends)})})',
                  ].join(' '),
                  style: EcomsbdType.caption,
                ),
              ],
            ),
          ),
          const Icon(Icons.chevron_right_rounded),
        ],
      ),
    );
  }
}
