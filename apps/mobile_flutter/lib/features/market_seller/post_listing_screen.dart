import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_error.dart';
import '../../core/money.dart';
import '../../data/hire/explore.dart';
import '../../data/market/listings.dart';
import '../../data/market/market.dart';
import '../../design/components/badges.dart';
import '../../design/components/pills.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_locale.dart';
import '../../l10n/app_strings.dart';
import '../billing/fee_widgets.dart';
import '../hire/campaign_screens.dart';
import 'listing_screen.dart';

/// "Post a listing" on the phone (Listings L1–L7, L-4): seven steps, one per
/// screen. Nothing reaches the server until Publish; then the product (new or
/// picked), the terms and the listing are saved and published, and the
/// listing page opens.
class PostListingScreen extends ConsumerStatefulWidget {
  const PostListingScreen({super.key});

  @override
  ConsumerState<PostListingScreen> createState() => _PostListingScreenState();
}

class _PostListingScreenState extends ConsumerState<PostListingScreen> {
  final ListingDraft _d = ListingDraft();
  int _step = 0;
  bool _busy = false;
  String? _message;
  String? _listingId;
  MarketSettings? _settings;
  List<ProductChoice> _products = const <ProductChoice>[];
  List<MarketCategory> _categories = const <MarketCategory>[];
  final Map<String, TextEditingController> _text =
      <String, TextEditingController>{};

  TextEditingController _c(String key, String initial) =>
      _text.putIfAbsent(key, () => TextEditingController(text: initial));

  @override
  void initState() {
    super.initState();
    unawaited(_load());
  }

  @override
  void dispose() {
    for (final controller in _text.values) {
      controller.dispose();
    }
    super.dispose();
  }

  Future<void> _load() async {
    final repo = ref.read(marketRepositoryProvider);
    try {
      final results = await Future.wait<Object>(<Future<Object>>[
        repo.products(),
        repo.categories(),
        repo.settings(),
      ]);
      if (!mounted) return;
      setState(() {
        _products = results[0] as List<ProductChoice>;
        _categories = results[1] as List<MarketCategory>;
        _settings = results[2] as MarketSettings;
      });
    } on ApiError catch (error) {
      if (mounted) setState(() => _message = error.displayMessage);
    }
  }

  void _go(int step) => setState(() {
    _message = null;
    _step = step.clamp(0, listingSteps.length - 1);
  });

