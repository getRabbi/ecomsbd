import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../core/api/api_error.dart';
import '../../core/money.dart';
import '../../data/market/deals.dart';
import '../../data/market/trust.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_locale.dart';
import '../../l10n/app_strings.dart';
import '../hire/review_card.dart';

/// One contract from either side (V5 §5.3.6, §5.4.5): terms, clicks, the code,
/// and pause / resume / end with a reason. A creator also gets the share panel
/// and can accept a pending terms change.
class ContractTile extends ConsumerStatefulWidget {
  const ContractTile({
    required this.contract,
    required this.side,
    required this.onChanged,
    this.reviewsOpen = false,
    super.key,
  });

  final Contract contract;

  /// Show the reviews at once: one waits to be written, or a notice led here.
  final bool reviewsOpen;

  /// `SELLER` or `CREATOR`: the side the active workspace is on.
  final String side;
  final VoidCallback onChanged;

  @override
  ConsumerState<ContractTile> createState() => _ContractTileState();
}

class _ContractTileState extends ConsumerState<ContractTile> {
  final _reason = TextEditingController();
  bool _busy = false;
  String? _error;

  @override
  void dispose() {
    _reason.dispose();
    super.dispose();
  }

  Future<void> _act(String action, {bool needsReason = false}) async {
    final reason = _reason.text.trim();
    if (needsReason && reason.isEmpty) {
      setState(() => _error = context.tr('deal.reason'));
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await ref
          .read(dealsRepositoryProvider)
          .contractAction(
            widget.contract.id,
            action,
            reason: needsReason ? reason : null,
          );
      widget.onChanged();
    } on ApiError catch (error) {
      if (mounted) setState(() => _error = error.displayMessage);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final contract = widget.contract;
    final bangla = activeAppLocale == AppLocale.bn;
    final canResume =
        contract.status == 'PAUSED' &&
        (contract.pausedBy == null || contract.pausedBy == widget.side);
    return Padding(
      padding: const EdgeInsets.only(bottom: EcomsbdSpacing.md),
      child: GlassCard(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Text(
              contract.title(bangla: bangla),
              style: EcomsbdType.sectionTitle,
              maxLines: 2,
              overflow: TextOverflow.ellipsis,
            ),
            const SizedBox(height: 4),
            Text(
              '${contract.counterpart.label} · ${rateLabel(contract.terms)} · '
              '${context.tr('deal.status.${contract.offAir ? 'PAUSED' : contract.status}')}',
              style: EcomsbdType.caption.copyWith(color: EcomsbdColors.muted),
            ),
            Text(
              '${context.tr('deal.perDelivered', <String, Object?>{'amount': Money(contract.perDeliveredPaisa).format()})} · '
              '${context.tr('deal.clicks', <String, Object?>{'human': contract.humanClicks})}',
              style: EcomsbdType.caption,
            ),
            DealReview(
              contractId: contract.id,
              side: widget.side,
              open: widget.reviewsOpen,
            ),
            if (contract.offAir) ...<Widget>[
              const SizedBox(height: 6),
              Text(
                context.tr('deal.offAir.${widget.side}'),
                style: EcomsbdType.body.copyWith(color: EcomsbdColors.red),
              ),
            ],
            if (_error != null)
              Text(
                _error!,
                style: EcomsbdType.caption.copyWith(color: EcomsbdColors.red),
              ),
            if (widget.side == 'CREATOR' &&
                contract.pendingTerms != null) ...<Widget>[
              const SizedBox(height: 6),
              Text(
                context.tr('deal.pendingTerms', <String, Object?>{
                  'rate': rateLabel(contract.pendingTerms),
                }),
                style: EcomsbdType.caption,
              ),
              TextButton(
                onPressed: _busy ? null : () => unawaited(_act('accept-terms')),
                child: Text(context.tr('deal.acceptTerms')),
              ),
            ],
            if (widget.side == 'CREATOR' &&
                contract.status == 'ACTIVE' &&
                !contract.offAir &&
                contract.linkCode != null) ...<Widget>[
              const SizedBox(height: 8),
              SharePanel(
                title: contract.title(bangla: bangla),
                code: contract.linkCode!,
                promo: contract.promoCode,
                contractId: contract.id,
              ),
            ],
            if (contract.status != 'ENDED') ...<Widget>[
              const SizedBox(height: 8),
              TextField(
                controller: _reason,
                maxLength: 200,
                decoration: InputDecoration(
                  labelText: context.tr('deal.reason'),
                  counterText: '',
                  isDense: true,
                ),
              ),
              Wrap(
                spacing: 8,
                children: <Widget>[
                  if (contract.status == 'ACTIVE')
                    OutlinedButton(
                      onPressed: _busy
                          ? null
                          : () => unawaited(_act('pause', needsReason: true)),
                      child: Text(context.tr('deal.pause')),
                    ),
                  if (canResume)
                    OutlinedButton(
                      onPressed: _busy ? null : () => unawaited(_act('resume')),
                      child: Text(context.tr('deal.resume')),
                    ),
                  TextButton(
                    onPressed: _busy
                        ? null
                        : () => unawaited(_act('end', needsReason: true)),
                    child: Text(context.tr('deal.end')),
                  ),
                ],
              ),
            ],
          ],
        ),
      ),
    );
  }
}

