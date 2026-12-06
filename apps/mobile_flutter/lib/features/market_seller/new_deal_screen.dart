import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_error.dart';
import '../../core/money.dart';
import '../../data/market/market.dart';
import '../../design/components/pills.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_locale.dart';
import '../../l10n/app_strings.dart';
import '../shared/inputs.dart';

/// The compact new-deal wizard for the phone (V5 §5.4.2, WP-M1.5): product
/// and category → commission with the advisor's range and profit → words
/// (optionally drafted by AI) → publish. Each step saves to the server, so a
/// deal left half-way is a draft on the web too.
class NewDealScreen extends ConsumerStatefulWidget {
  const NewDealScreen({super.key});

  @override
  ConsumerState<NewDealScreen> createState() => _NewDealScreenState();
}

class _NewDealScreenState extends ConsumerState<NewDealScreen> {
  int _step = 0;
  MarketListing? _listing;
  Advice? _advice;
  int _rate = 1000;
  String? _productId;
  String? _category;
  List<ProductChoice> _products = const <ProductChoice>[];
  List<MarketCategory> _categories = const <MarketCategory>[];
  final TextEditingController _titleEn = TextEditingController();
  final TextEditingController _titleBn = TextEditingController();
  final TextEditingController _descBn = TextEditingController();
  bool _busy = false;
  String? _message;

  MarketRepository get _repo => ref.read(marketRepositoryProvider);

  @override
  void initState() {
    super.initState();
    unawaited(_load());
  }

  @override
  void dispose() {
    _titleEn.dispose();
    _titleBn.dispose();
    _descBn.dispose();
    super.dispose();
  }

  Future<void> _load() => _run(() async {
    final products = await _repo.products();
    final categories = await _repo.categories();
    if (!mounted) return;
    setState(() {
      _products = products;
      _categories = categories;
    });
  });

  Future<void> _run(Future<void> Function() work) async {
    setState(() {
      _busy = true;
      _message = null;
    });
    try {
      await work();
    } on ApiError catch (error) {
      if (mounted) setState(() => _message = error.displayMessage);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _createDraft() => _run(() async {
    final listing = await _repo.createFromProduct(
      _productId!,
      category: _category,
    );
    final advice = await _repo.advice(listing.id);
    if (!mounted) return;
    setState(() {
      _listing = listing;
      _advice = advice;
      _rate = advice.suggestedBps;
      _titleEn.text = listing.titleEn;
      _titleBn.text = listing.titleBn ?? '';
      _descBn.text = listing.descriptionBn ?? '';
      _step = 1;
    });
  });

  Future<void> _saveRate() => _run(() async {
    final listing = await _repo.setRate(_listing!.id, _rate);
    if (mounted) {
      setState(() {
        _listing = listing;
        _step = 2;
      });
    }
  });

  Future<void> _draftWithAi() => _run(() async {
    final draft = await _repo.copilot(_listing!.id);
    if (!mounted) return;
    if (draft == null) {
      setState(() => _message = context.tr('mkt.wizard.aiOff'));
      return;
    }
    setState(() {
      _titleEn.text = '${draft['title_en'] ?? _titleEn.text}';
      _titleBn.text = '${draft['title_bn'] ?? _titleBn.text}';
      _descBn.text = '${draft['description_bn'] ?? _descBn.text}';
    });
  });

  Future<void> _saveWords() => _run(() async {
    final listing = await _repo.update(_listing!.id, <String, dynamic>{
      'title_en': _titleEn.text.trim(),
      'title_bn': _titleBn.text.trim().isEmpty ? null : _titleBn.text.trim(),
      'description_bn': _descBn.text.trim().isEmpty
          ? null
          : _descBn.text.trim(),
    });
    if (mounted) {
      setState(() {
        _listing = listing;
        _step = 3;
      });
    }
  });

  Future<void> _publish() => _run(() async {
    final listing = await _repo.act(_listing!.id, 'publish');
    if (mounted) setState(() => _listing = listing);
  });

  String _pct(int bps) {
    final value = bps / 100;
    return value == value.roundToDouble()
        ? value.toStringAsFixed(0)
        : value.toStringAsFixed(1);
  }

  Widget _primary(String label, VoidCallback? onPressed) => SizedBox(
    width: double.infinity,
    child: FilledButton(
      onPressed: _busy ? null : onPressed,
      child: Text(label),
    ),
  );

  Widget _productStep(BuildContext context) {
    final bangla = activeAppLocale == AppLocale.bn;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Text(context.tr('mkt.wizard.product'), style: EcomsbdType.body),
        DropdownButton<String>(
          isExpanded: true,
          value: _productId,
          hint: const Text('—'),
          items: <DropdownMenuItem<String>>[
            for (final product in _products)
              DropdownMenuItem<String>(
                value: product.id,
                child: Text(
                  '${product.name} · ${Money(product.pricePaisa).format()}',
                  overflow: TextOverflow.ellipsis,
                ),
              ),
          ],
          onChanged: (value) => setState(() => _productId = value),
        ),
        const SizedBox(height: EcomsbdSpacing.md),
        Text(context.tr('mkt.wizard.category'), style: EcomsbdType.body),
        DropdownButton<String>(
          isExpanded: true,
          value: _category,
          hint: const Text('—'),
          items: <DropdownMenuItem<String>>[
            for (final category in _categories)
              DropdownMenuItem<String>(
                value: category.slug,
                child: Text(bangla ? category.nameBn : category.nameEn),
              ),
          ],
          onChanged: (value) => setState(() => _category = value),
        ),
        const SizedBox(height: EcomsbdSpacing.md),
        _primary(
          context.tr('mkt.wizard.continue'),
          _productId == null ? null : () => unawaited(_createDraft()),
        ),
      ],
    );
  }