  Future<void> _publish() async {
    final problem = firstProblem(_d);
    if (problem != null) {
      setState(() {
        _step = problem.$1;
        _message = context.tr(problem.$2);
      });
      return;
    }
    setState(() {
      _busy = true;
      _message = null;
    });
    final repo = ref.read(listingsRepositoryProvider);
    try {
      if (_settings != null && !_settings!.joined) {
        await ref.read(marketRepositoryProvider).join(_settings!.termsVersion);
      }
      _listingId ??= _d.newProduct
          ? await repo.withProduct(
              name: _d.newName.trim(),
              pricePaisa: takaToPaisa(_d.newPrice),
              category: _d.newCategory!,
              description: _d.newDescription.trim(),
            )
          : await repo.fromProduct(_d.productId!);
      await repo.save(_listingId!, _d);
      await repo.publish(_listingId!);
      if (!mounted) return;
      await Navigator.of(context).pushReplacement(
        MaterialPageRoute<void>(
          builder: (_) => ListingScreen(listingId: _listingId!),
        ),
      );
    } on ApiError catch (error) {
      if (mounted) setState(() => _message = error.displayMessage);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Widget _choice({
    required String title,
    required String hint,
    required bool selected,
    required VoidCallback onTap,
    Widget? trailing,
    Key? key,
  }) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: Material(
        key: key,
        color: selected ? EcomsbdColors.orangeSoft : null,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(14),
          side: BorderSide(
            color: selected ? EcomsbdColors.orange : EcomsbdColors.stroke,
            width: selected ? 2 : 1,
          ),
        ),
        child: InkWell(
          borderRadius: BorderRadius.circular(14),
          onTap: onTap,
          child: Padding(
            padding: const EdgeInsets.all(14),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Icon(
                  selected
                      ? Icons.radio_button_checked_rounded
                      : Icons.radio_button_off_rounded,
                  color: selected ? EcomsbdColors.orange : EcomsbdColors.muted,
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: <Widget>[
                      Text(title, style: EcomsbdType.bodyStrong),
                      const SizedBox(height: 2),
                      Text(
                        hint,
                        style: EcomsbdType.caption.copyWith(
                          color: EcomsbdColors.muted,
                        ),
                      ),
                    ],
                  ),
                ),
                ?trailing,
              ],
            ),
          ),
        ),
      ),
    );
  }

  Widget _field(
    String key,
    String label,
    String initial,
    ValueChanged<String> onChanged, {
    TextInputType? keyboard,
    int maxLines = 1,
  }) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 10),
      child: TextField(
        key: ValueKey<String>('ls-$key'),
        controller: _c(key, initial),
        keyboardType: keyboard,
        maxLines: maxLines,
        decoration: InputDecoration(labelText: label),
        onChanged: (value) => setState(() => onChanged(value)),
      ),
    );
  }

  Widget _chips(
    List<(String, String)> options,
    List<String> selected,
    ValueChanged<List<String>> onChanged,
  ) {
    return Wrap(
      spacing: 6,
      runSpacing: 6,
      children: <Widget>[
        for (final (value, label) in options)
          FilterChip(
            label: Text(label),
            selected: selected.contains(value),
            onSelected: (on) => setState(
              () => onChanged(
                on
                    ? <String>[...selected, value].take(10).toList()
                    : selected.where((item) => item != value).toList(),
              ),
            ),
          ),
      ],
    );
  }

  String _categoryName(String slug) {
    final bangla = activeAppLocale == AppLocale.bn;
    for (final category in _categories) {
      if (category.slug == slug) {
        return bangla ? category.nameBn : category.nameEn;
      }
    }
    return slug;
  }

  Widget _goal(BuildContext context) {
    final hiring = ref.watch(hireAvailableProvider);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        _choice(
          key: const ValueKey<String>('ls-goal-sell'),
          title: context.tr('ls.goal.sell'),
          hint: context.tr('ls.goal.sellHint'),
          selected: _d.goal == 'sell',
          onTap: () => setState(() => _d.goal = 'sell'),
          trailing: StatusChip(label: context.tr('ls.live'), tone: Tone.good),
        ),
        _choice(
          key: const ValueKey<String>('ls-goal-content'),
          title: context.tr('ls.goal.content'),
          hint: context.tr('ls.goal.contentHint'),
          selected: _d.goal == 'content',
          onTap: () => setState(() => _d.goal = 'content'),
          trailing: hiring
              ? StatusChip(label: context.tr('ls.live'), tone: Tone.good)
              : StatusChip(label: context.tr('ls.early'), tone: Tone.info),
        ),
        if (_d.goal == 'content' && !hiring)
          Text(context.tr('ls.earlyNote'), style: EcomsbdType.body),
        if (_d.goal == 'content' && hiring) ...<Widget>[
          Text(context.tr('ls.contentOpen'), style: EcomsbdType.body),
          const SizedBox(height: 8),
          FilledButton(
            key: const ValueKey<String>('ls-content-go'),
            onPressed: () => unawaited(
              Navigator.of(context).push(
                MaterialPageRoute<void>(
                  builder: (_) => const NewHireCampaignScreen(),
                ),
              ),
            ),
            child: Text(context.tr('ls.contentGo')),
          ),
        ],
      ],
    );
  }

  Widget _product(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: <Widget>[
      SegmentedButton<bool>(
        segments: <ButtonSegment<bool>>[
          ButtonSegment<bool>(value: false, label: Text(context.tr('ls.pick'))),
          ButtonSegment<bool>(
            value: true,
            label: Text(context.tr('ls.addNew')),
          ),
        ],
        selected: <bool>{_d.newProduct},
        onSelectionChanged: (value) =>
            setState(() => _d.newProduct = value.first),
      ),
      const SizedBox(height: EcomsbdSpacing.md),
      if (!_d.newProduct)
        for (final product in _products)
          _choice(
            title: product.name,
            hint: Money(product.pricePaisa).format(),
            selected: _d.productId == product.id,
            onTap: () => setState(() {
              _d
                ..productId = product.id
                ..productName = product.name
                ..productPricePaisa = product.pricePaisa;
            }),
          )
      else ...<Widget>[
        _field(
          'name',
          context.tr('ls.name'),
          _d.newName,
          (v) => _d.newName = v,
        ),
        _field(
          'price',
          context.tr('ls.price'),
          _d.newPrice,
          (v) => _d.newPrice = v,
          keyboard: TextInputType.number,
        ),
        DropdownButtonFormField<String>(
          isExpanded: true,
          initialValue: _d.newCategory,
          decoration: InputDecoration(labelText: context.tr('ls.category')),
          items: <DropdownMenuItem<String>>[
            for (final category in _categories)
              DropdownMenuItem<String>(
                value: category.slug,
                child: Text(
                  _categoryName(category.slug),
                  overflow: TextOverflow.ellipsis,
                ),
              ),
          ],
          onChanged: (value) => setState(() => _d.newCategory = value),
        ),
        const SizedBox(height: 10),
        _field(
          'desc',
          context.tr('ls.desc'),
          _d.newDescription,
          (v) => _d.newDescription = v,
          maxLines: 3,
        ),
        Text(
          context.tr('ls.noPhotosPhone'),
          style: EcomsbdType.caption.copyWith(color: EcomsbdColors.muted),
        ),
      ],
    ],
  );

  Widget _commission(BuildContext context) {
    final earn = Money(draftEarnPaisa(_d)).format();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        SegmentedButton<String>(
          segments: <ButtonSegment<String>>[
            ButtonSegment<String>(
              value: 'PERCENT',
              label: Text(context.tr('ls.percent')),
            ),
            ButtonSegment<String>(
              value: 'FIXED',
              label: Text(context.tr('ls.fixed')),
            ),
          ],
          selected: <String>{_d.basis},
          onSelectionChanged: (value) => setState(() => _d.basis = value.first),
        ),
        const SizedBox(height: EcomsbdSpacing.md),
        if (_d.basis == 'PERCENT') ...<Widget>[
          Text(
            context.tr('ls.rate', <String, Object?>{'rate': _d.ratePct}),
            style: EcomsbdType.bodyStrong,
          ),
          Slider(
            value: _d.ratePct.toDouble(),
            min: 5,
            max: 50,
            divisions: 45,
            label: '${_d.ratePct}%',
            onChanged: (v) => setState(() => _d.ratePct = v.round()),
          ),
        ] else ...<Widget>[
          Text(
            context.tr('ls.fixedLabel', <String, Object?>{
              'amount': _d.fixedTaka,
            }),
            style: EcomsbdType.bodyStrong,
          ),
          Slider(
            value: _d.fixedTaka.toDouble(),
            min: 30,
            max: 2000,
            divisions: 197,
            label: '৳${_d.fixedTaka}',
            onChanged: (v) =>
                setState(() => _d.fixedTaka = (v / 10).round() * 10),
          ),
        ],
        Text(
          context.tr('ls.discount', <String, Object?>{'pct': _d.discountPct}),
          style: EcomsbdType.bodyStrong,
        ),
        Slider(
          value: _d.discountPct.toDouble(),
          max: 30,
          divisions: 6,
          label: '${_d.discountPct}%',
          onChanged: (v) => setState(() => _d.discountPct = v.round()),
        ),
        Row(
          children: <Widget>[
            Expanded(
              child: Text(context.tr('ls.samples'), style: EcomsbdType.body),
            ),
            Switch(
              value: _d.samples,
              onChanged: (v) => setState(() => _d.samples = v),
            ),
          ],
        ),
        const SizedBox(height: 8),
        GlassCard(
          key: const ValueKey<String>('ls-preview'),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Text(context.tr('ls.seeTitle'), style: EcomsbdType.caption),
              const SizedBox(height: 4),
              Text(
                context.tr('ls.seeEarn', <String, Object?>{'amount': earn}),
                style: EcomsbdType.sectionTitle.copyWith(
                  color: EcomsbdColors.green,
                ),
              ),
              const SizedBox(height: 6),
              Text(context.tr('ls.costWhen'), style: EcomsbdType.body),
              DealFee(
                type: 'COMMISSION',
                amountPaisa: draftEarnPaisa(_d),
                note: context.tr('fee.perOrder'),
              ),
            ],
          ),
        ),
      ],
    );
  }

  Widget _creators(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: <Widget>[
      _choice(
        title: context.tr('ls.open'),
        hint: context.tr('ls.openHint'),
        selected: _d.join == 'OPEN',
        onTap: () => setState(() => _d.join = 'OPEN'),
      ),
      _choice(
        title: context.tr('ls.approval'),
        hint: context.tr('ls.approvalHint'),
        selected: _d.join == 'APPROVAL',
        onTap: () => setState(() => _d.join = 'APPROVAL'),
      ),
      const SizedBox(height: 8),
      Text(context.tr('ls.niches'), style: EcomsbdType.bodyStrong),
      const SizedBox(height: 6),
      _chips(
        <(String, String)>[
          for (final c in _categories) (c.slug, _categoryName(c.slug)),
        ],
        _d.niches,
        (value) => _d.niches = value,
      ),
      const SizedBox(height: EcomsbdSpacing.md),
      Text(context.tr('ls.platforms'), style: EcomsbdType.bodyStrong),
      const SizedBox(height: 6),
      _chips(
        <(String, String)>[
          for (final p in listingPlatforms)
            (p, p[0] + p.substring(1).toLowerCase()),
        ],
        _d.platforms,
        (value) => _d.platforms = value,
      ),
      const SizedBox(height: EcomsbdSpacing.md),
      _field(
        'followers',
        context.tr('ls.minFollowers'),
        _d.minFollowers == 0 ? '' : '${_d.minFollowers}',
        (v) => _d.minFollowers = int.tryParse(v.trim()) ?? 0,
        keyboard: TextInputType.number,
      ),
      _field(
        'max',
        context.tr('ls.maxCreators'),
        _d.maxCreators == 0 ? '' : '${_d.maxCreators}',
        (v) => _d.maxCreators = int.tryParse(v.trim()) ?? 0,
        keyboard: TextInputType.number,
      ),
    ],
  );

  Widget _order(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: <Widget>[
      for (final destination in listingDestinations)
        _choice(
          title: context.tr('ls.dest.$destination'),
          hint: destination == 'WEBSITE' ? context.tr('ls.urlHint') : '',
          selected: _d.destination == destination,
          onTap: () => setState(() => _d.destination = destination),
        ),
      if (_d.destination == 'WEBSITE')
        _field(
          'url',
          context.tr('ls.url'),
          _d.destinationUrl,
          (v) => _d.destinationUrl = v,
          keyboard: TextInputType.url,
        ),
    ],
  );

  Widget _brief(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: <Widget>[
      for (var i = 0; i < 3; i++)
        _field(
          'point$i',
          context.tr('ls.point', <String, Object?>{'n': i + 1}),
          _d.points[i],
          (v) => _d.points[i] = v,
        ),
      _field('do', context.tr('ls.do'), _d.doText, (v) => _d.doText = v),
      _field(
        'dont',
        context.tr('ls.dont'),
        _d.dontText,
        (v) => _d.dontText = v,
      ),
      _field(
        'tags',
        context.tr('ls.tags'),
        _d.hashtags,
        (v) => _d.hashtags = v,
      ),
    ],
  );

  Widget _check(BuildContext context) {
    final rows = <(String, String, int)>[
      (
        'ls.row.product',
        _d.newProduct
            ? '${_d.newName} · ${Money(takaToPaisa(_d.newPrice)).format()}'
            : '${_d.productName} · ${Money(_d.productPricePaisa).format()}',
        1,
      ),
      (
        'ls.row.commission',
        context.tr('ls.seeEarn', <String, Object?>{
          'amount': Money(draftEarnPaisa(_d)).format(),
        }),
        2,
      ),
      (
        'ls.row.creators',
        context.tr(_d.join == 'OPEN' ? 'ls.open' : 'ls.approval'),
        3,
      ),
      ('ls.row.order', context.tr('ls.dest.${_d.destination}'), 4),
      (
        'ls.row.brief',
        _d.points.where((p) => p.trim().isNotEmpty).join(' · '),
        5,
      ),
    ];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        for (final (label, value, step) in rows)
          Padding(
            padding: const EdgeInsets.symmetric(vertical: 6),
            child: Row(
              children: <Widget>[
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: <Widget>[
                      Text(context.tr(label), style: EcomsbdType.caption),
                      Text(
                        value.isEmpty ? '—' : value,
                        style: EcomsbdType.bodyStrong,
                      ),
                    ],
                  ),
                ),
                TextButton(
                  onPressed: () => _go(step),
                  child: Text(context.tr('ls.edit')),
                ),
              ],
            ),
          ),
        if (_settings != null && !_settings!.joined) ...<Widget>[
          const SizedBox(height: 8),
          Text(context.tr('ls.joinFirst'), style: EcomsbdType.body),
        ],
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    final body = switch (_step) {
      0 => _goal(context),
      1 => _product(context),
      2 => _commission(context),
      3 => _creators(context),
      4 => _order(context),
      5 => _brief(context),
      _ => _check(context),
    };
    final last = _step == listingSteps.length - 1;
    final joining = _settings != null && !_settings!.joined;
    return EcomsbdScaffold(
      topBar: GlassTopBar(
        leading: GlassBackPill(onPressed: () => Navigator.of(context).pop()),
        actions: const <Widget>[],
      ),
      // Back / Next stay on screen at every step (one step per screen).
      bottomBar: SafeArea(
        top: false,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(
            EcomsbdSpacing.page,
            8,
            EcomsbdSpacing.page,
            8,
          ),
          child: Row(
            children: <Widget>[
              if (_step > 0)
                Expanded(
                  child: OutlinedButton(
                    onPressed: _busy ? null : () => _go(_step - 1),
                    child: Text(context.tr('ls.back')),
                  ),
                ),
              if (_step > 0) const SizedBox(width: 8),
              Expanded(
                flex: 2,
                child: FilledButton(
                  key: const ValueKey<String>('ls-next'),
                  onPressed: _busy || (_step == 0 && _d.goal != 'sell')
                      ? null
                      : last
                      ? () => unawaited(_publish())
                      : () => _go(_step + 1),
                  child: Text(
                    context.tr(
                      last
                          ? (joining ? 'ls.joinAccept' : 'ls.publish')
                          : 'ls.next',
                    ),
                    textAlign: TextAlign.center,
                  ),
                ),
              ),
            ],
          ),
        ),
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
            eyebrow: context.tr('ls.stepOf', <String, Object?>{'n': _step + 1}),
            title: context.tr('ls.step.${listingSteps[_step]}'),
          ),
          LinearProgressIndicator(value: (_step + 1) / listingSteps.length),
          const SizedBox(height: EcomsbdSpacing.md),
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
