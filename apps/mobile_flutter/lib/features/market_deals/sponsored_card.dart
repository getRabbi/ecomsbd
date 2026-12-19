import 'dart:async';

import 'package:flutter/material.dart';

import '../../core/money.dart';
import '../../data/hire/placements.dart';
import '../../data/market/deals.dart';
import '../../data/market/market.dart';
import '../../design/tokens.dart';
import '../../l10n/app_locale.dart';
import '../../l10n/app_strings.dart';
import '../hire/ad_placement.dart';
import '../settings/delivery_rules_screen.dart' show takaToPaisa;
import '../billing/fee_widgets.dart';

/// V5 WP-M6.4: a sponsored post in deal chat (ESCROW). The card shows the
/// state, what this side pays or receives, the next date, the post link and
/// only this side's next steps ([sponsorActions]).
class SponsoredCard extends StatefulWidget {
  const SponsoredCard({
    required this.view,
    required this.busy,
    required this.onAction,
    super.key,
  });

  final Sponsorship view;
  final bool busy;

  /// `(action, body)`: the screen calls the API and reloads the chat.
  final void Function(String action, Map<String, dynamic>? body) onAction;

  @override
  State<SponsoredCard> createState() => _SponsoredCardState();
}

class _SponsoredCardState extends State<SponsoredCard> {
  final _url = TextEditingController();
  final _note = TextEditingController();
  String _platform = channelPlatforms.first;

  @override
  void dispose() {
    _url.dispose();
    _note.dispose();
    super.dispose();
  }

  String _date(DateTime? value) => value == null
      ? ''
      : MaterialLocalizations.of(context).formatShortDate(value.toLocal());

  void _act(String action) {
    Map<String, dynamic>? body;
    if (action == 'post') {
      body = <String, dynamic>{'platform': _platform, 'url': _url.text.trim()};
    } else if (action == 'changes') {
      body = <String, dynamic>{'note': _note.text.trim()};
    }
    widget.onAction(action, body);
  }

  bool _ready(String action) {
    if (action == 'post') return _url.text.trim().length >= 8;
    if (action == 'changes') return _note.text.trim().isNotEmpty;
    return true;
  }

  @override
  Widget build(BuildContext context) {
    final view = widget.view;
    final actions = sponsorActions(view);
    final placement = readPlacement(<String>[view.brief]);
    final caption = EcomsbdType.caption.copyWith(color: EcomsbdColors.muted);
    return Container(
      key: Key('sponsored-${view.id}'),
      margin: const EdgeInsets.only(bottom: 8),
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        border: Border.all(color: EcomsbdColors.green),
        borderRadius: BorderRadius.circular(14),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Text(
            context.tr('deal.sponsor.label', <String, Object?>{
              'fee': Money(view.feePaisa).format(),
            }),
            style: EcomsbdType.body.copyWith(fontWeight: FontWeight.w600),
          ),
          Text(
            context.tr('deal.sponsor.state.${view.state}'),
            style: EcomsbdType.caption,
          ),
          const SizedBox(height: 4),
          Text(view.brief, style: EcomsbdType.body),
          const SizedBox(height: 4),
          if (placement != null) ...<Widget>[
            AdPlacement(format: placement.format, position: placement.position),
            const SizedBox(height: 4),
          ],
          if (view.seller)
            MadeDealFee(
              dealId: view.id,
              creatorPaisa: view.feePaisa,
              feePaisa: view.platformFeePaisa,
              discountPaisa: view.feeDiscountPaisa,
              promotionId: view.promotionId,
            )
          else
            Text(
              context.tr('deal.sponsor.creatorNet', <String, Object?>{
                'net': Money(view.creatorNetPaisa).format(),
              }),
              style: caption,
            ),
          if (view.state == 'OFFERED' && view.offerExpiresAt != null)
            Text(
              context.tr('deal.sponsor.expires', <String, Object?>{
                'date': _date(view.offerExpiresAt),
              }),
              style: caption,
            ),
          if (view.state == 'FUNDED' && view.postDueAt != null)
            Text(
              context.tr('deal.sponsor.due', <String, Object?>{
                'date': _date(view.postDueAt),
              }),
              style: caption,
            ),
          if (view.state == 'POST_SUBMITTED' && view.reviewDueAt != null)
            Text(
              context.tr('deal.sponsor.reviewDue', <String, Object?>{
                'date': _date(view.reviewDueAt),
              }),
              style: caption,
            ),
          if (view.state == 'FUNDED' && view.changeNote != null)
            Text(
              context.tr('deal.sponsor.changeNote', <String, Object?>{
                'note': view.changeNote,
              }),
              style: caption,
            ),
          if (view.postUrl != null)
            SelectableText(view.postUrl!, style: caption),
          if (actions.contains('post')) ...<Widget>[
            const SizedBox(height: 6),
            DropdownButton<String>(
              value: _platform,
              isExpanded: true,
              items: <DropdownMenuItem<String>>[
                for (final platform in channelPlatforms)
                  DropdownMenuItem<String>(
                    value: platform,
                    child: Text(platform),
                  ),
              ],
              onChanged: (value) =>
                  setState(() => _platform = value ?? _platform),
            ),
            TextField(
              key: const Key('sponsor-post-url'),
              controller: _url,
              maxLength: 300,
              keyboardType: TextInputType.url,
              onChanged: (_) => setState(() {}),
              decoration: InputDecoration(
                labelText: context.tr('deal.sponsor.postUrl'),
                counterText: '',
                isDense: true,
              ),
            ),
          ],
          if (actions.contains('changes'))
            TextField(
              key: const Key('sponsor-note'),
              controller: _note,
              maxLength: 300,
              onChanged: (_) => setState(() {}),
              decoration: InputDecoration(
                labelText: context.tr('deal.sponsor.note'),
                counterText: '',
                isDense: true,
              ),
            ),
          if (actions.isNotEmpty)
            Wrap(
              spacing: 4,
              children: <Widget>[
                for (final action in actions)
                  TextButton(
                    key: Key('sponsor-$action'),
                    onPressed: widget.busy || !_ready(action)
                        ? null
                        : () => _act(action),
                    child: Text(context.tr('deal.sponsor.action.$action')),
                  ),
              ],
            ),
        ],
      ),
    );
  }
}

