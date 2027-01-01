import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../data/market/listings.dart';
import '../../data/market/market.dart'
    show marketCategoriesProvider, marketRepositoryProvider;
import '../../data/market/market_v2.dart';
import '../../data/network/features.dart';
import '../../data/network/seller_home.dart' show shopProfileProvider;
import '../../data/seller/jobs.dart' show sellerProductsProvider;
import '../../data/seller/post.dart';
import '../../design/tokens.dart';
import '../market_seller/listing_screen.dart';
import '../market_v2/mv_ui.dart';
import '../market_v2/profile_parts.dart' show openLink;
import '../network/network_widgets.dart' show RequestAccessCard;
import 'pay_screen.dart' show pickShot;
import 'seller_ui.dart';

const Map<String, String> _platformNames = <String, String>{
  'FACEBOOK': 'Facebook',
  'INSTAGRAM': 'Instagram',
  'TIKTOK': 'TikTok',
  'YOUTUBE': 'YouTube',
  'WHATSAPP': 'WhatsApp',
};

const int _mostPhotos = 6;

/// Post a product, or change one that is out (`PhoneListing`, D14): one page. Nothing
/// reaches the server before the button; then the product, the terms and the listing are
/// saved, and a new one is published.
class PostProductScreen extends ConsumerStatefulWidget {
  const PostProductScreen({this.listingId, this.productId, super.key});

  /// Edits this one instead of posting a new one.
  final String? listingId;

  /// The product it starts with.
  final String? productId;

  @override
  ConsumerState<PostProductScreen> createState() => _PostProductScreenState();
}

class _PostProductScreenState extends ConsumerState<PostProductScreen> {
  ListingDraft _d = ListingDraft();
  final Map<String, TextEditingController> _text =
      <String, TextEditingController>{};
  final GlobalKey _productCard = GlobalKey();
  final GlobalKey _payCard = GlobalKey();
  final GlobalKey _moreCard = GlobalKey();
  List<Uint8List> _photos = const <Uint8List>[];
  bool _loading = true;
  bool _options = false;
  bool _busy = false;

  /// What is missing, as its string key; it shows in the part it is about.
  String? _problem;
  Object? _error;

  /// What the listing was before this edit: published ones are only saved.
  Json? _was;
  Timer? _settle;

  /// The commission the fee is asked for; it follows the slider a little later.
  int _askedPaisa = 0;
  String? _askedTerms;

  @override
  void initState() {
    super.initState();
    unawaited(_load());
  }

  @override
  void dispose() {
    _settle?.cancel();
    for (final controller in _text.values) {
      controller.dispose();
    }
    super.dispose();
  }