  Widget _rateStep(BuildContext context) {
    final advice = _advice!;
    final listing = _listing!;
    final profit = advice.inputs.profitAt(_rate);
    final breakEven = advice.inputs.breakEvenAt(_rate);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Text(
          context.tr('mkt.wizard.suggested', <String, Object?>{
            'low': _pct(advice.lowBps),
            'high': _pct(advice.highBps),
            'best': _pct(advice.suggestedBps),
          }),
          style: EcomsbdType.caption.copyWith(color: EcomsbdColors.muted),
        ),
        const SizedBox(height: 8),
        Text(
          context.tr('mkt.wizard.rate', <String, Object?>{'rate': _pct(_rate)}),
          style: EcomsbdType.sectionTitle,
        ),
        Slider(
          value: _rate.toDouble(),
          min: 500,
          max: 5000,
          divisions: 90,
          label: '${_pct(_rate)}%',
          onChanged: (value) =>
              setState(() => _rate = (value / 50).round() * 50),
        ),
        Text(
          context.tr('mkt.wizard.creatorEarns', <String, Object?>{
            'amount': Money(
              listing.displayPricePaisa * _rate ~/ 10000,
            ).format(),
          }),
          style: EcomsbdType.body,
        ),
        const SizedBox(height: 4),
        Text(
          context.tr('mkt.wizard.profit', <String, Object?>{
            'amount': Money(profit).format(),
          }),
          style: EcomsbdType.body,
        ),
        const SizedBox(height: 4),
        Text(
          breakEven == null
              ? context.tr('mkt.wizard.noBreakEven')
              : context.tr('mkt.wizard.breakEven', <String, Object?>{
                  'rate': (breakEven * 100).ceil(),
                }),
          style: EcomsbdType.caption.copyWith(color: EcomsbdColors.muted),
        ),
        if (advice.inputs.estimated.isNotEmpty) ...<Widget>[
          const SizedBox(height: 4),
          Text(
            context.tr('mkt.wizard.estimate'),
            style: EcomsbdType.caption.copyWith(color: EcomsbdColors.muted),
          ),
        ],
        const SizedBox(height: EcomsbdSpacing.md),
        _primary(
          context.tr('mkt.wizard.continue'),
          () => unawaited(_saveRate()),
        ),
      ],
    );
  }

  Widget _wordsStep(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        OutlinedButton.icon(
          onPressed: _busy ? null : () => unawaited(_draftWithAi()),
          icon: const Icon(Icons.auto_awesome_rounded),
          label: Text(context.tr('mkt.wizard.ai')),
        ),
        const SizedBox(height: EcomsbdSpacing.md),
        LabelledField(
          label: context.tr('mkt.wizard.titleEn'),
          controller: _titleEn,
        ),
        const SizedBox(height: 8),
        LabelledField(
          label: context.tr('mkt.wizard.titleBn'),
          controller: _titleBn,
        ),
        const SizedBox(height: 8),
        LabelledField(
          label: context.tr('mkt.wizard.descBn'),
          controller: _descBn,
          maxLines: 4,
        ),
        const SizedBox(height: EcomsbdSpacing.md),
        _primary(
          context.tr('mkt.wizard.continue'),
          () => unawaited(_saveWords()),
        ),
      ],
    );
  }

  Widget _publishStep(BuildContext context) {
    final status = _listing!.status;
    if (status == 'ACTIVE') {
      return Text(context.tr('mkt.wizard.published'), style: EcomsbdType.body);
    }
    if (status == 'PENDING_REVIEW') {
      return Text(context.tr('mkt.wizard.held'), style: EcomsbdType.body);
    }
    return _primary(
      context.tr('mkt.wizard.publish'),
      () => unawaited(_publish()),
    );
  }

  @override
  Widget build(BuildContext context) {
    final Widget body = switch (_step) {
      0 => _productStep(context),
      1 => _rateStep(context),
      2 => _wordsStep(context),
      _ => _publishStep(context),
    };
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
            title: context.tr('mkt.wizard.title'),
            description: context.tr('mkt.wizard.step', <String, Object?>{
              'n': _step + 1,
            }),
          ),
          if (_busy) const LinearProgressIndicator(),
          if (_message != null) ...<Widget>[
            Text(
              _message!,
              style: EcomsbdType.caption.copyWith(color: EcomsbdColors.red),
            ),
            const SizedBox(height: 8),
          ],
          GlassCard(child: body),
        ],
      ),
    );
  }
}