/// The seller's offer form (a bottom sheet): fee in taka, days to post, the ad's
/// format and position (the brief's first line, fees P1), brief. The API reserves
/// the fee + platform fee when it is sent.
Future<void> showSponsoredOfferSheet(
  BuildContext context, {
  required Future<void> Function(int feePaisa, int days, String brief) onSend,
}) {
  return showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    builder: (_) => _SponsoredOfferSheet(onSend: onSend),
  );
}

class _SponsoredOfferSheet extends StatefulWidget {
  const _SponsoredOfferSheet({required this.onSend});

  final Future<void> Function(int feePaisa, int days, String brief) onSend;

  @override
  State<_SponsoredOfferSheet> createState() => _SponsoredOfferSheetState();
}

class _SponsoredOfferSheetState extends State<_SponsoredOfferSheet> {
  final _fee = TextEditingController();
  final _days = TextEditingController(text: '7');
  final _brief = TextEditingController();
  String _format = '';
  String? _position;
  bool _sending = false;

  @override
  void dispose() {
    _fee.dispose();
    _days.dispose();
    _brief.dispose();
    super.dispose();
  }

  int? get _feePaisa {
    final value = takaToPaisa(_fee.text);
    return value != null && value > 0 ? value : null;
  }

  int? get _dueDays {
    final value = int.tryParse(_days.text.trim());
    return value != null && value >= 1 && value <= 30 ? value : null;
  }

  /// The API takes 500 characters, the placement line included.
  int get _room {
    final line = placementLine(_format, _position, bangla: _bangla);
    return 500 - (line == null ? 0 : line.length + 1);
  }

  bool get _bangla => activeAppLocale == AppLocale.bn;

  bool get _ready =>
      _feePaisa != null &&
      _dueDays != null &&
      _brief.text.trim().isNotEmpty &&
      _brief.text.trim().length <= _room;

  Future<void> _send() async {
    setState(() => _sending = true);
    try {
      await widget.onSend(
        _feePaisa!,
        _dueDays!,
        withPlacement(_brief.text, _format, _position, bangla: _bangla),
      );
      if (mounted) Navigator.of(context).pop();
    } finally {
      if (mounted) setState(() => _sending = false);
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
      child: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: <Widget>[
            Text(
              context.tr('deal.sponsor.make'),
              style: EcomsbdType.sectionTitle,
            ),
            Row(
              children: <Widget>[
                Expanded(
                  child: TextField(
                    key: const Key('sponsor-fee'),
                    controller: _fee,
                    keyboardType: const TextInputType.numberWithOptions(
                      decimal: true,
                    ),
                    onChanged: (_) => setState(() {}),
                    decoration: InputDecoration(
                      labelText: context.tr('deal.sponsor.fee'),
                    ),
                  ),
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: TextField(
                    key: const Key('sponsor-days'),
                    controller: _days,
                    keyboardType: TextInputType.number,
                    onChanged: (_) => setState(() {}),
                    decoration: InputDecoration(
                      labelText: context.tr('deal.sponsor.days'),
                    ),
                  ),
                ),
              ],
            ),
            DropdownButtonFormField<String>(
              key: const Key('sponsor-format'),
              isExpanded: true,
              initialValue: _format,
              decoration: InputDecoration(
                labelText: context.tr('ad.sponsorFormat'),
              ),
              items: <DropdownMenuItem<String>>[
                DropdownMenuItem<String>(
                  value: '',
                  child: Text(context.tr('ad.noFormat')),
                ),
                for (final code in adFormats.keys)
                  DropdownMenuItem<String>(
                    value: code,
                    child: Text(
                      context.tr('ad.formats.$code'),
                      overflow: TextOverflow.ellipsis,
                    ),
                  ),
              ],
              onChanged: (value) => setState(() {
                _format = value ?? '';
                _position = null;
              }),
            ),
            if (_format.isNotEmpty) ...<Widget>[
              AdPositionField(
                format: _format,
                value: _position,
                onChanged: (value) => setState(() => _position = value),
              ),
              const SizedBox(height: EcomsbdSpacing.sm),
              AdPlacement(format: _format, position: _position, facts: true),
            ],
            TextField(
              key: const Key('sponsor-brief'),
              controller: _brief,
              maxLength: _room,
              minLines: 2,
              maxLines: 4,
              onChanged: (_) => setState(() {}),
              decoration: InputDecoration(
                labelText: context.tr('deal.sponsor.brief'),
              ),
            ),
            DealFee(type: 'SPONSOR', amountPaisa: _feePaisa),
            Text(context.tr('deal.sponsor.hint'), style: EcomsbdType.caption),
            const SizedBox(height: EcomsbdSpacing.md),
            FilledButton(
              key: const Key('sponsor-send'),
              onPressed: _sending || !_ready ? null : () => unawaited(_send()),
              child: Text(context.tr('deal.sponsor.send')),
            ),
          ],
        ),
      ),
    );
  }
}