/// One side's deals: first the ones that wait for its review and the one a
/// review notice named ([reviewsFor]), both with their reviews open.
class ContractTiles extends ConsumerWidget {
  const ContractTiles({
    required this.contracts,
    required this.side,
    this.reviewsFor,
    super.key,
  });

  final List<Contract> contracts;
  final String side;
  final String? reviewsFor;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final pending = ref.watch(pendingReviewsProvider).asData?.value;
    final ids = <String?>{
      reviewsFor,
      for (final item in pending?.items ?? const <PendingReview>[])
        if (!item.hire) item.id,
    };
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        for (final open in const <bool>[true, false])
          for (final contract in contracts)
            if (ids.contains(contract.id) == open)
              ContractTile(
                key: ValueKey<String>('contract-${contract.id}'),
                contract: contract,
                side: side,
                reviewsOpen: open,
                onChanged: () => ref.invalidate(contractsProvider),
              ),
      ],
    );
  }
}

/// The share sheet (V5 §5.3.4): link, code, copy, WhatsApp and Facebook.
class SharePanel extends ConsumerStatefulWidget {
  const SharePanel({
    required this.title,
    required this.code,
    required this.contractId,
    this.promo,
    super.key,
  });

  final String title;
  final String code;
  final String contractId;
  final String? promo;

  @override
  ConsumerState<SharePanel> createState() => _SharePanelState();
}

class _SharePanelState extends ConsumerState<SharePanel> {
  bool _copied = false;
  ({List<String> photos, String? video})? _files;

  /// The links are made when somebody asks: they work for an hour.
  Future<void> _getFiles() async {
    try {
      final files = await ref
          .read(dealsRepositoryProvider)
          .files(widget.contractId);
      if (mounted) setState(() => _files = files);
    } on ApiError catch (error) {
      if (!mounted) return;
      ScaffoldMessenger.of(
        context,
      ).showSnackBar(SnackBar(content: Text(error.displayMessage)));
    }
  }

  String get _caption {
    final link = shareLink(widget.code);
    final bangla = activeAppLocale == AppLocale.bn;
    final code = widget.promo == null
        ? ''
        : (bangla ? ' · কোড: ${widget.promo}' : ' · Code: ${widget.promo}');
    return bangla
        ? '${widget.title} — অর্ডার করুন এখানে: $link$code'
        : '${widget.title} — order here: $link$code';
  }

  Future<void> _open(String url) async {
    await launchUrl(Uri.parse(url), mode: LaunchMode.externalApplication);
  }

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Text(context.tr('deal.share.title'), style: EcomsbdType.bodyStrong),
        const SizedBox(height: 4),
        SelectableText(
          '${context.tr('deal.share.link')}: ${shareLink(widget.code)}',
          style: EcomsbdType.caption,
        ),
        if (widget.promo != null)
          SelectableText(
            '${context.tr('deal.share.code')}: ${widget.promo}',
            style: EcomsbdType.caption,
          ),
        const SizedBox(height: 6),
        Wrap(
          spacing: 8,
          runSpacing: 4,
          children: <Widget>[
            FilledButton.tonal(
              onPressed: () {
                unawaited(Clipboard.setData(ClipboardData(text: _caption)));
                setState(() => _copied = true);
              },
              child: Text(
                context.tr(_copied ? 'deal.share.copied' : 'deal.share.copy'),
              ),
            ),
            OutlinedButton(
              onPressed: () => unawaited(
                _open('https://wa.me/?text=${Uri.encodeComponent(_caption)}'),
              ),
              child: const Text('WhatsApp'),
            ),
            OutlinedButton(
              onPressed: () => unawaited(
                _open(
                  'https://www.facebook.com/sharer/sharer.php?u='
                  '${Uri.encodeComponent(shareLink(widget.code))}',
                ),
              ),
              child: const Text('Facebook'),
            ),
            if (_files case final files?) ...<Widget>[
              if (files.video case final String video)
                OutlinedButton(
                  onPressed: () => unawaited(_open(video)),
                  child: Text(context.tr('deal.share.video')),
                ),
              for (final (index, photo) in files.photos.indexed)
                OutlinedButton(
                  onPressed: () => unawaited(_open(photo)),
                  child: Text(
                    context.tr('deal.share.photo', <String, Object?>{
                      'n': index + 1,
                    }),
                  ),
                ),
              if (files.photos.isEmpty && files.video == null)
                Text(
                  context.tr('deal.share.noFiles'),
                  style: EcomsbdType.caption,
                ),
            ] else
              OutlinedButton(
                key: const ValueKey<String>('deal-files'),
                onPressed: () => unawaited(_getFiles()),
                child: Text(context.tr('deal.share.files')),
              ),
          ],
        ),
      ],
    );
  }
}