  bool get _live {
    final status = _was?['status'];
    return status != null && status != 'DRAFT' && status != 'REJECTED';
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      if (widget.listingId case final String id) {
        final listing = await ref.read(listingsRepositoryProvider).raw(id);
        if (!mounted) return;
        _was = listing;
        _d = ListingDraft.of(listing);
      } else {
        if (shopAccess(ref.read(authControllerProvider).profile).deals) {
          // A new one starts from the shop's own defaults.
          final settings = await ref.read(shopProfileProvider.future);
          _d
            ..join = settings['default_deal_mode'] == 'APPROVAL'
                ? 'APPROVAL'
                : 'OPEN'
            ..destination = settings['default_destination'] == 'MESSENGER'
                ? 'MESSENGER'
                : 'FORM'
            ..useTerms(jsonMap(settings['default_terms']));
        }
        if (widget.productId case final String id) {
          final products = await ref.read(shopProductsProvider('').future);
          final one = products.where((row) => row['id'] == id).firstOrNull;
          if (one != null) _pick(one);
        }
      }
    } on Object catch (error) {
      if (mounted) _error = error;
    }
    if (!mounted) return;
    setState(() {
      _loading = false;
      _askedPaisa = _earn;
    });
  }

  void _pick(Json product) => _d
    ..newProduct = false
    ..productId = product['id'] as String?
    ..productName = product['name'] as String? ?? ''
    ..productPricePaisa =
        (product['default_selling_price_paisa'] as num?)?.toInt() ?? 0;

  int get _price => _d.pricePaisa;
  int get _earn => draftEarnPaisa(_d);

  /// A change of the draft; the sums and the effect are asked once it stands still.
  void _change(VoidCallback change) {
    setState(() {
      change();
      _problem = null;
    });
    _settle?.cancel();
    _settle = Timer(const Duration(milliseconds: 400), () {
      if (!mounted) return;
      final terms = _d.terms;
      setState(() {
        _askedPaisa = _earn;
        _askedTerms = terms == null ? null : jsonEncode(terms);
      });
    });
  }

  TextEditingController _c(String key, String value) =>
      _text.putIfAbsent(key, () => TextEditingController(text: value));

  Future<void> _go() async {
    final problem = firstProblem(_d);
    if (problem != null) {
      final part = switch (problem) {
        'ls.err.rate' || 'ls.err.fixed' => _payCard,
        'ls.err.url' => _moreCard,
        _ => _productCard,
      };
      setState(() {
        _problem = problem;
        if (part == _moreCard) _options = true;
      });
      final at = part.currentContext;
      if (at != null) {
        await Scrollable.ensureVisible(
          at,
          duration: const Duration(milliseconds: 250),
        );
      }
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    final repository = ref.read(listingsRepositoryProvider);
    try {
      if (_d.listingId == null) {
        final made = _d.newProduct
            ? await repository.withProduct(
                name: _d.newName.trim(),
                pricePaisa: takaToPaisa(_d.newPrice),
                category: _d.newCategory!,
                description: _d.newDescription.trim(),
                photos: _photos,
              )
            : await repository.fromProduct(_d.productId!);
        // Kept, so a second try saves the same one.
        _d
          ..listingId = made['id'] as String?
          ..productName = made['title_en'] as String? ?? _d.productName
          ..productPricePaisa =
              (made['display_price_paisa'] as num?)?.toInt() ?? _price;
      }
      final id = _d.listingId!;
      await repository.save(id, _d);
      if (!_live) {
        final market = ref.read(marketRepositoryProvider);
        final settings = await market.settings();
        if (!settings.joined) {
          if (!mounted || !await _join()) return;
          await market.join(settings.termsVersion);
        }
        await repository.publish(id);
      }
      if (!mounted) return;
      ref
        ..invalidate(sellerProductsProvider)
        ..invalidate(sellerListingProvider(id));
      if (_live) {
        mvToast(context, context.mv('ls.updated'));
        Navigator.of(context).pop();
      } else {
        unawaited(
          Navigator.of(context).pushReplacement(
            MaterialPageRoute<void>(
              builder: (_) => MvSideScope(
                side: MvSide.seller,
                child: ListingScreen(listingId: id),
              ),
            ),
          ),
        );
      }
    } on Object catch (error) {
      if (mounted) setState(() => _error = error);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  /// The marketplace's terms, once, before the first product goes out.
  Future<bool> _join() async =>
      await askSeller<bool>(
        context,
        title: context.mv('s.post.go'),
        builder: (sheet) => MvColumn(
          gap: 12,
          children: <Widget>[
            Text(sheet.mv('ls.joinFirst'), style: slText),
            SlLink(
              sheet.mv('s.post.readTerms'),
              onPressed: () => unawaited(
                openLink(
                  'https://ecomsbd.com/terms${sheet.bangla ? '/bn' : ''}',
                ),
              ),
            ),
            SlButton.main(
              sheet.mv('ls.joinAccept'),
              key: const ValueKey<String>('join-yes'),
              big: true,
              onPressed: () => Navigator.of(sheet).pop(true),
            ),
          ],
        ),
      ) ??
      false;

  @override
  Widget build(BuildContext context) {
    final me = ref.watch(authControllerProvider).profile;
    final open = shopAccess(me).deals;
    final title = context.mv(
      widget.listingId == null ? 's.work.post' : 's.prod.edit',
    );
    if (_loading) {
      return SellerPage(
        title: title,
        children: const <Widget>[MvWait(height: 130), MvWait(height: 260)],
      );
    }
    if (widget.listingId != null && _was == null) {
      return SellerPage(
        title: title,
        children: <Widget>[MvError(_error!, onRetry: () => unawaited(_load()))],
      );
    }
    return SellerPage(
      key: const ValueKey<String>('post-product'),
      title: title,
      foot: !open
          ? null
          : SlButton.main(
              context.mv(_live ? 's.post.save' : 's.post.go'),
              key: const ValueKey<String>('post-go'),
              big: true,
              busy: _busy,
              onPressed: () => unawaited(_go()),
            ),
      children: <Widget>[
        // D7: without the tick nothing is sent; the way to it is here.
        if (!open) const RequestAccessCard(),
        SlCard(
          key: _productCard,
          title: context.mv('s.post.one'),
          children: <Widget>[
            ..._product(context),
            ?_wrong(const <String>{
              'ls.err.product',
              'ls.err.noPrice',
              'ls.err.name',
              'ls.err.price',
              'ls.err.category',
            }),
          ],
        ),
        SlCard(
          key: _payCard,
          title: context.mv('s.post.two'),
          children: _pay(context),
        ),
        SlCard(
          title: context.mv('s.post.three'),
          children: <Widget>[
            for (final join in const <String>['OPEN', 'APPROVAL'])
              SlPick(
                key: ValueKey<String>('join-$join'),
                title: context.mv('s.post.join.$join'),
                sub: context.mv('s.post.join.$join.hint'),
                on: _d.join == join,
                onTap: () => _change(() => _d.join = join),
              ),
            Text(context.mv('s.post.where'), style: slStrong),
            for (final to in const <String>['FORM', 'MESSENGER'])
              SlPick(
                key: ValueKey<String>('to-$to'),
                title: context.mv('s.post.to.$to'),
                sub: context.mv('s.post.to.$to.hint'),
                on: _d.destination == to,
                onTap: () => _change(() => _d.destination = to),
              ),
            SlField(
              key: const ValueKey<String>('post-say'),
              controller: _c('say', sayText(_d.points)),
              name: context.mv('s.post.say'),
              example: context.mv('s.post.sayHint'),
              lines: 3,
              maxLength: 600,
              onChanged: (text) => _change(() => _d.points = sayPoints(text)),
            ),
            SlCheck(
              context.mv('s.post.samples'),
              on: _d.samples,
              onChanged: (on) => _change(() => _d.samples = on),
            ),
          ],
        ),
        SlCard(
          key: _moreCard,
          children: <Widget>[
            Semantics(
              expanded: _options,
              child: SlLine(
                key: const ValueKey<String>('post-options'),
                title: context.mv('s.offer.more'),
                sub: context.mv('s.post.moreHint'),
                action: Icon(
                  _options
                      ? Icons.expand_less_rounded
                      : Icons.expand_more_rounded,
                  color: slSoft,
                ),
                onTap: () => setState(() => _options = !_options),
              ),
            ),
            if (_options) ..._moreOptions(context),
          ],
        ),
        if (_error != null) MvError(_error!),
      ],
    );
  }

  Widget? _wrong(Set<String> of) => _problem != null && of.contains(_problem)
      ? SlNote(
          context.mv(_problem!),
          key: const ValueKey<String>('post-problem'),
          tone: SlNoteTone.wait,
        )
      : null;

  // ---------------------------------------------------------------- the product ---

  Future<void> _choose() async {
    final product = await openSheet<Json>(
      context,
      _PickProduct(at: _d.productId),
    );
    if (product != null && mounted) _change(() => _pick(product));
  }

  List<Widget> _product(BuildContext context) {
    final saved = _was;
    if (saved != null || (_d.productId != null && !_d.newProduct)) {
      final row = saved == null
          ? ref
                .watch(shopProductsProvider(''))
                .valueOrNull
                ?.where((one) => one['id'] == _d.productId)
                .firstOrNull
          : null;
      return <Widget>[
        SlLine(
          key: const ValueKey<String>('post-picked'),
          lead: SlPicture(
            name: _d.productName,
            url: saved == null
                ? (row?['image_url'] as String?)
                : jsonStrings(saved['image_urls']).firstOrNull,
          ),
          title: _d.productName,
          sub: productLine(context, _price, row),
          action: saved != null
              ? null
              : SlButton(
                  context.mv('s.post.change'),
                  key: const ValueKey<String>('product-change'),
                  onPressed: () => unawaited(_choose()),
                ),
        ),
      ];
    }
    if (_d.newProduct) return _newProduct(context);
    return <Widget>[
      SlButton(
        context.mv('s.post.pickOne'),
        key: const ValueKey<String>('product-pick'),
        big: true,
        onPressed: () => unawaited(_choose()),
      ),
      SlLink(
        context.mv('s.post.addNew'),
        key: const ValueKey<String>('product-new'),
        onPressed: () => _change(() => _d.newProduct = true),
      ),
    ];
  }

  List<Widget> _newProduct(BuildContext context) {
    final categories = ref.watch(marketCategoriesProvider).valueOrNull;
    return <Widget>[
      SlField(
        key: const ValueKey<String>('new-name'),
        controller: _c('name', _d.newName),
        name: context.mv('ls.s2.name'),
        maxLength: 120,
        onChanged: (text) => _change(() => _d.newName = text),
      ),
      SlField(
        key: const ValueKey<String>('new-price'),
        controller: _c('price', _d.newPrice),
        name: context.mv('ls.s2.price'),
        keyboard: const TextInputType.numberWithOptions(decimal: true),
        onChanged: (text) => _change(() => _d.newPrice = text),
      ),
      SlSelect(
        name: context.mv('ls.s2.category'),
        value: _d.newCategory ?? '',
        items: <(String, String)>[
          ('', context.mv('s.post.pickKind')),
          for (final one in categories ?? const [])
            (one.slug, context.bangla ? one.nameBn : one.nameEn),
        ],
        onChanged: (slug) =>
            _change(() => _d.newCategory = slug.isEmpty ? null : slug),
      ),
      Text(context.mv('ls.s2.photos'), style: slStrong),
      Wrap(
        spacing: 8,
        runSpacing: 8,
        children: <Widget>[
          for (final (i, photo) in _photos.indexed)
            Semantics(
              button: true,
              label: context.mv('s.post.dropPhoto', <String, Object?>{
                'n': i + 1,
              }),
              child: InkWell(
                onTap: () => setState(
                  () => _photos = <Uint8List>[..._photos]..removeAt(i),
                ),
                child: Stack(
                  children: <Widget>[
                    ClipRRect(
                      borderRadius: BorderRadius.circular(11),
                      child: Image.memory(
                        photo,
                        width: 72,
                        height: 72,
                        cacheWidth: 216,
                        fit: BoxFit.cover,
                      ),
                    ),
                    const Positioned(
                      top: 3,
                      right: 3,
                      child: CircleAvatar(
                        radius: 10,
                        backgroundColor: slInk,
                        child: Icon(
                          Icons.close_rounded,
                          size: 14,
                          color: Colors.white,
                        ),
                      ),
                    ),
                  ],
                ),
              ),
            ),
          if (_photos.length < _mostPhotos)
            SlButton(
              context.mv('ls.s2.addPhoto'),
              key: const ValueKey<String>('new-photo'),
              onPressed: () async {
                final photo = await pickShot(ref);
                if (photo != null && mounted) {
                  setState(() => _photos = <Uint8List>[..._photos, photo]);
                }
              },
            ),
        ],
      ),
      SlField(
        controller: _c('about', _d.newDescription),
        name: context.mv('ls.desc'),
        lines: 2,
        maxLength: 4000,
        onChanged: (text) => _change(() => _d.newDescription = text),
      ),
      SlLink(
        context.mv('s.post.pickOne'),
        onPressed: () => _change(() => _d.newProduct = false),
      ),
    ];
  }

  // -------------------------------------------------------------------- the pay ---

  List<Widget> _pay(BuildContext context) {
    final percent = _d.basis == 'PERCENT';
    final settings = shopAccess(ref.watch(authControllerProvider).profile).deals
        ? ref.watch(shopProfileProvider).valueOrNull
        : null;
    // What shops of this kind usually pay; silent while too few products say so.
    final kind =
        (_d.newProduct && _was == null ? _d.newCategory : null) ??
        _was?['category'] as String? ??
        settings?['shop_category'] as String? ??
        '';
    final usual = kind.isEmpty
        ? null
        : ref.watch(usualRateProvider(kind)).valueOrNull;
    final advice = percent ? rateAdvice(_d.ratePct, usual) : null;
    final buyer = buyerPricePaisa(_price, (_d.discountPct * 100).round());
    final fee = _askedPaisa > 0
        ? ref.watch(orderFeeProvider(_askedPaisa)).valueOrNull
        : null;
    // The answer for another sum is not shown as this one's.
    final quote = fee?['creator_paisa'] == _earn ? fee : null;
    final kept = keptParts(_d.baseTerms);
    int paisa(String key) => (quote?[key] as num?)?.toInt() ?? 0;
    return <Widget>[
      Text(context.mv('s.post.twoHint'), style: slHint),
      if (percent)
        Row(
          children: <Widget>[
            Expanded(
              child: Semantics(
                label: context.mv('s.post.rate'),
                child: Slider(
                  key: const ValueKey<String>('post-rate'),
                  value: _d.ratePct.toDouble().clamp(
                    5,
                    _d.ratePct > 25 ? 50 : 25,
                  ),
                  min: 5,
                  max: _d.ratePct > 25 ? 50 : 25,
                  activeColor: slMain,
                  inactiveColor: const Color(0xFFDFE2EA),
                  label: context.digits('${_d.ratePct}%'),
                  semanticFormatterCallback: (value) =>
                      context.digits('${value.round()}%'),
                  onChanged: (value) =>
                      _change(() => _d.ratePct = value.round()),
                ),
              ),
            ),
            ConstrainedBox(
              constraints: const BoxConstraints(minWidth: 52),
              child: Text(
                context.digits('${_d.ratePct}%'),
                key: const ValueKey<String>('post-rate-now'),
                textAlign: TextAlign.end,
                style: slStrong.copyWith(fontSize: 22),
              ),
            ),
          ],
        )
      else
        SlField(
          key: const ValueKey<String>('post-fixed'),
          controller: _c('fixed', '${_d.fixedTaka}'),
          name: context.mv('ls.s3.taka'),
          keyboard: TextInputType.number,
          onChanged: (text) =>
              _change(() => _d.fixedTaka = takaToPaisa(text) ~/ 100),
        ),
      if (advice != null)
        Text(
          context.mv('s.post.advice.$advice', <String, Object?>{
            'low': context.digits(usual!.low),
            'high': context.digits(usual.high),
          }),
          key: const ValueKey<String>('rate-advice'),
          style: slStrong.copyWith(
            fontSize: 14,
            color: advice == 'good' ? EcomsbdColors.goodInk : waitInk,
          ),
        ),
      if (_price > 0)
        DecoratedBox(
          key: const ValueKey<String>('order-money'),
          decoration: BoxDecoration(
            color: slGround,
            borderRadius: BorderRadius.circular(12),
          ),
          child: Padding(
            padding: const EdgeInsets.all(12),
            child: MvColumn(
              gap: 6,
              children: <Widget>[
                SlSum(context.mv('s.post.creatorGets'), context.taka(_earn)),
                SlSum(
                  quote == null
                      ? context.mv('s.post.feeSoon')
                      : context.mv('s.post.fee', <String, Object?>{
                          'pct': context
                              .percent(paisa('seller_fee_bps'))
                              .replaceAll('%', ''),
                        }),
                  quote == null ? '…' : context.taka(paisa('fee_paisa')),
                ),
                SlSum(
                  context.mv('s.post.keep'),
                  quote == null
                      ? '…'
                      : context.taka(buyer - paisa('seller_total_paisa')),
                  strong: true,
                ),
                Text(context.mv('s.post.before'), style: slHint),
              ],
            ),
          ),
        ),
      if (kept.isNotEmpty)
        Text(
          context.mv('ls.s3.kept', <String, Object?>{
            'what': kept.map((part) => context.mv('ls.part.$part')).join(', '),
          }),
          style: slHint,
        ),
      if (_live && _askedTerms != null && _d.terms != null) _effect(context),
      ?_wrong(const <String>{'ls.err.rate', 'ls.err.fixed'}),
    ];
  }

  /// QA-04: what this edit does to creators is the server's answer.
  Widget _effect(BuildContext context) {
    final answer = ref.watch(
      termsEffectProvider((id: _d.listingId!, terms: _askedTerms!)),
    );
    final effect = answer.valueOrNull;
    if (effect == null) {
      return SlNote(
        context.mv(answer.hasError ? 'ls.effect.failed' : 'ls.effect.checking'),
      );
    }
    final bad = jsonStrings(effect['problems']).isNotEmpty;
    return SlNote(
      <String>[
        if (bad) context.mv('ls.effect.bounds'),
        ...effectLines(effect, say: context.mv, day: context.shortDate),
      ].join(' '),
      key: const ValueKey<String>('terms-effect'),
      tone: bad || effect['change'] == 'REDUCTION'
          ? SlNoteTone.wait
          : SlNoteTone.plain,
    );
  }

  // --------------------------------------------------------------- more options ---

  /// Everything few shops need: safe as it stands.
  List<Widget> _moreOptions(BuildContext context) {
    final categories = ref.watch(marketCategoriesProvider).valueOrNull;
    final percent = _d.basis == 'PERCENT';
    Widget head(String key) => Text(context.mv(key), style: slStrong);
    Widget number(
      String key,
      String name,
      num value,
      ValueChanged<int> onChanged,
    ) => SlField(
      controller: _c(key, value > 0 ? '$value' : ''),
      name: context.mv(name),
      keyboard: TextInputType.number,
      onChanged: (text) => _change(() => onChanged(takaToPaisa(text) ~/ 100)),
    );
    List<String> toggled(List<String> list, String value) =>
        list.contains(value)
        ? list.where((one) => one != value).toList()
        : <String>[...list, value].take(10).toList();
    return <Widget>[
      head('s.post.opt.pay'),
      Wrap(
        spacing: 8,
        runSpacing: 8,
        children: <Widget>[
          SlChip(
            context.mv('ls.s3.pct'),
            on: percent,
            onTap: () => _change(() => _d.basis = 'PERCENT'),
          ),
          SlChip(
            context.mv('ls.s3.fixed'),
            key: const ValueKey<String>('basis-fixed'),
            on: !percent,
            onTap: () => _change(() => _d.basis = 'FIXED'),
          ),
        ],
      ),
      number(
        'discount',
        'ls.s3.discount',
        _d.discountPct,
        (value) => _d.discountPct = value.clamp(0, 30),
      ),
      head('s.post.opt.who'),
      Text(context.mv('ls.s4.niche'), style: slHint),
      Wrap(
        spacing: 8,
        runSpacing: 8,
        children: <Widget>[
          for (final one in categories ?? const [])
            SlChip(
              context.bangla ? one.nameBn : one.nameEn,
              on: _d.niches.contains(one.slug),
              onTap: () =>
                  _change(() => _d.niches = toggled(_d.niches, one.slug)),
            ),
        ],
      ),
      Text(context.mv('ls.s4.where'), style: slHint),
      Wrap(
        spacing: 8,
        runSpacing: 8,
        children: <Widget>[
          for (final one in listingPlatforms)
            SlChip(
              _platformNames[one] ?? one,
              on: _d.platforms.contains(one),
              onTap: () =>
                  _change(() => _d.platforms = toggled(_d.platforms, one)),
            ),
        ],
      ),
      number(
        'followers',
        'ls.s4.followers',
        _d.minFollowers,
        (value) => _d.minFollowers = value,
      ),
      number(
        'most',
        'ls.s4.max',
        _d.maxCreators,
        (value) => _d.maxCreators = value,
      ),
      head('s.post.opt.where'),
      Wrap(
        spacing: 8,
        runSpacing: 8,
        children: <Widget>[
          for (final to in const <String>['WHATSAPP', 'WEBSITE'])
            SlChip(
              context.mv('ls.dest.$to'),
              key: ValueKey<String>('to-$to'),
              on: _d.destination == to,
              // A second tap goes back to our own order page.
              onTap: () => _change(
                () => _d.destination = _d.destination == to ? 'FORM' : to,
              ),
            ),
        ],
      ),
      if (_d.destination == 'WHATSAPP' || _d.destination == 'WEBSITE')
        Text(context.mv('ls.dest.${_d.destination}.body'), style: slHint),
      if (_d.destination == 'WEBSITE')
        SlField(
          key: const ValueKey<String>('post-url'),
          controller: _c('url', _d.destinationUrl),
          name: context.mv('ls.s5.url'),
          hint: context.mv('ls.s5.urlHint'),
          example: 'https://',
          keyboard: TextInputType.url,
          bad: _problem == 'ls.err.url' ? context.mv('ls.err.url') : null,
          onChanged: (text) => _change(() => _d.destinationUrl = text),
        ),
      head('s.post.opt.words'),
      SlField(
        controller: _c('do', _d.doText),
        name: context.mv('ls.s6.do'),
        lines: 2,
        maxLength: 500,
        onChanged: (text) => _change(() => _d.doText = text),
      ),
      SlField(
        controller: _c('dont', _d.dontText),
        name: context.mv('ls.s6.dont'),
        lines: 2,
        maxLength: 500,
        onChanged: (text) => _change(() => _d.dontText = text),
      ),
      SlField(
        controller: _c('tags', _d.hashtags),
        name: context.mv('ls.s6.tags'),
        example: '#EidKurti',
        onChanged: (text) => _change(() => _d.hashtags = text),
      ),
    ];
  }
}

/// "৳1,800, 23 in stock".
String productLine(BuildContext context, int pricePaisa, Json? row) => <String>[
  if (pricePaisa > 0) context.taka(pricePaisa),
  if (row?['stock_tracking_enabled'] == true)
    context.mv('s.post.stock', <String, Object?>{
      'n': context.digits((row!['stock_on_hand'] as num?)?.toInt() ?? 0),
    }),
].join(', ');

/// The shop's products, with a search once there are more than a few.
class _PickProduct extends ConsumerStatefulWidget {
  const _PickProduct({required this.at});

  final String? at;

  @override
  ConsumerState<_PickProduct> createState() => _PickProductState();
}

class _PickProductState extends ConsumerState<_PickProduct> {
  final TextEditingController _words = TextEditingController();
  Timer? _timer;
  String _search = '';

  @override
  void dispose() {
    _timer?.cancel();
    _words.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final answer = ref.watch(shopProductsProvider(_search));
    final products = answer.valueOrNull;
    return SlSheet(
      title: context.mv('s.offer.pick'),
      children: <Widget>[
        if (_search.isNotEmpty || (products?.length ?? 0) > 5)
          SlField(
            key: const ValueKey<String>('product-search'),
            controller: _words,
            example: context.mv('ls.s2.search'),
            onChanged: (text) {
              _timer?.cancel();
              _timer = Timer(const Duration(milliseconds: 350), () {
                if (mounted) setState(() => _search = text.trim());
              });
            },
          ),
        if (products == null)
          answer.hasError
              ? MvError(
                  answer.error!,
                  onRetry: () => ref.invalidate(shopProductsProvider(_search)),
                )
              : const MvWait(height: 220)
        else if (products.isEmpty)
          Text(
            context.mv(
              _search.isEmpty ? 's.post.noProducts' : 's.post.noMatch',
            ),
            style: slText,
          )
        else
          SlRows(
            children: <Widget>[
              for (final one in products)
                SlLine(
                  key: ValueKey<String>('product-${one['id']}'),
                  lead: SlPicture(
                    name: one['name'] as String? ?? '',
                    url: one['image_url'] as String?,
                  ),
                  title: one['name'] as String? ?? '',
                  sub: productLine(
                    context,
                    (one['default_selling_price_paisa'] as num?)?.toInt() ?? 0,
                    one,
                  ),
                  action: one['id'] == widget.at
                      ? const DoneMark(done: true)
                      : null,
                  onTap: () => Navigator.of(context).pop(one),
                ),
            ],
          ),
      ],
    );
  }
}
